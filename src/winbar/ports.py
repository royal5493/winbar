"""Live listening TCP port scanner & 1-click dev port killer for WinBar."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Any

import psutil

COMMON_DEV_PORTS: dict[int, str] = {
    3000: "React / Next.js / Express",
    3001: "Dev Server Alt",
    3002: "Dev Server Alt",
    4000: "GraphQL / Phoenix",
    4200: "Angular",
    4321: "Astro",
    5000: "Flask / Python",
    5173: "Vite",
    5174: "Vite Alt",
    5432: "PostgreSQL",
    5500: "Live Server",
    6379: "Redis",
    8000: "FastAPI / Django / Uvicorn",
    8001: "API Alt",
    8080: "HTTP Alt / Spring / Webpack",
    8081: "Metro / Proxy",
    8443: "HTTPS Dev",
    8787: "Wrangler / Workers",
    8888: "Jupyter",
    9000: "PHP / Sonar / Dev",
    9229: "Node Inspector",
    27017: "MongoDB",
}

PROTECTED_PIDS = {0, 4} if os.name == "nt" else {0, 1}


@dataclass(slots=True)
class ListeningPort:
    port: int
    pid: int
    process_name: str
    address: str
    is_dev_port: bool
    tag: str | None
    is_self: bool
    killable: bool


def scan_listening_ports(include_all: bool = True) -> list[dict[str, Any]]:
    """Scan live listening TCP ports using psutil and highlight common dev ports."""
    current_pid = os.getpid()
    seen: set[tuple[int, int]] = set()
    results: list[ListeningPort] = []

    try:
        connections = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, PermissionError, OSError):
        connections = []

    proc_name_cache: dict[int, str] = {}

    for conn in connections:
        if conn.status != psutil.CONN_LISTEN or not conn.laddr:
            continue

        port = int(conn.laddr.port)
        pid = int(conn.pid) if conn.pid is not None else 0
        key = (port, pid)
        if key in seen:
            continue
        seen.add(key)

        is_dev = port in COMMON_DEV_PORTS
        if not include_all and not is_dev:
            continue

        if pid in proc_name_cache:
            pname = proc_name_cache[pid]
        elif pid <= 0:
            pname = "System"
        else:
            try:
                pname = psutil.Process(pid).name()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pname = "Protected Process"
            proc_name_cache[pid] = pname

        is_self = pid == current_pid
        killable = (pid not in PROTECTED_PIDS) and (not is_self) and (pid > 0)

        results.append(
            ListeningPort(
                port=port,
                pid=pid,
                process_name=pname,
                address=str(conn.laddr.ip),
                is_dev_port=is_dev,
                tag=COMMON_DEV_PORTS.get(port),
                is_self=is_self,
                killable=killable,
            )
        )

    # Sort dev ports first, then ascending by port number
    results.sort(key=lambda item: (not item.is_dev_port, item.port, item.pid))
    return [asdict(item) for item in results]


def kill_process_by_pid(pid: int, timeout: float = 3.0) -> dict[str, Any]:
    """Terminate a process by PID with safety guards against system/self PIDs."""
    current_pid = os.getpid()
    if pid in PROTECTED_PIDS or pid <= 0:
        return {"ok": False, "pid": pid, "message": "Refused to terminate protected system PID."}
    if pid == current_pid:
        return {"ok": False, "pid": pid, "message": "Refused to terminate WinBar itself."}

    try:
        proc = psutil.Process(pid)
        pname = proc.name()
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
        except psutil.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)
        return {
            "ok": True,
            "pid": pid,
            "process_name": pname,
            "message": f"Terminated {pname} (PID {pid}).",
        }
    except psutil.NoSuchProcess:
        return {"ok": False, "pid": pid, "message": f"Process PID {pid} is no longer running."}
    except psutil.AccessDenied:
        return {
            "ok": False,
            "pid": pid,
            "message": f"Access denied terminating PID {pid}. Try running WinBar elevated.",
        }
    except Exception as exc:
        return {"ok": False, "pid": pid, "message": f"Failed to terminate PID {pid}: {exc}"}
