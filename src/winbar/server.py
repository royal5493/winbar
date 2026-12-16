"""FastAPI local backend serving the WinBar Liquid Glass UI and telemetry APIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from winbar import __version__
from winbar.caffeine import CaffeineManager
from winbar.clipboard import ClipboardManager
from winbar.monitor import SystemMonitor
from winbar.ocr import capture_and_ocr
from winbar.plugins import PluginManager
from winbar.ports import kill_process_by_pid, scan_listening_ports
from winbar.power import PowerManager
from winbar.voice import execute_voice_command
from winbar.wsl import get_wsl_and_standby_status, reclaim_memory

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ReclaimRequest(BaseModel):
    shutdown_wsl: bool = False


class PowerToggleRequest(BaseModel):
    mode: str


class PowerSchemeRequest(BaseModel):
    guid: str


class AutoUnplugRequest(BaseModel):
    enabled: bool


class CaffeineRequest(BaseModel):
    enabled: bool = True
    duration_minutes: int = 0


class OcrCaptureRequest(BaseModel):
    mode: str = "full"


class PluginToggleRequest(BaseModel):
    enabled: bool | None = None


class PluginActionRequest(BaseModel):
    action: str
    payload: dict[str, Any] = {}


class VoiceCommandRequest(BaseModel):
    transcript: str


def create_app(
    monitor: SystemMonitor | None = None,
    power_manager: PowerManager | None = None,
    clipboard_manager: ClipboardManager | None = None,
    caffeine_manager: CaffeineManager | None = None,
    plugin_manager: PluginManager | None = None,
) -> FastAPI:
    """Create and configure the WinBar FastAPI application."""
    app = FastAPI(
        title="WinBar Local API",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
    )

    sys_monitor = monitor or SystemMonitor()
    pwr = power_manager or PowerManager()
    clip = clipboard_manager or ClipboardManager()
    caff = caffeine_manager or CaffeineManager()
    plugins = plugin_manager or PluginManager()

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_dashboard() -> FileResponse:
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="Dashboard UI not found.")
        return FileResponse(index_path)

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        return {"status": "ok", "name": "winbar", "version": __version__}

    @app.get("/api/metrics")
    def api_metrics() -> dict[str, Any]:
        return sys_monitor.snapshot()

    @app.get("/api/status")
    def api_status(include_all_ports: bool = Query(default=False)) -> dict[str, Any]:
        ports = scan_listening_ports(include_all=include_all_ports)
        return {
            "version": __version__,
            "metrics": sys_monitor.snapshot(),
            "wsl": get_wsl_and_standby_status(),
            "power": pwr.get_status(),
            "ports": ports,
            "caffeine": caff.get_status(),
            "clipboard": clip.get_summary(),
            "plugins": plugins.get_summary(),
        }

    # --- WSL2 & Standby RAM ---
    @app.get("/api/wsl")
    def api_wsl_status() -> dict[str, Any]:
        return get_wsl_and_standby_status()

    @app.post("/api/wsl/reclaim")
    def api_wsl_reclaim(payload: ReclaimRequest) -> dict[str, Any]:
        return reclaim_memory(shutdown_wsl=payload.shutdown_wsl)

    # --- Dev Port Killer ---
    @app.get("/api/ports")
    def api_ports(include_all: bool = Query(default=True)) -> dict[str, Any]:
        ports = scan_listening_ports(include_all=include_all)
        dev_count = sum(1 for p in ports if p["is_dev_port"])
        return {"count": len(ports), "dev_count": dev_count, "ports": ports}

    @app.post("/api/ports/{pid}/kill")
    def api_kill_port(pid: int) -> dict[str, Any]:
        result = kill_process_by_pid(pid)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("message", "Unable to kill process."))
        return result

    # --- Power & Auto-Unplug ---
    @app.get("/api/power")
    def api_power_status() -> dict[str, Any]:
        return pwr.get_status()

    @app.post("/api/power/toggle")
    def api_power_toggle(payload: PowerToggleRequest) -> dict[str, Any]:
        return pwr.toggle_mode(payload.mode)

    @app.post("/api/power/scheme")
    def api_power_scheme(payload: PowerSchemeRequest) -> dict[str, Any]:
        ok = pwr.set_scheme(payload.guid)
        if not ok:
            raise HTTPException(status_code=400, detail=f"Failed to activate scheme {payload.guid}")
        return {"ok": True, "status": pwr.get_status()}

    @app.get("/api/power/auto-unplug")
    def api_power_auto_unplug_get() -> dict[str, Any]:
        return pwr.get_auto_unplug_status()

    @app.post("/api/power/auto-unplug")
    def api_power_auto_unplug_post(payload: AutoUnplugRequest) -> dict[str, Any]:
        return pwr.set_auto_unplug(payload.enabled)

    # --- Smart Clipboard History ---
    @app.get("/api/clipboard")
    def api_clipboard_list(
        q: str = Query(default=""),
        limit: int = Query(default=50, ge=1, le=500),
    ) -> dict[str, Any]:
        entries = clip.list_entries(query=q, limit=limit)
        summary = clip.get_summary()
        return {
            "count": len(entries),
            "total": summary["total"],
            "pinned_count": summary["pinned"],
            "query": q,
            "entries": entries,
        }

    @app.post("/api/clipboard/{entry_id}/copy")
    def api_clipboard_copy(entry_id: int) -> dict[str, Any]:
        result = clip.copy_entry(entry_id)
        if not result.get("ok"):
            raise HTTPException(status_code=404, detail=result.get("message", "Entry not found."))
        return result

    @app.post("/api/clipboard/{entry_id}/pin")
    def api_clipboard_pin(entry_id: int) -> dict[str, Any]:
        entry = clip.toggle_pin(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"Clipboard entry {entry_id} not found.")
        return {
            "ok": True,
            "entry": entry,
            "message": "Pinned entry." if entry["pinned"] else "Unpinned entry.",
        }

    @app.delete("/api/clipboard/{entry_id}")
    def api_clipboard_delete(entry_id: int) -> dict[str, Any]:
        deleted = clip.delete_entry(entry_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Clipboard entry {entry_id} not found.")
        return {"ok": True, "id": entry_id, "message": "Deleted clipboard entry."}

    @app.post("/api/clipboard/clear")
    def api_clipboard_clear() -> dict[str, Any]:
        removed = clip.clear_unpinned()
        return {
            "ok": True,
            "removed": removed,
            "message": f"Cleared {removed} unpinned clipboard entries.",
        }

    # --- Instant Screenshot OCR ---
    @app.post("/api/ocr/capture")
    def api_ocr_capture(
        payload: OcrCaptureRequest | None = Body(default=None),
    ) -> dict[str, Any]:
        mode = payload.mode if payload else "full"
        result = capture_and_ocr(mode=mode, clipboard_manager=clip)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("message", "OCR capture failed."))
        return result

    # --- Caffeine / Keep-Awake ---
    @app.get("/api/caffeine")
    def api_caffeine_get() -> dict[str, Any]:
        return caff.get_status()

    @app.post("/api/caffeine")
    def api_caffeine_post(payload: CaffeineRequest) -> dict[str, Any]:
        if not payload.enabled:
            return caff.disable()
        result = caff.enable(duration_minutes=payload.duration_minutes)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("message", "Failed to enable Caffeine."))
        return result

    # --- Modular Plugins & Widgets ---
    @app.get("/api/plugins")
    def api_plugins_list() -> dict[str, Any]:
        items = plugins.list_plugins(include_state=True)
        summary = plugins.get_summary()
        return {
            "count": len(items),
            "enabled_count": summary["enabled"],
            "user_count": summary["user_count"],
            "plugins_dir": summary["plugins_dir"],
            "load_errors": summary["load_errors"],
            "plugins": items,
        }

    @app.post("/api/plugins/{plugin_id}/toggle")
    def api_plugin_toggle(
        plugin_id: str,
        payload: PluginToggleRequest | None = Body(default=None),
    ) -> dict[str, Any]:
        enabled = payload.enabled if payload else None
        result = plugins.toggle_plugin(plugin_id, enabled=enabled)
        if not result.get("ok"):
            raise HTTPException(status_code=404, detail=result.get("message", "Plugin not found."))
        return result

    @app.post("/api/plugins/{plugin_id}/action")
    def api_plugin_action(plugin_id: str, payload: PluginActionRequest) -> dict[str, Any]:
        if plugins.get_plugin(plugin_id) is None:
            raise HTTPException(status_code=404, detail=f"Plugin '{plugin_id}' not found.")
        result = plugins.dispatch_action(plugin_id, payload.action, payload.payload)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("message", "Plugin action failed."))
        return result

    # --- Voice-to-Action Command Engine ---
    @app.post("/api/voice/command")
    def api_voice_command(payload: VoiceCommandRequest) -> dict[str, Any]:
        return execute_voice_command(
            payload.transcript,
            managers={
                "monitor": sys_monitor,
                "power": pwr,
                "clipboard": clip,
                "caffeine": caff,
                "plugins": plugins,
            },
        )

    return app
