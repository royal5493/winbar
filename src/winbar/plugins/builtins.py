"""Built-in WinBar v0.3.0 plugins: Pomodoro, Local Ollama Manager, Quick Notes."""

from __future__ import annotations

import http.client
import json
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from winbar.monitor import format_bytes
from winbar.plugins.base import WinBarPlugin


def _format_mmss(seconds: int) -> str:
    seconds = max(0, int(seconds))
    mins, secs = divmod(seconds, 60)
    return f"{mins:02d}:{secs:02d}"


class PomodoroPlugin(WinBarPlugin):
    """25m work / 5m break Pomodoro Focus Timer with live countdown state."""

    id = "pomodoro"
    name = "Pomodoro Focus Timer"
    description = "25-minute focus sprint & 5-minute break timer with live countdown."
    version = "1.0.0"
    icon = "🍅"
    builtin = True

    def __init__(
        self,
        work_minutes: int = 25,
        break_minutes: int = 5,
        enabled: bool = True,
    ) -> None:
        super().__init__(enabled=enabled)
        self._lock = threading.Lock()
        self.work_minutes = max(1, int(work_minutes))
        self.break_minutes = max(1, int(break_minutes))
        self._phase: str = "work"  # "work" | "break"
        self._running: bool = False
        self._remaining_seconds: float = float(self.work_minutes * 60)
        self._last_tick: float | None = None
        self._completed_sessions: int = 0

    def _phase_total_seconds(self) -> int:
        return (self.work_minutes if self._phase == "work" else self.break_minutes) * 60

    def _sync_locked(self) -> None:
        if not self._running or self._last_tick is None:
            return
        now = time.monotonic()
        elapsed = max(0.0, now - self._last_tick)
        self._last_tick = now
        self._remaining_seconds -= elapsed
        if self._remaining_seconds <= 0:
            if self._phase == "work":
                self._completed_sessions += 1
                self._phase = "break"
                self._remaining_seconds = float(self.break_minutes * 60)
            else:
                self._phase = "work"
                self._remaining_seconds = float(self.work_minutes * 60)
            self._running = False
            self._last_tick = None

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            self._sync_locked()
            total = self._phase_total_seconds()
            rem = max(0, int(round(self._remaining_seconds)))
            progress = round(((total - rem) / total) * 100.0, 1) if total > 0 else 0.0
            return {
                "phase": self._phase,
                "running": self._running,
                "remaining_seconds": rem,
                "remaining_display": _format_mmss(rem),
                "total_seconds": total,
                "progress_percent": min(100.0, max(0.0, progress)),
                "work_minutes": self.work_minutes,
                "break_minutes": self.break_minutes,
                "completed_sessions": self._completed_sessions,
            }

    def handle_action(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        act = (action or "").lower().strip()
        payload = payload or {}
        with self._lock:
            self._sync_locked()
            if act == "start":
                if not self._running:
                    self._running = True
                    self._last_tick = time.monotonic()
                msg = f"Pomodoro {self._phase} timer started ({_format_mmss(int(round(self._remaining_seconds)))})."
            elif act == "pause":
                self._running = False
                self._last_tick = None
                msg = f"Pomodoro paused at {_format_mmss(int(round(self._remaining_seconds)))}."
            elif act == "reset":
                self._running = False
                self._last_tick = None
                self._remaining_seconds = float(self._phase_total_seconds())
                msg = f"Pomodoro {self._phase} timer reset to {_format_mmss(int(round(self._remaining_seconds)))}."
            elif act == "switch_phase":
                target = str(payload.get("phase", "")).lower().strip()
                if target not in {"work", "break"}:
                    target = "break" if self._phase == "work" else "work"
                self._phase = target
                self._running = False
                self._last_tick = None
                self._remaining_seconds = float(self._phase_total_seconds())
                msg = f"Switched Pomodoro to {target} phase ({_format_mmss(int(round(self._remaining_seconds)))})."
            else:
                return {
                    "ok": False,
                    "message": f"Unsupported Pomodoro action: '{action}'.",
                    "state": self._state_unlocked_copy(),
                }

        return {"ok": True, "message": msg, "state": self.get_state()}

    def _state_unlocked_copy(self) -> dict[str, Any]:
        total = self._phase_total_seconds()
        rem = max(0, int(round(self._remaining_seconds)))
        progress = round(((total - rem) / total) * 100.0, 1) if total > 0 else 0.0
        return {
            "phase": self._phase,
            "running": self._running,
            "remaining_seconds": rem,
            "remaining_display": _format_mmss(rem),
            "total_seconds": total,
            "progress_percent": min(100.0, max(0.0, progress)),
            "work_minutes": self.work_minutes,
            "break_minutes": self.break_minutes,
            "completed_sessions": self._completed_sessions,
        }


class OllamaPlugin(WinBarPlugin):
    """Queries local Ollama API (/api/tags & /api/ps) gracefully with a short timeout."""

    id = "ollama"
    name = "Local Ollama AI Manager"
    description = "Inspect installed & actively loaded local Ollama models on 127.0.0.1:11434."
    version = "1.0.0"
    icon = "🦙"
    builtin = True

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 0.6,
        cache_ttl: float = 5.0,
        enabled: bool = True,
    ) -> None:
        super().__init__(enabled=enabled)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.cache_ttl = cache_ttl
        self._lock = threading.Lock()
        self._cached_state: dict[str, Any] | None = None
        self._cached_at: float = 0.0

    def _fetch_json(self, endpoint: str) -> dict[str, Any] | None:
        url = f"{self.base_url}{endpoint}"
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                if resp.status != 200:
                    return None
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw)
                return data if isinstance(data, dict) else None
        except (
            urllib.error.URLError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            ValueError,
        ):
            return None

    def _query_ollama(self) -> dict[str, Any]:
        tags_data = self._fetch_json("/api/tags")
        if tags_data is None:
            return {
                "online": False,
                "endpoint": self.base_url,
                "model_count": 0,
                "running_count": 0,
                "models": [],
                "running_models": [],
                "message": "Ollama is offline (start `ollama serve` on 127.0.0.1:11434).",
            }

        ps_data = self._fetch_json("/api/ps") or {}

        models: list[dict[str, Any]] = []
        for m in tags_data.get("models", []) or []:
            if not isinstance(m, dict):
                continue
            size = int(m.get("size") or 0)
            details = m.get("details") if isinstance(m.get("details"), dict) else {}
            models.append(
                {
                    "name": str(m.get("name") or m.get("model") or "unknown"),
                    "size_bytes": size,
                    "size_display": format_bytes(size),
                    "parameter_size": details.get("parameter_size"),
                    "quantization": details.get("quantization_level"),
                }
            )

        running_models: list[dict[str, Any]] = []
        for rm in ps_data.get("models", []) or []:
            if not isinstance(rm, dict):
                continue
            size_vram = int(rm.get("size_vram") or rm.get("size") or 0)
            running_models.append(
                {
                    "name": str(rm.get("name") or rm.get("model") or "unknown"),
                    "vram_bytes": size_vram,
                    "vram_display": format_bytes(size_vram),
                }
            )

        return {
            "online": True,
            "endpoint": self.base_url,
            "model_count": len(models),
            "running_count": len(running_models),
            "models": models,
            "running_models": running_models,
            "message": f"Online · {len(models)} installed, {len(running_models)} running.",
        }

    def get_state(self, force_refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if (
                not force_refresh
                and self._cached_state is not None
                and (now - self._cached_at) < self.cache_ttl
            ):
                return self._cached_state

        state = self._query_ollama()
        with self._lock:
            self._cached_state = state
            self._cached_at = time.monotonic()
        return state

    def handle_action(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        act = (action or "").lower().strip()
        if act == "refresh":
            state = self.get_state(force_refresh=True)
            return {
                "ok": True,
                "message": state["message"],
                "state": state,
            }
        return {
            "ok": False,
            "message": f"Unsupported Ollama action: '{action}'.",
            "state": self.get_state(),
        }


class QuickNotesPlugin(WinBarPlugin):
    """Instant local Markdown/text scratchpad notes persisted in ~/.winbar/notes.json."""

    id = "notes"
    name = "Quick Scratchpad Notes"
    description = "Instant local scratchpad checklist persisted in ~/.winbar/notes.json."
    version = "1.0.0"
    icon = "📝"
    builtin = True

    def __init__(self, notes_file: Path | None = None, enabled: bool = True) -> None:
        super().__init__(enabled=enabled)
        self.notes_file = notes_file or (Path.home() / ".winbar" / "notes.json")
        self._lock = threading.Lock()
        self._notes: list[dict[str, Any]] = self._load_notes()

    def _load_notes(self) -> list[dict[str, Any]]:
        try:
            if self.notes_file.exists():
                raw = json.loads(self.notes_file.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [n for n in raw if isinstance(n, dict) and "id" in n and "text" in n]
        except Exception:
            pass
        return []

    def _save_notes(self) -> None:
        tmp_path: Path | None = None
        try:
            self.notes_file.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps(self._notes, indent=2)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(self.notes_file.parent),
                prefix=".notes_",
                suffix=".tmp",
                delete=False,
            ) as tf:
                tf.write(data)
                tmp_path = Path(tf.name)
            os.replace(tmp_path, self.notes_file)
        except Exception:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _state_locked(self) -> dict[str, Any]:
        done_count = sum(1 for n in self._notes if n.get("done"))
        return {
            "notes": list(self._notes),
            "total": len(self._notes),
            "done_count": done_count,
            "pending_count": len(self._notes) - done_count,
        }

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return self._state_locked()

    def handle_action(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        act = (action or "").lower().strip()
        payload = payload or {}
        with self._lock:
            if act == "add":
                text = str(payload.get("text") or "").strip()
                if not text:
                    return {
                        "ok": False,
                        "message": "Note text cannot be empty.",
                        "state": self._state_locked(),
                    }
                note = {
                    "id": uuid.uuid4().hex[:8],
                    "text": text,
                    "done": False,
                    "created_at": time.time(),
                }
                self._notes.insert(0, note)
                self._save_notes()
                return {
                    "ok": True,
                    "note": note,
                    "message": "Added quick note.",
                    "state": self._state_locked(),
                }

            if act == "toggle":
                note_id = str(payload.get("id") or "").strip()
                for note in self._notes:
                    if note["id"] == note_id:
                        note["done"] = not bool(note.get("done"))
                        self._save_notes()
                        return {
                            "ok": True,
                            "note": note,
                            "message": "Marked note done." if note["done"] else "Marked note active.",
                            "state": self._state_locked(),
                        }
                return {
                    "ok": False,
                    "message": f"Note '{note_id}' not found.",
                    "state": self._state_locked(),
                }

            if act == "delete":
                note_id = str(payload.get("id") or "").strip()
                before = len(self._notes)
                self._notes = [n for n in self._notes if n["id"] != note_id]
                if len(self._notes) == before:
                    return {
                        "ok": False,
                        "message": f"Note '{note_id}' not found.",
                        "state": self._state_locked(),
                    }
                self._save_notes()
                return {
                    "ok": True,
                    "message": "Deleted note.",
                    "state": self._state_locked(),
                }

            if act == "clear_done":
                before = len(self._notes)
                self._notes = [n for n in self._notes if not n.get("done")]
                removed = before - len(self._notes)
                self._save_notes()
                return {
                    "ok": True,
                    "removed": removed,
                    "message": f"Cleared {removed} completed note(s).",
                    "state": self._state_locked(),
                }

            return {
                "ok": False,
                "message": f"Unsupported Quick Notes action: '{action}'.",
                "state": self._state_locked(),
            }
