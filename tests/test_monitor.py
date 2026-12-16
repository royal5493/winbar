"""Unit tests for WinBar live system monitor."""

from winbar.monitor import SystemMonitor, format_bytes, format_speed


def test_format_bytes_and_speed() -> None:
    assert format_bytes(0) == "0 B"
    assert format_bytes(512) == "512 B"
    assert format_bytes(1024) == "1.0 KB"
    assert format_bytes(1024 * 1024 * 2.5) == "2.5 MB"
    assert format_speed(2048) == "2.0 KB/s"


def test_system_monitor_snapshot_structure() -> None:
    monitor = SystemMonitor()
    snap = monitor.snapshot()

    assert "timestamp" in snap
    assert "hostname" in snap
    assert "uptime_seconds" in snap

    cpu = snap["cpu"]
    assert 0.0 <= cpu["percent"] <= 100.0
    assert cpu["cores_logical"] >= 1

    mem = snap["memory"]
    assert mem["total_bytes"] > 0
    assert 0.0 <= mem["percent"] <= 100.0
    assert mem["used_display"]
    assert mem["total_display"]

    disk = snap["disk"]
    assert disk["total_bytes"] > 0
    assert 0.0 <= disk["percent"] <= 100.0

    batt = snap["battery"]
    assert isinstance(batt["present"], bool)
    assert isinstance(batt["status"], str)

    net = snap["network"]
    assert net["upload_bps"] >= 0.0
    assert net["download_bps"] >= 0.0
    assert net["upload_display"].endswith("/s")
    assert net["download_display"].endswith("/s")
