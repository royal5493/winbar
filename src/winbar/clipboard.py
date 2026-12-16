"""Smart Clipboard History with local SQLite storage and zero-dep Win32 polling."""

from __future__ import annotations

import contextlib
import ctypes
import os
import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

if os.name == "nt":
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32

    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.OpenClipboard.restype = wintypes.BOOL
    _user32.CloseClipboard.argtypes = []
    _user32.CloseClipboard.restype = wintypes.BOOL
    _user32.EmptyClipboard.argtypes = []
    _user32.EmptyClipboard.restype = wintypes.BOOL
    _user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    _user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = ctypes.c_void_p
    _user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    _user32.SetClipboardData.restype = ctypes.c_void_p

    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = ctypes.c_void_p
    _kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalUnlock.restype = wintypes.BOOL
    _kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalFree.restype = ctypes.c_void_p
else:  # pragma: no cover - non-Windows fallback
    _user32 = None
    _kernel32 = None


def read_clipboard_text() -> str | None:
    """Read Unicode text from the Windows clipboard using Win32 ctypes."""
    if os.name != "nt" or _user32 is None or _kernel32 is None:
        return None
    if not _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    if not _user32.OpenClipboard(None):
        return None
    try:
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            text = ctypes.wstring_at(ptr)
            return text if text else None
        finally:
            _kernel32.GlobalUnlock(handle)
    except Exception:
        return None
    finally:
        _user32.CloseClipboard()


def copy_to_clipboard(text: str) -> bool:
    """Write Unicode text to the Windows clipboard using Win32 ctypes."""
    if os.name != "nt" or _user32 is None or _kernel32 is None:
        return False
    encoded = (text + "\x00").encode("utf-16-le")
    size = len(encoded)

    if not _user32.OpenClipboard(None):
        return False
    hmem = None
    try:
        _user32.EmptyClipboard()
        hmem = _kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not hmem:
            return False
        ptr = _kernel32.GlobalLock(hmem)
        if not ptr:
            _kernel32.GlobalFree(hmem)
            hmem = None
            return False
        try:
            ctypes.memmove(ptr, encoded, size)
        finally:
            _kernel32.GlobalUnlock(hmem)

        if not _user32.SetClipboardData(CF_UNICODETEXT, hmem):
            _kernel32.GlobalFree(hmem)
            hmem = None
            return False
        # Ownership of hmem now belongs to the OS clipboard
        hmem = None
        return True
    except Exception:
        if hmem:
            _kernel32.GlobalFree(hmem)
        return False
    finally:
        _user32.CloseClipboard()


class ClipboardManager:
    """Manages persistent SQLite clipboard history and background polling."""

    def __init__(
        self,
        db_path: Path | None = None,
        poll_interval: float = 0.8,
        max_entries: int = 200,
    ) -> None:
        self.db_path = db_path or (Path.home() / ".winbar" / "clipboard.db")
        self.poll_interval = poll_interval
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_seen: str | None = None
        self._init_db()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS clipboard_entries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        content TEXT NOT NULL UNIQUE,
                        char_count INTEGER NOT NULL,
                        pinned INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_clipboard_sort "
                    "ON clipboard_entries (pinned DESC, created_at DESC)"
                )
                conn.commit()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        content = str(row["content"])
        preview = content.replace("\r\n", "\n").strip()
        if len(preview) > 220:
            preview = preview[:220] + "…"
        return {
            "id": int(row["id"]),
            "content": content,
            "preview": preview,
            "char_count": int(row["char_count"]),
            "pinned": bool(row["pinned"]),
            "created_at": float(row["created_at"]),
        }

    def add_entry(self, text: str, pinned: bool = False) -> dict[str, Any] | None:
        """Insert or bump a deduplicated clipboard entry."""
        if not text or not text.strip():
            return None
        now = time.time()
        char_count = len(text)
        with self._lock:
            with self._connect() as conn:
                existing = conn.execute(
                    "SELECT id, pinned FROM clipboard_entries WHERE content = ?",
                    (text,),
                ).fetchone()
                if existing is not None:
                    new_pinned = 1 if (pinned or existing["pinned"]) else 0
                    conn.execute(
                        "UPDATE clipboard_entries SET created_at = ?, char_count = ?, pinned = ? WHERE id = ?",
                        (now, char_count, new_pinned, existing["id"]),
                    )
                    entry_id = int(existing["id"])
                else:
                    cur = conn.execute(
                        "INSERT INTO clipboard_entries (content, char_count, pinned, created_at) "
                        "VALUES (?, ?, ?, ?)",
                        (text, char_count, 1 if pinned else 0, now),
                    )
                    entry_id = int(cur.lastrowid)
                    # Trim oldest unpinned entries beyond max_entries
                    conn.execute(
                        """
                        DELETE FROM clipboard_entries
                        WHERE pinned = 0 AND id NOT IN (
                            SELECT id FROM clipboard_entries
                            WHERE pinned = 0
                            ORDER BY created_at DESC
                            LIMIT ?
                        )
                        """,
                        (self.max_entries,),
                    )
                row = conn.execute(
                    "SELECT id, content, char_count, pinned, created_at "
                    "FROM clipboard_entries WHERE id = ?",
                    (entry_id,),
                ).fetchone()
                conn.commit()
                return self._row_to_dict(row) if row else None

    def list_entries(self, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
        """Return clipboard entries, pinned first, optionally filtered by substring."""
        limit = max(1, min(limit, 500))
        q = query.strip()
        with self._lock:
            with self._connect() as conn:
                if q:
                    escaped = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    rows = conn.execute(
                        """
                        SELECT id, content, char_count, pinned, created_at
                        FROM clipboard_entries
                        WHERE LOWER(content) LIKE ? ESCAPE '\\'
                        ORDER BY pinned DESC, created_at DESC
                        LIMIT ?
                        """,
                        (f"%{escaped}%", limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT id, content, char_count, pinned, created_at
                        FROM clipboard_entries
                        ORDER BY pinned DESC, created_at DESC
                        LIMIT ?
                        """,
                        (limit,),
                    ).fetchall()
                return [self._row_to_dict(r) for r in rows]

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT id, content, char_count, pinned, created_at "
                    "FROM clipboard_entries WHERE id = ?",
                    (entry_id,),
                ).fetchone()
                return self._row_to_dict(row) if row else None

    def copy_entry(self, entry_id: int) -> dict[str, Any]:
        """Copy an existing history entry back to the system clipboard."""
        entry = self.get_entry(entry_id)
        if entry is None:
            return {"ok": False, "message": f"Clipboard entry {entry_id} not found."}
        with self._lock:
            self._last_seen = entry["content"]
        copied = copy_to_clipboard(entry["content"])
        updated = self.add_entry(entry["content"], pinned=entry["pinned"])
        return {
            "ok": True,
            "copied": copied,
            "entry": updated or entry,
            "message": "Copied to clipboard." if copied else "Entry selected (OS clipboard unavailable).",
        }

    def toggle_pin(self, entry_id: int) -> dict[str, Any] | None:
        """Toggle the pinned flag on a clipboard entry."""
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT id, pinned FROM clipboard_entries WHERE id = ?",
                    (entry_id,),
                ).fetchone()
                if row is None:
                    return None
                new_pinned = 0 if row["pinned"] else 1
                conn.execute(
                    "UPDATE clipboard_entries SET pinned = ? WHERE id = ?",
                    (new_pinned, entry_id),
                )
                updated = conn.execute(
                    "SELECT id, content, char_count, pinned, created_at "
                    "FROM clipboard_entries WHERE id = ?",
                    (entry_id,),
                ).fetchone()
                conn.commit()
                return self._row_to_dict(updated) if updated else None

    def delete_entry(self, entry_id: int) -> bool:
        """Delete a single clipboard entry by ID."""
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "DELETE FROM clipboard_entries WHERE id = ?",
                    (entry_id,),
                )
                conn.commit()
                return cur.rowcount > 0

    def clear_unpinned(self) -> int:
        """Delete all unpinned clipboard entries, returning the number removed."""
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM clipboard_entries WHERE pinned = 0")
                conn.commit()
                return int(cur.rowcount)

    def get_summary(self) -> dict[str, Any]:
        """Return lightweight counts and polling state for dashboard status."""
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS total, SUM(CASE WHEN pinned = 1 THEN 1 ELSE 0 END) AS pinned "
                    "FROM clipboard_entries"
                ).fetchone()
                total = int(row["total"] or 0)
                pinned = int(row["pinned"] or 0)
        return {
            "total": total,
            "pinned": pinned,
            "polling": self.is_running,
            "db_path": str(self.db_path),
        }

    def poll_once(self) -> dict[str, Any] | None:
        """Read the current OS clipboard once and store it if changed."""
        text = read_clipboard_text()
        if not text or not text.strip():
            return None
        with self._lock:
            if text == self._last_seen:
                return None
            self._last_seen = text
        return self.add_entry(text)

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception:
                pass
            self._stop_event.wait(self.poll_interval)

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the background clipboard polling daemon thread."""
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop,
            name="winbar-clipboard-poller",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the background clipboard polling thread."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
