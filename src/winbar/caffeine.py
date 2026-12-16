"""Caffeine / Keep-Awake controller via Win32 SetThreadExecutionState."""

from __future__ import annotations

import ctypes
import os
import threading
import time
from typing import Any

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

VALID_PRESET_MINUTES = (0, 15, 30, 60)


def format_remaining(seconds: int | None) -> str:
    """Format remaining seconds as a compact human-readable timer string."""
    if seconds is None:
        return "Indefinite"
    seconds = max(0, int(seconds))
    hrs, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}h {mins:02d}m {secs:02d}s"
    return f"{mins:02d}m {secs:02d}s"


class CaffeineManager:
    """Prevents Windows system sleep & display turn-off with optional auto-expiry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: bool = False
        self._duration_minutes: int | None = None
        self._expires_at: float | None = None
        self._timer: threading.Timer | None = None

    @staticmethod
    def _set_execution_state(flags: int) -> int:
        if os.name != "nt":
            return 0
        try:
            kernel32 = ctypes.windll.kernel32
            kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint]
            kernel32.SetThreadExecutionState.restype = ctypes.c_uint
            return int(kernel32.SetThreadExecutionState(flags))
        except Exception:
            return 0

    def _cancel_timer_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _disable_locked(self) -> None:
        self._cancel_timer_locked()
        self._active = False
        self._duration_minutes = None
        self._expires_at = None
        self._set_execution_state(ES_CONTINUOUS)

    def _on_timer_expired(self) -> None:
        with self._lock:
            if self._active and self._expires_at is not None and time.time() >= self._expires_at - 0.5:
                self._disable_locked()

    def enable(self, duration_minutes: int = 0) -> dict[str, Any]:
        """Enable keep-awake mode. duration_minutes=0 means indefinite."""
        if duration_minutes < 0:
            return {
                "ok": False,
                "message": "Duration must be 0 (indefinite) or a positive number of minutes.",
                "status": self.get_status(),
            }

        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
        with self._lock:
            self._cancel_timer_locked()
            res = self._set_execution_state(flags)
            if os.name == "nt" and res == 0:
                return {
                    "ok": False,
                    "message": "Windows rejected SetThreadExecutionState.",
                    "status": self._status_locked(),
                }

            self._active = True
            self._duration_minutes = int(duration_minutes)
            if duration_minutes > 0:
                seconds = duration_minutes * 60
                self._expires_at = time.time() + seconds
                timer = threading.Timer(seconds, self._on_timer_expired)
                timer.daemon = True
                timer.start()
                self._timer = timer
                msg = f"Caffeine enabled for {duration_minutes} minutes."
            else:
                self._expires_at = None
                msg = "Caffeine enabled indefinitely."

            return {
                "ok": True,
                "message": msg,
                "status": self._status_locked(),
            }

    def disable(self) -> dict[str, Any]:
        """Disable keep-awake mode and allow normal Windows sleep."""
        with self._lock:
            self._disable_locked()
            return {
                "ok": True,
                "message": "Caffeine disabled. Normal sleep restored.",
                "status": self._status_locked(),
            }

    def _status_locked(self) -> dict[str, Any]:
        if self._active and self._expires_at is not None:
            remaining = int(round(self._expires_at - time.time()))
            if remaining <= 0:
                self._disable_locked()

        remaining_seconds: int | None = None
        if self._active and self._expires_at is not None:
            remaining_seconds = max(0, int(round(self._expires_at - time.time())))

        return {
            "supported": os.name == "nt",
            "active": self._active,
            "duration_minutes": self._duration_minutes,
            "indefinite": self._active and self._expires_at is None,
            "remaining_seconds": remaining_seconds,
            "remaining_display": (
                format_remaining(remaining_seconds) if self._active else "Off"
            ),
        }

    def get_status(self) -> dict[str, Any]:
        """Return current Caffeine state and remaining countdown."""
        with self._lock:
            return self._status_locked()
