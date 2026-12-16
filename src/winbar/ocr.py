"""Instant Screenshot OCR using Pillow ImageGrab + Windows Native WinRT OcrEngine."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any

if os.name == "nt":
    from ctypes import wintypes

from PIL import ImageGrab

from winbar.clipboard import ClipboardManager, copy_to_clipboard

# PowerShell 5.1+ WinRT script that invokes Windows.Media.Ocr.OcrEngine with zero downloads.
_WINRT_OCR_SCRIPT = r"""
param([Parameter(Mandatory=$true)][string]$ImagePath)
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Runtime.WindowsRuntime

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.FileAccessMode, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrResult, Windows.Media.Ocr, ContentType=WindowsRuntime] | Out-Null

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    Write-Error "Windows OCR engine unavailable for current user profile languages."
    exit 2
}

$storageFile = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await-WinRT ($storageFile.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$ocrResult = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

$lines = @()
foreach ($line in $ocrResult.Lines) {
    $lines += $line.Text
}
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::Write(($lines -join "`n"))
"""


def get_active_window_bbox() -> tuple[int, int, int, int] | None:
    """Return (left, top, right, bottom) of the foreground Windows window, if valid."""
    if os.name != "nt":
        return None
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if width < 20 or height < 20:
            return None
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        return None


def run_windows_ocr(image_path: Path, timeout: float = 20.0) -> tuple[bool, str, str]:
    """Run Windows native WinRT OcrEngine on an image file.

    Returns (ok, extracted_text, error_message).
    """
    if os.name != "nt":
        return False, "", "Windows native OCR is only available on Windows."
    if not image_path.exists():
        return False, "", f"Image file not found: {image_path}"

    script_file: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".ps1", delete=False, encoding="utf-8"
        ) as tf:
            tf.write(_WINRT_OCR_SCRIPT)
            script_file = Path(tf.name)

        res = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_file),
                "-ImagePath",
                str(image_path.resolve()),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "Windows OCR failed.").strip()
            return False, "", err
        return True, res.stdout.strip(), ""
    except FileNotFoundError:
        return False, "", "powershell.exe was not found on this system."
    except subprocess.TimeoutExpired:
        return False, "", "Windows OCR timed out."
    except Exception as exc:
        return False, "", f"OCR execution error: {exc}"
    finally:
        if script_file is not None:
            try:
                script_file.unlink(missing_ok=True)
            except OSError:
                pass


def capture_and_ocr(
    mode: str = "full",
    bbox: tuple[int, int, int, int] | None = None,
    clipboard_manager: ClipboardManager | None = None,
) -> dict[str, Any]:
    """Capture the screen (or active window/region), run Windows OCR, and copy text to clipboard."""
    mode = (mode or "full").lower().strip()
    if mode not in {"full", "active_window", "region"}:
        return {
            "ok": False,
            "text": "",
            "char_count": 0,
            "copied": False,
            "mode": mode,
            "message": f"Unsupported OCR capture mode: {mode}",
        }

    if os.name != "nt":
        return {
            "ok": False,
            "text": "",
            "char_count": 0,
            "copied": False,
            "mode": mode,
            "message": "Windows native OCR is only available on Windows.",
        }

    capture_bbox = bbox
    if mode == "active_window" and capture_bbox is None:
        capture_bbox = get_active_window_bbox()

    temp_img: Path | None = None
    try:
        img = ImageGrab.grab(bbox=capture_bbox, all_screens=(capture_bbox is None))
        width, height = img.size
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            temp_img = Path(tf.name)
        img.save(temp_img, format="PNG")
    except Exception as exc:
        return {
            "ok": False,
            "text": "",
            "char_count": 0,
            "copied": False,
            "mode": mode,
            "message": f"Screen capture failed: {exc}",
        }

    try:
        ok, text, err = run_windows_ocr(temp_img)
    finally:
        if temp_img is not None:
            try:
                temp_img.unlink(missing_ok=True)
            except OSError:
                pass

    if not ok:
        return {
            "ok": False,
            "text": "",
            "char_count": 0,
            "copied": False,
            "mode": mode,
            "resolution": f"{width}x{height}",
            "message": err or "Windows OCR failed.",
        }

    if not text:
        return {
            "ok": True,
            "text": "",
            "char_count": 0,
            "copied": False,
            "mode": mode,
            "resolution": f"{width}x{height}",
            "message": "No readable text found on screen.",
        }

    copied = copy_to_clipboard(text)
    if clipboard_manager is not None:
        clipboard_manager.add_entry(text)

    line_count = len(text.splitlines())
    return {
        "ok": True,
        "text": text,
        "char_count": len(text),
        "line_count": line_count,
        "copied": copied,
        "mode": mode,
        "resolution": f"{width}x{height}",
        "message": (
            f"Extracted {len(text)} chars ({line_count} lines) and copied to clipboard."
            if copied
            else f"Extracted {len(text)} chars ({line_count} lines)."
        ),
    }
