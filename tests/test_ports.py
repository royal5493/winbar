"""Unit tests for WinBar dev port scanner and safe PID killer."""

import os
import socket

from winbar.ports import COMMON_DEV_PORTS, kill_process_by_pid, scan_listening_ports


def test_scan_detects_local_listening_socket() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    bound_port = sock.getsockname()[1]
    try:
        ports = scan_listening_ports(include_all=True)
        matching = [p for p in ports if p["port"] == bound_port]
        assert matching, f"Expected to find listening socket on port {bound_port}"
        entry = matching[0]
        assert entry["pid"] == os.getpid()
        assert entry["is_self"] is True
        assert entry["killable"] is False
    finally:
        sock.close()


def test_common_dev_ports_contains_expected_ports() -> None:
    for expected in (3000, 3001, 4200, 5173, 8000, 8080):
        assert expected in COMMON_DEV_PORTS


def test_kill_process_guards_protected_and_self_pids() -> None:
    res_zero = kill_process_by_pid(0)
    assert res_zero["ok"] is False

    res_sys = kill_process_by_pid(4)
    assert res_sys["ok"] is False

    res_self = kill_process_by_pid(os.getpid())
    assert res_self["ok"] is False
    assert "WinBar" in res_self["message"]
