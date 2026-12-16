"""Unit tests for WinBar Instant Screenshot OCR."""

from pathlib import Path
from unittest.mock import patch

from PIL import Image

from winbar.clipboard import ClipboardManager
from winbar.ocr import capture_and_ocr


def test_capture_and_ocr_success_and_clipboard_sync(tmp_path: Path) -> None:
    clip = ClipboardManager(db_path=tmp_path / "clipboard.db")
    fake_img = Image.new("RGB", (320, 180), color=(20, 30, 50))

    with (
        patch("winbar.ocr.os.name", "nt"),
        patch("winbar.ocr.ImageGrab.grab", return_value=fake_img),
        patch("winbar.ocr.run_windows_ocr", return_value=(True, "Hello WinBar OCR\nLine 2", "")),
        patch("winbar.ocr.copy_to_clipboard", return_value=True) as mock_copy,
    ):
        res = capture_and_ocr(mode="full", clipboard_manager=clip)
        assert res["ok"] is True
        assert res["text"] == "Hello WinBar OCR\nLine 2"
        assert res["char_count"] == len("Hello WinBar OCR\nLine 2")
        assert res["line_count"] == 2
        assert res["copied"] is True
        assert res["resolution"] == "320x180"
        mock_copy.assert_called_once_with("Hello WinBar OCR\nLine 2")

    # Verify extracted text was also recorded in clipboard history
    entries = clip.list_entries()
    assert len(entries) == 1
    assert entries[0]["content"] == "Hello WinBar OCR\nLine 2"


def test_capture_and_ocr_no_text_found() -> None:
    fake_img = Image.new("RGB", (100, 100), color=(0, 0, 0))
    with (
        patch("winbar.ocr.os.name", "nt"),
        patch("winbar.ocr.ImageGrab.grab", return_value=fake_img),
        patch("winbar.ocr.run_windows_ocr", return_value=(True, "", "")),
    ):
        res = capture_and_ocr(mode="full")
        assert res["ok"] is True
        assert res["text"] == ""
        assert res["copied"] is False
        assert "No readable text" in res["message"]


def test_capture_and_ocr_handles_engine_error_and_invalid_mode() -> None:
    bad = capture_and_ocr(mode="invalid_mode")
    assert bad["ok"] is False

    fake_img = Image.new("RGB", (100, 100), color=(0, 0, 0))
    with (
        patch("winbar.ocr.os.name", "nt"),
        patch("winbar.ocr.ImageGrab.grab", return_value=fake_img),
        patch("winbar.ocr.run_windows_ocr", return_value=(False, "", "OCR engine unavailable")),
    ):
        err = capture_and_ocr(mode="full")
        assert err["ok"] is False
        assert "OCR engine unavailable" in err["message"]
