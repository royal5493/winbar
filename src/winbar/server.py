"""FastAPI local backend serving the WinBar Liquid Glass UI and telemetry APIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from winbar import __version__
from winbar.monitor import SystemMonitor
from winbar.ports import kill_process_by_pid, scan_listening_ports
from winbar.power import PowerManager
from winbar.wsl import get_wsl_and_standby_status, reclaim_memory

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ReclaimRequest(BaseModel):
    shutdown_wsl: bool = False


class PowerToggleRequest(BaseModel):
    mode: str


class PowerSchemeRequest(BaseModel):
    guid: str


def create_app(
    monitor: SystemMonitor | None = None,
    power_manager: PowerManager | None = None,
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
        }

    @app.get("/api/wsl")
    def api_wsl_status() -> dict[str, Any]:
        return get_wsl_and_standby_status()

    @app.post("/api/wsl/reclaim")
    def api_wsl_reclaim(payload: ReclaimRequest) -> dict[str, Any]:
        return reclaim_memory(shutdown_wsl=payload.shutdown_wsl)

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

    return app
