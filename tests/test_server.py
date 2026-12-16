"""Integration tests for WinBar FastAPI local server & Liquid Glass UI v2 endpoints."""

import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from winbar import __version__
from winbar.caffeine import ES_CONTINUOUS, CaffeineManager
from winbar.clipboard import ClipboardManager
from winbar.plugins import PluginManager
from winbar.power import PowerManager
from winbar.server import create_app


def _make_client(tmp_path: Path) -> tuple[TestClient, ClipboardManager, CaffeineManager, PowerManager]:
    pwr = PowerManager(state_file=tmp_path / "power.json")
    clip = ClipboardManager(db_path=tmp_path / "clipboard.db")
    caff = CaffeineManager()
    plugins = PluginManager(
        plugins_dir=tmp_path / "plugins",
        config_file=tmp_path / "plugins.json",
        notes_file=tmp_path / "notes.json",
    )
    app = create_app(
        power_manager=pwr,
        clipboard_manager=clip,
        caffeine_manager=caff,
        plugin_manager=plugins,
    )
    return TestClient(app), clip, caff, pwr


def test_root_serves_liquid_glass_html(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)
    res = client.get("/")
    assert res.status_code == 200
    assert "WinBar" in res.text
    assert "/static/styles.css" in res.text
    assert "Clipboard History" in res.text
    assert "Quick Tools" in res.text
    assert "Plugins &amp; Widgets" in res.text
    assert "btn-voice-mic" in res.text


def test_static_assets_served(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)
    css = client.get("/static/styles.css")
    js = client.get("/static/app.js")
    assert css.status_code == 200
    assert "backdrop-filter" in css.text
    assert js.status_code == 200
    assert "/api/status" in js.text
    assert "/api/clipboard" in js.text
    assert "/api/caffeine" in js.text
    assert "/api/ocr/capture" in js.text
    assert "/api/plugins" in js.text
    assert "/api/voice/command" in js.text


def test_api_health_metrics_status_and_ports(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["version"] == __version__

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    m_data = metrics.json()
    assert "cpu" in m_data and "memory" in m_data and "network" in m_data

    status = client.get("/api/status")
    assert status.status_code == 200
    s_data = status.json()
    assert all(
        k in s_data
        for k in ("version", "metrics", "wsl", "power", "ports", "caffeine", "clipboard", "plugins")
    )

    ports = client.get("/api/ports")
    assert ports.status_code == 200
    p_data = ports.json()
    assert "count" in p_data and "ports" in p_data


def test_api_kill_self_rejected(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)
    res = client.post(f"/api/ports/{os.getpid()}/kill")
    assert res.status_code == 400


def test_api_wsl_reclaim_non_destructive(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)
    res = client.post("/api/wsl/reclaim", json={"shutdown_wsl": False})
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["shutdown_wsl"] is False


def test_api_clipboard_endpoints(tmp_path: Path) -> None:
    client, clip, _, _ = _make_client(tmp_path)
    e1 = clip.add_entry("alpha snippet")
    e2 = clip.add_entry("beta code block")
    assert e1 and e2

    # List & search
    res_all = client.get("/api/clipboard")
    assert res_all.status_code == 200
    assert res_all.json()["count"] == 2

    res_q = client.get("/api/clipboard?q=beta")
    assert res_q.status_code == 200
    assert res_q.json()["count"] == 1
    assert res_q.json()["entries"][0]["id"] == e2["id"]

    # Pin
    res_pin = client.post(f"/api/clipboard/{e1['id']}/pin")
    assert res_pin.status_code == 200
    assert res_pin.json()["entry"]["pinned"] is True

    # Copy
    with patch("winbar.clipboard.copy_to_clipboard", return_value=True):
        res_copy = client.post(f"/api/clipboard/{e1['id']}/copy")
        assert res_copy.status_code == 200
        assert res_copy.json()["ok"] is True

    # Clear unpinned removes e2, keeps pinned e1
    res_clear = client.post("/api/clipboard/clear")
    assert res_clear.status_code == 200
    assert res_clear.json()["removed"] == 1

    # Delete e1
    res_del = client.delete(f"/api/clipboard/{e1['id']}")
    assert res_del.status_code == 200
    assert client.get("/api/clipboard").json()["count"] == 0


def test_api_caffeine_endpoints(tmp_path: Path) -> None:
    client, _, caff, _ = _make_client(tmp_path)
    with patch.object(caff, "_set_execution_state", return_value=ES_CONTINUOUS):
        res_get = client.get("/api/caffeine")
        assert res_get.status_code == 200
        assert res_get.json()["active"] is False

        res_on = client.post("/api/caffeine", json={"enabled": True, "duration_minutes": 30})
        assert res_on.status_code == 200
        assert res_on.json()["status"]["active"] is True
        assert res_on.json()["status"]["duration_minutes"] == 30

        res_off = client.post("/api/caffeine", json={"enabled": False})
        assert res_off.status_code == 200
        assert res_off.json()["status"]["active"] is False


def test_api_ocr_capture_endpoint(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)
    fake_result = {
        "ok": True,
        "text": "WinBar OCR Result",
        "char_count": 17,
        "line_count": 1,
        "copied": True,
        "mode": "full",
        "resolution": "1920x1080",
        "message": "Extracted 17 chars (1 lines) and copied to clipboard.",
    }
    with patch("winbar.server.capture_and_ocr", return_value=fake_result):
        res = client.post("/api/ocr/capture", json={"mode": "full"})
        assert res.status_code == 200
        assert res.json()["text"] == "WinBar OCR Result"

    with patch("winbar.server.capture_and_ocr", return_value={"ok": False, "message": "OCR failed"}):
        res_err = client.post("/api/ocr/capture", json={"mode": "full"})
        assert res_err.status_code == 400


def test_api_auto_unplug_endpoint(tmp_path: Path) -> None:
    client, _, _, pwr = _make_client(tmp_path)
    with patch.object(pwr, "_read_power_plugged", return_value=True):
        res_get = client.get("/api/power/auto-unplug")
        assert res_get.status_code == 200
        assert res_get.json()["enabled"] is False

        res_post = client.post("/api/power/auto-unplug", json={"enabled": True})
        assert res_post.status_code == 200
        assert res_post.json()["enabled"] is True

        res_off = client.post("/api/power/auto-unplug", json={"enabled": False})
        assert res_off.status_code == 200
        assert res_off.json()["enabled"] is False


def test_api_plugins_endpoints(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)

    res_list = client.get("/api/plugins")
    assert res_list.status_code == 200
    body = res_list.json()
    assert body["count"] >= 3
    ids = {p["id"] for p in body["plugins"]}
    assert {"pomodoro", "ollama", "notes"}.issubset(ids)

    # Dispatch Pomodoro start action
    res_act = client.post("/api/plugins/pomodoro/action", json={"action": "start", "payload": {}})
    assert res_act.status_code == 200
    assert res_act.json()["state"]["running"] is True

    # Dispatch Quick Notes add action
    res_note = client.post(
        "/api/plugins/notes/action",
        json={"action": "add", "payload": {"text": "Test note via API"}},
    )
    assert res_note.status_code == 200
    assert res_note.json()["state"]["total"] == 1

    # Toggle Pomodoro disabled -> action should fail with 400
    res_tog = client.post("/api/plugins/pomodoro/toggle", json={"enabled": False})
    assert res_tog.status_code == 200
    assert res_tog.json()["plugin"]["enabled"] is False

    res_disabled_act = client.post("/api/plugins/pomodoro/action", json={"action": "pause"})
    assert res_disabled_act.status_code == 400

    # Unknown plugin returns 404
    assert client.post("/api/plugins/nonexistent/toggle").status_code == 404
    assert client.post("/api/plugins/nonexistent/action", json={"action": "ping"}).status_code == 404


def test_api_voice_command_endpoint(tmp_path: Path) -> None:
    client, *_ = _make_client(tmp_path)

    res_status = client.post("/api/voice/command", json={"transcript": "how is my cpu"})
    assert res_status.status_code == 200
    data = res_status.json()
    assert data["ok"] is True
    assert data["intent"] == "status"
    assert "CPU" in data["message"]

    res_pomo = client.post("/api/voice/command", json={"transcript": "start pomodoro"})
    assert res_pomo.status_code == 200
    assert res_pomo.json()["ok"] is True
    assert res_pomo.json()["intent"] == "pomodoro"

    res_unk = client.post("/api/voice/command", json={"transcript": "fly to mars"})
    assert res_unk.status_code == 200
    assert res_unk.json()["ok"] is False
    assert res_unk.json()["intent"] == "unknown"
