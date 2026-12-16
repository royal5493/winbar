"""Edge-case, concurrency, resilience, CLI, and UI audit tests for WinBar."""

from __future__ import annotations

import concurrent.futures
import http.client
import json
import socket
import subprocess
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from winbar.cli import build_parser, find_available_port
from winbar.clipboard import ClipboardManager
from winbar.plugins import PluginManager
from winbar.plugins.builtins import OllamaPlugin, QuickNotesPlugin
from winbar.power import PowerManager
from winbar.server import create_app
from winbar.wsl import reclaim_memory


def test_clipboard_concurrent_access_and_wildcard_search(tmp_path: Path) -> None:
    """SQLite clipboard manager must remain thread-safe and escape SQL LIKE wildcards."""
    mgr = ClipboardManager(db_path=tmp_path / "clipboard.db")

    def worker(idx: int) -> None:
        entry = mgr.add_entry(f"item_{idx}_100%_test")
        assert entry is not None
        if idx % 3 == 0:
            mgr.toggle_pin(entry["id"])
        mgr.list_entries(query="100%")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(worker, i) for i in range(24)]
        for f in futures:
            f.result()

    # Exact literal match on '%' should not match unrelated rows
    mgr.add_entry("plain alpha entry")
    pct_matches = mgr.list_entries(query="100%", limit=100)
    assert len(pct_matches) == 24
    assert all("100%" in e["content"] for e in pct_matches)


def test_quick_notes_concurrent_atomic_writes(tmp_path: Path) -> None:
    """Concurrent adds/toggles on QuickNotesPlugin must preserve valid JSON and all entries."""
    notes_file = tmp_path / "notes.json"
    plugin = QuickNotesPlugin(notes_file=notes_file)

    def add_worker(idx: int) -> None:
        res = plugin.handle_action("add", {"text": f"Note #{idx} <script>alert(1)</script>"})
        assert res["ok"] is True

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(add_worker, i) for i in range(20)]
        for f in futures:
            f.result()

    state = plugin.get_state()
    assert state["total"] == 20

    # Persisted file must be valid JSON with all 20 notes
    persisted = json.loads(notes_file.read_text(encoding="utf-8"))
    assert len(persisted) == 20


def test_power_manager_handles_missing_powercfg_timeout_and_invalid_guid(tmp_path: Path) -> None:
    """PowerManager must degrade cleanly when powercfg is missing/times out and reject bad GUIDs."""
    mgr = PowerManager(state_file=tmp_path / "power_state.json")

    # Reject non-GUID strings before invoking powercfg
    assert mgr.set_scheme("not-a-guid; calc.exe") is False
    assert mgr.set_scheme("") is False

    with patch("winbar.power.subprocess.run", side_effect=FileNotFoundError("powercfg missing")):
        res = mgr.toggle_mode("focus")
        assert res["ok"] is False
        assert "unavailable" in res["message"].lower()

    with patch("winbar.power.subprocess.run", side_effect=subprocess.TimeoutExpired("powercfg", 4.0)):
        assert mgr.list_schemes() == []
        assert mgr.get_active_scheme() is None


def test_wsl_reclaim_handles_missing_timeout_oserror_and_utf16_stderr() -> None:
    """reclaim_memory(shutdown_wsl=True) must handle missing wsl.exe, timeouts, OSError, and UTF-16LE stderr."""
    with patch("winbar.wsl.os.name", "nt"):
        with patch("winbar.wsl.subprocess.run", side_effect=FileNotFoundError()):
            res = reclaim_memory(shutdown_wsl=True)
            assert res["ok"] is False
            assert "not found" in res["wsl_message"].lower()

        with patch("winbar.wsl.subprocess.run", side_effect=subprocess.TimeoutExpired("wsl.exe", 10.0)):
            res = reclaim_memory(shutdown_wsl=True)
            assert res["ok"] is False
            assert "timed out" in res["wsl_message"].lower()

        with patch("winbar.wsl.subprocess.run", side_effect=OSError("access denied")):
            res = reclaim_memory(shutdown_wsl=True)
            assert res["ok"] is False
            assert "unable to execute" in res["wsl_message"].lower()

        utf16_err = "WSL error: service stopped".encode("utf-16-le")
        fake_proc = subprocess.CompletedProcess(
            args=["wsl.exe", "--shutdown"], returncode=1, stdout=b"", stderr=utf16_err
        )
        with patch("winbar.wsl.subprocess.run", return_value=fake_proc):
            res = reclaim_memory(shutdown_wsl=True)
            assert res["ok"] is False
            assert "WSL error: service stopped" in res["wsl_message"]


def test_ollama_plugin_handles_http_exception_and_timeout() -> None:
    """OllamaPlugin must gracefully report offline on HTTPException or TimeoutError."""
    plugin = OllamaPlugin(timeout=0.2, cache_ttl=0.0)

    with patch("urllib.request.urlopen", side_effect=http.client.RemoteDisconnected("closed")):
        st = plugin.get_state(force_refresh=True)
        assert st["online"] is False

    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        st = plugin.get_state(force_refresh=True)
        assert st["online"] is False


def test_cli_port_auto_fallback_and_help() -> None:
    """find_available_port should skip an occupied port; CLI --help should show examples."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy_sock:
        busy_sock.bind(("127.0.0.1", 0))
        busy_sock.listen(1)
        busy_port = busy_sock.getsockname()[1]

        chosen = find_available_port("127.0.0.1", busy_port, max_attempts=10)
        assert chosen != busy_port
        assert chosen > busy_port

    help_text = build_parser().format_help()
    assert "Examples:" in help_text
    assert "auto-falls back" in help_text


def test_ui_assets_help_modal_logo_xss_escaping_and_api_edge_cases(tmp_path: Path) -> None:
    """Verify Liquid Glass UI includes Help modal, logo, shortcuts, XSS escaping, and clean API errors."""
    clip = ClipboardManager(db_path=tmp_path / "clip.db")
    plugins = PluginManager(
        plugins_dir=tmp_path / "plugins",
        config_file=tmp_path / "plugins.json",
        notes_file=tmp_path / "notes.json",
    )
    app = create_app(clipboard_manager=clip, plugin_manager=plugins)
    client = TestClient(app)

    # HTML checks: logo, beginner Quick Guide modal, ? help button
    html = client.get("/").text
    assert "/static/logo.jpg" in html
    assert 'id="help-modal"' in html
    assert "Welcome to WinBar" in html
    assert 'id="btn-help"' in html

    # JS checks: XSS escaping on port tags & keyboard shortcuts
    js = client.get("/static/app.js").text
    assert "escapeHtml(p.tag)" in js
    assert 'event.key === "/"' in js
    assert 'event.key === "Escape"' in js

    # API edge cases
    assert client.post("/api/ocr/capture", json={"mode": "invalid_mode"}).status_code == 400
    assert client.post("/api/clipboard/999999/copy").status_code == 404
    assert client.delete("/api/clipboard/999999").status_code == 404
    assert client.post("/api/plugins/nonexistent/toggle", json={"enabled": True}).status_code == 404
    assert client.post("/api/power/scheme", json={"guid": "bad-guid"}).status_code == 400
