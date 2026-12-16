"""Unit tests for WinBar v0.3.0 Voice-to-Action Command Engine."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from winbar.caffeine import ES_CONTINUOUS, CaffeineManager
from winbar.clipboard import ClipboardManager
from winbar.monitor import SystemMonitor
from winbar.plugins import PluginManager
from winbar.power import PowerManager
from winbar.voice import execute_voice_command, parse_voice_command


@pytest.mark.parametrize(
    ("transcript", "expected_intent", "expected_params"),
    [
        ("kill port 3000", "kill_port", {"port": 3000}),
        ("Stop port 5173!", "kill_port", {"port": 5173}),
        ("focus mode on", "power_mode", {"mode": "focus"}),
        ("battery mode", "power_mode", {"mode": "battery"}),
        ("normal mode", "power_mode", {"mode": "normal"}),
        ("focus mode off", "power_mode", {"mode": "normal"}),
        ("reclaim ram", "reclaim_ram", {"shutdown_wsl": False}),
        ("free memory", "reclaim_ram", {"shutdown_wsl": False}),
        ("shutdown wsl", "reclaim_ram", {"shutdown_wsl": True}),
        ("caffeine 30 minutes", "caffeine", {"enabled": True, "duration_minutes": 30}),
        ("keep awake for 1 hour", "caffeine", {"enabled": True, "duration_minutes": 60}),
        ("keep awake", "caffeine", {"enabled": True, "duration_minutes": 0}),
        ("caffeine off", "caffeine", {"enabled": False, "duration_minutes": 0}),
        ("start pomodoro", "pomodoro", {"action": "start"}),
        ("pause pomodoro", "pomodoro", {"action": "pause"}),
        ("reset pomodoro", "pomodoro", {"action": "reset"}),
        ("screenshot ocr", "ocr", {"mode": "full"}),
        ("capture text active window", "ocr", {"mode": "active_window"}),
        ("status", "status", {}),
        ("how is my cpu?", "status", {}),
        ("order a pizza please", "unknown", {}),
    ],
)
def test_parse_voice_command_variants(
    transcript: str,
    expected_intent: str,
    expected_params: dict,
) -> None:
    parsed = parse_voice_command(transcript)
    assert parsed["intent"] == expected_intent
    assert parsed["params"] == expected_params


def test_execute_voice_commands_end_to_end(tmp_path: Path) -> None:
    managers = {
        "monitor": SystemMonitor(),
        "power": PowerManager(state_file=tmp_path / "power.json"),
        "clipboard": ClipboardManager(db_path=tmp_path / "clip.db"),
        "caffeine": CaffeineManager(),
        "plugins": PluginManager(
            plugins_dir=tmp_path / "plugins",
            config_file=tmp_path / "plugins.json",
            notes_file=tmp_path / "notes.json",
        ),
    }

    # Status
    r_status = execute_voice_command("how is my cpu", managers)
    assert r_status["ok"] is True
    assert r_status["intent"] == "status"
    assert "CPU" in r_status["message"]

    # Pomodoro start & pause
    r_pomo = execute_voice_command("start pomodoro", managers)
    assert r_pomo["ok"] is True
    assert r_pomo["intent"] == "pomodoro"
    assert r_pomo["result"]["state"]["running"] is True

    r_pomo_pause = execute_voice_command("pause pomodoro", managers)
    assert r_pomo_pause["ok"] is True
    assert r_pomo_pause["result"]["state"]["running"] is False

    # Caffeine on & off
    with patch.object(managers["caffeine"], "_set_execution_state", return_value=ES_CONTINUOUS):
        r_caff = execute_voice_command("caffeine 30 minutes", managers)
        assert r_caff["ok"] is True
        assert r_caff["result"]["status"]["active"] is True
        assert r_caff["result"]["status"]["duration_minutes"] == 30

        r_caff_off = execute_voice_command("caffeine off", managers)
        assert r_caff_off["ok"] is True
        assert r_caff_off["result"]["status"]["active"] is False

    # Kill port (mocked port scan + killer)
    fake_ports = [{"port": 3000, "pid": 43210, "process_name": "node.exe", "killable": True}]
    with (
        patch("winbar.voice.scan_listening_ports", return_value=fake_ports),
        patch(
            "winbar.voice.kill_process_by_pid",
            return_value={"ok": True, "pid": 43210, "message": "Terminated node.exe (PID 43210)."},
        ),
    ):
        r_kill = execute_voice_command("kill port 3000", managers)
        assert r_kill["ok"] is True
        assert "43210" in r_kill["message"]

    # OCR capture (mocked)
    with patch(
        "winbar.voice.capture_and_ocr",
        return_value={"ok": True, "text": "Hello", "message": "Extracted 5 chars."},
    ):
        r_ocr = execute_voice_command("screenshot ocr", managers)
        assert r_ocr["ok"] is True
        assert r_ocr["intent"] == "ocr"

    # Unknown command
    r_unk = execute_voice_command("do a backflip", managers)
    assert r_unk["ok"] is False
    assert r_unk["intent"] == "unknown"
    assert "examples" in r_unk["result"]
