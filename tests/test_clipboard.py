"""Unit tests for WinBar Smart Clipboard History."""

from pathlib import Path
from unittest.mock import patch

from winbar.clipboard import ClipboardManager


def test_clipboard_add_deduplicate_and_search(tmp_path: Path) -> None:
    mgr = ClipboardManager(db_path=tmp_path / "clipboard.db")

    # Whitespace-only entries are ignored
    assert mgr.add_entry("   \n\t  ") is None

    e1 = mgr.add_entry("print('hello winbar')")
    e2 = mgr.add_entry("SELECT * FROM users;")
    assert e1 is not None and e2 is not None
    assert e1["char_count"] == len("print('hello winbar')")

    # Duplicate content updates timestamp and keeps same ID (deduplicated)
    e1_again = mgr.add_entry("print('hello winbar')")
    assert e1_again is not None
    assert e1_again["id"] == e1["id"]

    entries = mgr.list_entries()
    assert len(entries) == 2
    assert entries[0]["id"] == e1["id"]  # bumped to top

    # Search filtering (case-insensitive)
    found = mgr.list_entries(query="select")
    assert len(found) == 1
    assert found[0]["id"] == e2["id"]


def test_clipboard_pin_delete_and_clear_unpinned(tmp_path: Path) -> None:
    mgr = ClipboardManager(db_path=tmp_path / "clipboard.db")

    e1 = mgr.add_entry("first snippet")
    e2 = mgr.add_entry("second snippet")
    e3 = mgr.add_entry("third snippet")
    assert e1 and e2 and e3

    # Pin first entry -> pinned entries sort first
    pinned = mgr.toggle_pin(e1["id"])
    assert pinned is not None and pinned["pinned"] is True
    listed = mgr.list_entries()
    assert listed[0]["id"] == e1["id"]

    # Delete single entry
    assert mgr.delete_entry(e2["id"]) is True
    assert mgr.delete_entry(99999) is False

    # Clear unpinned keeps pinned entry intact
    removed = mgr.clear_unpinned()
    assert removed == 1
    remaining = mgr.list_entries()
    assert len(remaining) == 1
    assert remaining[0]["id"] == e1["id"]
    assert remaining[0]["pinned"] is True


def test_clipboard_poll_once_and_copy_entry(tmp_path: Path) -> None:
    mgr = ClipboardManager(db_path=tmp_path / "clipboard.db")

    with patch("winbar.clipboard.read_clipboard_text", return_value="copied text 123"):
        first = mgr.poll_once()
        assert first is not None
        assert first["content"] == "copied text 123"
        # Same clipboard content is skipped on next poll
        assert mgr.poll_once() is None

    with patch("winbar.clipboard.copy_to_clipboard", return_value=True) as mock_copy:
        res = mgr.copy_entry(first["id"])
        assert res["ok"] is True
        assert res["copied"] is True
        mock_copy.assert_called_once_with("copied text 123")

    missing = mgr.copy_entry(9999)
    assert missing["ok"] is False
