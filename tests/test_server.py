"""Integration tests for WinBar FastAPI local server & Liquid Glass UI endpoints."""

import os
from pathlib import Path

from fastapi.testclient import TestClient

from winbar.power import PowerManager
from winbar.server import create_app


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(power_manager=PowerManager(state_file=tmp_path / "power.json"))
    return TestClient(app)


def test_root_serves_liquid_glass_html(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.get("/")
    assert res.status_code == 200
    assert "WinBar" in res.text
    assert "/static/styles.css" in res.text


def test_static_assets_served(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    css = client.get("/static/styles.css")
    js = client.get("/static/app.js")
    assert css.status_code == 200
    assert "backdrop-filter" in css.text
    assert js.status_code == 200
    assert "/api/status" in js.text


def test_api_health_metrics_status_and_ports(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    m_data = metrics.json()
    assert "cpu" in m_data and "memory" in m_data and "network" in m_data

    status = client.get("/api/status")
    assert status.status_code == 200
    s_data = status.json()
    assert all(k in s_data for k in ("version", "metrics", "wsl", "power", "ports"))

    ports = client.get("/api/ports")
    assert ports.status_code == 200
    p_data = ports.json()
    assert "count" in p_data and "ports" in p_data


def test_api_kill_self_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.post(f"/api/ports/{os.getpid()}/kill")
    assert res.status_code == 400


def test_api_wsl_reclaim_non_destructive(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.post("/api/wsl/reclaim", json={"shutdown_wsl": False})
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["shutdown_wsl"] is False
