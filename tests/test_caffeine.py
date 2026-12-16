"""Unit tests for WinBar Caffeine / Keep-Awake controller."""

import time
from unittest.mock import patch

from winbar.caffeine import (
    ES_CONTINUOUS,
    ES_DISPLAY_REQUIRED,
    ES_SYSTEM_REQUIRED,
    CaffeineManager,
    format_remaining,
)


def test_format_remaining() -> None:
    assert format_remaining(None) == "Indefinite"
    assert format_remaining(0) == "00m 00s"
    assert format_remaining(95) == "01m 35s"
    assert format_remaining(3665) == "1h 01m 05s"


def test_caffeine_enable_indefinite_and_disable() -> None:
    mgr = CaffeineManager()
    with patch.object(mgr, "_set_execution_state", return_value=ES_CONTINUOUS) as mock_set:
        res = mgr.enable(duration_minutes=0)
        assert res["ok"] is True
        assert res["status"]["active"] is True
        assert res["status"]["indefinite"] is True
        assert res["status"]["remaining_seconds"] is None
        mock_set.assert_called_with(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)

        off = mgr.disable()
        assert off["ok"] is True
        assert off["status"]["active"] is False
        assert off["status"]["remaining_display"] == "Off"
        mock_set.assert_called_with(ES_CONTINUOUS)


def test_caffeine_timed_duration_and_expiry() -> None:
    mgr = CaffeineManager()
    with patch.object(mgr, "_set_execution_state", return_value=ES_CONTINUOUS):
        res = mgr.enable(duration_minutes=15)
        assert res["ok"] is True
        status = res["status"]
        assert status["active"] is True
        assert status["indefinite"] is False
        assert status["duration_minutes"] == 15
        assert status["remaining_seconds"] is not None
        assert 850 <= status["remaining_seconds"] <= 900

        # Simulate timer expiry
        mgr._expires_at = time.time() - 1
        expired_status = mgr.get_status()
        assert expired_status["active"] is False
        assert expired_status["remaining_display"] == "Off"


def test_caffeine_rejects_negative_duration() -> None:
    mgr = CaffeineManager()
    res = mgr.enable(duration_minutes=-5)
    assert res["ok"] is False
