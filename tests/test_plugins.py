"""Unit tests for WinBar v0.3.0 modular widget & plugin architecture."""

from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import patch

from winbar.plugins import OllamaPlugin, PluginManager, PomodoroPlugin, QuickNotesPlugin


def test_pomodoro_start_pause_reset_and_switch() -> None:
    pomo = PomodoroPlugin(work_minutes=25, break_minutes=5)
    st0 = pomo.get_state()
    assert st0["phase"] == "work"
    assert st0["running"] is False
    assert st0["remaining_display"] == "25:00"
    assert st0["completed_sessions"] == 0

    res_start = pomo.handle_action("start")
    assert res_start["ok"] is True
    assert res_start["state"]["running"] is True

    # Simulate 2 seconds passing by adjusting _last_tick
    pomo._last_tick = time.monotonic() - 2.0
    st_tick = pomo.get_state()
    assert st_tick["remaining_seconds"] <= 1498

    res_pause = pomo.handle_action("pause")
    assert res_pause["ok"] is True
    assert res_pause["state"]["running"] is False

    res_reset = pomo.handle_action("reset")
    assert res_reset["ok"] is True
    assert res_reset["state"]["remaining_display"] == "25:00"

    res_break = pomo.handle_action("switch_phase", {"phase": "break"})
    assert res_break["ok"] is True
    assert res_break["state"]["phase"] == "break"
    assert res_break["state"]["remaining_display"] == "05:00"


def test_ollama_plugin_offline_and_online() -> None:
    ollama = OllamaPlugin(base_url="http://127.0.0.1:11434", timeout=0.2, cache_ttl=0.0)

    # Graceful offline state when unreachable
    with patch.object(ollama, "_fetch_json", return_value=None):
        st_off = ollama.get_state(force_refresh=True)
        assert st_off["online"] is False
        assert st_off["models"] == []
        assert "offline" in st_off["message"].lower()

    # Online state with mocked /api/tags and /api/ps
    def fake_fetch(endpoint: str):
        if endpoint == "/api/tags":
            return {
                "models": [
                    {
                        "name": "llama3.2:latest",
                        "size": 2_000_000_000,
                        "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M"},
                    }
                ]
            }
        if endpoint == "/api/ps":
            return {"models": [{"name": "llama3.2:latest", "size_vram": 1_800_000_000}]}
        return None

    with patch.object(ollama, "_fetch_json", side_effect=fake_fetch):
        res = ollama.handle_action("refresh")
        assert res["ok"] is True
        st_on = res["state"]
        assert st_on["online"] is True
        assert st_on["model_count"] == 1
        assert st_on["running_count"] == 1
        assert st_on["models"][0]["name"] == "llama3.2:latest"
        assert st_on["running_models"][0]["name"] == "llama3.2:latest"


def test_quick_notes_crud_and_persistence(tmp_path: Path) -> None:
    notes_file = tmp_path / "notes.json"
    notes = QuickNotesPlugin(notes_file=notes_file)

    assert notes.get_state()["total"] == 0

    r1 = notes.handle_action("add", {"text": "Ship WinBar v0.3.0"})
    r2 = notes.handle_action("add", {"text": "Write plugin guide"})
    assert r1["ok"] is True and r2["ok"] is True
    assert notes.get_state()["total"] == 2

    note_id = r1["note"]["id"]
    r_tog = notes.handle_action("toggle", {"id": note_id})
    assert r_tog["ok"] is True
    assert r_tog["note"]["done"] is True
    assert notes.get_state()["done_count"] == 1

    # Reload from disk and verify persistence
    reloaded = QuickNotesPlugin(notes_file=notes_file)
    assert reloaded.get_state()["total"] == 2
    assert reloaded.get_state()["done_count"] == 1

    r_clear = reloaded.handle_action("clear_done")
    assert r_clear["ok"] is True
    assert r_clear["removed"] == 1
    assert reloaded.get_state()["total"] == 1

    remaining_id = reloaded.get_state()["notes"][0]["id"]
    r_del = reloaded.handle_action("delete", {"id": remaining_id})
    assert r_del["ok"] is True
    assert reloaded.get_state()["total"] == 0


def test_plugin_manager_discovery_toggle_and_persistence(tmp_path: Path) -> None:
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()
    config_file = tmp_path / "plugins.json"
    notes_file = tmp_path / "notes.json"

    # Drop a valid custom user plugin
    custom_code = """
from winbar.plugins.base import WinBarPlugin

class CustomPingPlugin(WinBarPlugin):
    id = "custom_ping"
    name = "Custom Ping"
    description = "User-authored test plugin"
    version = "0.1.0"

    def __init__(self):
        super().__init__(enabled=True)
        self.pings = 0

    def get_state(self):
        return {"pings": self.pings}

    def handle_action(self, action, payload=None):
        if action == "ping":
            self.pings += 1
            return {"ok": True, "message": "pong", "state": self.get_state()}
        return super().handle_action(action, payload)
"""
    (plugins_dir / "custom_ping.py").write_text(custom_code, encoding="utf-8")

    # Also drop a broken plugin to confirm isolation
    (plugins_dir / "broken_plugin.py").write_text("raise RuntimeError('boom')", encoding="utf-8")

    mgr = PluginManager(
        plugins_dir=plugins_dir,
        config_file=config_file,
        notes_file=notes_file,
    )

    ids = [p["id"] for p in mgr.list_plugins(include_state=False)]
    assert {"pomodoro", "ollama", "notes", "custom_ping"}.issubset(set(ids))
    assert len(mgr.get_summary()["load_errors"]) == 1

    # Dispatch action to custom plugin
    act = mgr.dispatch_action("custom_ping", "ping")
    assert act["ok"] is True
    assert act["message"] == "pong"
    assert act["state"]["pings"] == 1

    # Toggle custom plugin off & verify persistence in plugins.json
    tog = mgr.toggle_plugin("custom_ping", enabled=False)
    assert tog["ok"] is True
    assert tog["plugin"]["enabled"] is False
    assert config_file.exists()
    saved = json.loads(config_file.read_text(encoding="utf-8"))
    assert saved["enabled"]["custom_ping"] is False

    # Disabled plugin rejects actions
    disabled_act = mgr.dispatch_action("custom_ping", "ping")
    assert disabled_act["ok"] is False

    # Reload manager and verify disabled state persisted
    mgr2 = PluginManager(
        plugins_dir=plugins_dir,
        config_file=config_file,
        notes_file=notes_file,
    )
    assert mgr2.get_plugin("custom_ping").enabled is False
