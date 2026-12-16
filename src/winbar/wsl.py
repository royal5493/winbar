"""WSL2 vmmem detector & standby RAM reclaimer for WinBar."""

from __future__ import annotations

import ctypes
import gc
import os
import subprocess
from dataclasses import asdict, dataclass
from typing import Any

import psutil

from winbar.monitor import format_bytes

WSL_PROCESS_NAMES = {"vmmem", "vmmemwsl", "vmmem.exe", "vmmemwsl.exe"}


@dataclass(slots=True)
class WslProcessInfo:
    pid: int
    name: str
    rss_bytes: int
    rss_display: str


def detect_wsl_processes() -> list[WslProcessInfo]:
    """Detect running WSL2 virtual machine memory processes (vmmem / vmmemWSL)."""
    found: list[WslProcessInfo] = []
    for proc in psutil.process_iter(attrs=["pid", "name", "memory_info"]):
        try:
            name = (proc.info.get("name") or "").strip()
            if name.lower() in WSL_PROCESS_NAMES:
                mem = proc.info.get("memory_info")
                rss = int(mem.rss) if mem else 0
                found.append(
                    WslProcessInfo(
                        pid=int(proc.info["pid"]),
                        name=name,
                        rss_bytes=rss,
                        rss_display=format_bytes(rss),
                    )
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return found


def list_running_wsl_distros(timeout: float = 2.5) -> list[str]:
    """Query currently running WSL2 distributions via `wsl --list --running --quiet`."""
    if os.name != "nt":
        return []
    try:
        res = subprocess.run(
            ["wsl.exe", "--list", "--running", "--quiet"],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if res.returncode != 0:
            return []
        # wsl.exe often outputs UTF-16LE on Windows
        raw = res.stdout
        if b"\x00" in raw:
            text = raw.decode("utf-16-le", errors="ignore")
        else:
            text = raw.decode("utf-8", errors="ignore")
        distros = [line.strip().lstrip("\ufeff") for line in text.splitlines() if line.strip()]
        return distros
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []


def get_wsl_and_standby_status() -> dict[str, Any]:
    """Return current WSL2 vmmem usage and system standby/available memory info."""
    procs = detect_wsl_processes()
    total_wsl_bytes = sum(p.rss_bytes for p in procs)
    vm = psutil.virtual_memory()
    distros = list_running_wsl_distros() if procs else []

    return {
        "wsl_running": bool(procs),
        "wsl_processes": [asdict(p) for p in procs],
        "wsl_total_bytes": total_wsl_bytes,
        "wsl_total_display": format_bytes(total_wsl_bytes),
        "running_distros": distros,
        "system_available_bytes": int(vm.available),
        "system_available_display": format_bytes(vm.available),
        "system_used_bytes": int(vm.used),
        "system_used_display": format_bytes(vm.used),
        "system_total_bytes": int(vm.total),
        "system_total_display": format_bytes(vm.total),
        "system_percent": round(float(vm.percent), 1),
    }


def _trim_current_working_set() -> bool:
    """Trim WinBar's own working set via Win32 SetProcessWorkingSetSize."""
    if os.name != "nt":
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetCurrentProcess()
        # Passing -1, -1 instructs Windows to trim pages from the working set.
        return bool(kernel32.SetProcessWorkingSetSize(handle, ctypes.c_size_t(-1), ctypes.c_size_t(-1)))
    except Exception:
        return False


def _trim_user_processes_working_sets() -> int:
    """Best-effort working set trim for accessible user-owned processes via Win32 API."""
    if os.name != "nt":
        return 0
    trimmed = 0
    try:
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_QUERY_INFORMATION = 0x0400
        current_pid = os.getpid()

        for proc in psutil.process_iter(attrs=["pid"]):
            pid = proc.info["pid"]
            if pid in (0, 4, current_pid):
                continue
            handle = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_INFORMATION, False, pid)
            if handle:
                try:
                    if psapi.EmptyWorkingSet(handle):
                        trimmed += 1
                finally:
                    kernel32.CloseHandle(handle)
    except Exception:
        return trimmed
    return trimmed


def reclaim_memory(shutdown_wsl: bool = False) -> dict[str, Any]:
    """Reclaim standby/working-set RAM and optionally execute `wsl --shutdown`.

    Args:
        shutdown_wsl: If True, runs `wsl.exe --shutdown` to immediately free vmmem RAM.
    """
    before_vm = psutil.virtual_memory()
    before_wsl = sum(p.rss_bytes for p in detect_wsl_processes())

    actions: list[str] = []
    wsl_shutdown_ok: bool | None = None
    wsl_message = ""

    if shutdown_wsl:
        if os.name != "nt":
            wsl_shutdown_ok = False
            wsl_message = "WSL shutdown is only supported on Windows."
        else:
            try:
                res = subprocess.run(
                    ["wsl.exe", "--shutdown"],
                    capture_output=True,
                    timeout=10.0,
                    check=False,
                )
                wsl_shutdown_ok = res.returncode == 0
                if wsl_shutdown_ok:
                    actions.append("wsl --shutdown executed")
                    wsl_message = "WSL2 virtual machine shut down cleanly."
                else:
                    raw_err = res.stderr or res.stdout or b""
                    if b"\x00" in raw_err:
                        decoded = raw_err.decode("utf-16-le", errors="ignore")
                    else:
                        decoded = raw_err.decode("utf-8", errors="ignore")
                    wsl_message = decoded.strip().lstrip("\ufeff") or "wsl --shutdown returned non-zero."
            except FileNotFoundError:
                wsl_shutdown_ok = False
                wsl_message = "wsl.exe not found on this machine."
            except subprocess.TimeoutExpired:
                wsl_shutdown_ok = False
                wsl_message = "wsl --shutdown timed out."
            except OSError as exc:
                wsl_shutdown_ok = False
                wsl_message = f"Unable to execute wsl.exe: {exc}"

    gc_collected = gc.collect()
    actions.append(f"Python GC collected {gc_collected} objects")

    if _trim_current_working_set():
        actions.append("Trimmed WinBar working set")

    trimmed_count = _trim_user_processes_working_sets()
    if trimmed_count > 0:
        actions.append(f"Trimmed working sets across {trimmed_count} user processes")

    after_vm = psutil.virtual_memory()
    after_wsl = sum(p.rss_bytes for p in detect_wsl_processes())
    freed_bytes = max(0, int(after_vm.available) - int(before_vm.available))
    wsl_freed_bytes = max(0, before_wsl - after_wsl)

    return {
        "ok": True if wsl_shutdown_ok is not False else False,
        "shutdown_wsl": shutdown_wsl,
        "wsl_shutdown_ok": wsl_shutdown_ok,
        "wsl_message": wsl_message,
        "actions": actions,
        "freed_bytes": freed_bytes,
        "freed_display": format_bytes(freed_bytes),
        "wsl_freed_bytes": wsl_freed_bytes,
        "wsl_freed_display": format_bytes(wsl_freed_bytes),
        "available_after_display": format_bytes(after_vm.available),
        "status": get_wsl_and_standby_status(),
    }
