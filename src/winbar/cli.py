"""CLI entrypoint for WinBar (`winbar`, `winbar --web-only`, `winbar --status`)."""

from __future__ import annotations

import argparse
import socket
import threading
import time
import webbrowser
from typing import Sequence

import uvicorn

from winbar import __version__
from winbar.caffeine import CaffeineManager
from winbar.clipboard import ClipboardManager
from winbar.monitor import SystemMonitor
from winbar.plugins import PluginManager
from winbar.ports import scan_listening_ports
from winbar.power import PowerManager
from winbar.server import create_app
from winbar.wsl import get_wsl_and_standby_status


def print_status_summary() -> int:
    """Print a crisp, human-readable system telemetry snapshot to stdout."""
    monitor = SystemMonitor()
    # Brief 120ms sample for an accurate one-shot CPU & network delta
    time.sleep(0.12)
    snap = monitor.snapshot(cpu_interval=None)
    wsl = get_wsl_and_standby_status()
    power = PowerManager().get_status()
    dev_ports = scan_listening_ports(include_all=False)
    clip_summary = ClipboardManager().get_summary()
    caff_status = CaffeineManager().get_status()
    plugin_summary = PluginManager().get_summary()

    cpu = snap["cpu"]
    mem = snap["memory"]
    disk = snap["disk"]
    batt = snap["battery"]
    net = snap["network"]

    batt_str = (
        f"{batt['percent']}% ({batt['status']})"
        if batt["present"]
        else batt["status"]
    )
    active_plan = (
        power["active_scheme"]["name"]
        if power.get("active_scheme")
        else "Unavailable"
    )
    wsl_str = (
        f"Running ({wsl['wsl_total_display']})"
        if wsl["wsl_running"]
        else "Idle (0 B)"
    )

    lines = [
        f"WinBar v{__version__}  |  {snap['hostname']} ({snap['os']})",
        "-" * 58,
        f"  CPU      : {cpu['percent']:>5.1f}%  ({cpu['cores_physical']}P/{cpu['cores_logical']}L cores)",
        f"  RAM      : {mem['percent']:>5.1f}%  ({mem['used_display']} / {mem['total_display']} | Avail {mem['available_display']})",
        f"  Disk     : {disk['percent']:>5.1f}%  ({disk['used_display']} / {disk['total_display']} on {disk['mount']})",
        f"  Battery  : {batt_str}",
        f"  Network  : Down {net['download_display']}  |  Up {net['upload_display']}",
        f"  WSL2     : {wsl_str}",
        f"  Power    : {active_plan}  [Mode: {power.get('mode', 'normal').title()} | Auto-Unplug: {'On' if power.get('auto_unplug') else 'Off'}]",
        f"  Caffeine : {caff_status['remaining_display']}",
        f"  Clipboard: {clip_summary['total']} saved ({clip_summary['pinned']} pinned)",
        f"  Plugins  : {plugin_summary['enabled']}/{plugin_summary['total']} enabled ({plugin_summary['user_count']} custom)",
        f"  DevPorts : {len(dev_ports)} active"
        + (
            " -> " + ", ".join(f":{p['port']} ({p['process_name']})" for p in dev_ports[:6])
            if dev_ports
            else " (none detected)"
        ),
        "-" * 58,
    ]
    print("\n".join(lines))
    return 0


def find_available_port(host: str, preferred_port: int, max_attempts: int = 20) -> int:
    """Return `preferred_port` if bindable, else probe subsequent ports up to `max_attempts`."""
    start = max(1024, min(int(preferred_port), 65535))
    for offset in range(max(1, max_attempts)):
        candidate = start + offset
        if candidate > 65535:
            break
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, candidate))
                return candidate
            except OSError:
                continue
    # Final OS-assigned ephemeral port fallback
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="winbar",
        description="WinBar — Ultra-Light Liquid Glass Windows Tray Super-Toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  winbar                   Launch system tray + Liquid Glass dashboard\n"
            "  winbar --web-only        Launch dashboard only (no tray icon)\n"
            "  winbar --status          Print a live one-shot telemetry summary & exit\n"
            "  winbar --port 42000      Bind to a custom port (auto-falls back if busy)\n"
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"winbar {__version__}",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print a crisp live system & dev-port status summary and exit.",
    )
    parser.add_argument(
        "--web-only",
        action="store_true",
        help="Launch only the local Liquid Glass web dashboard without the system tray icon.",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not automatically open the Liquid Glass dashboard in the default browser.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind the local dashboard server (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=41920,
        help="Preferred port for the local dashboard server; auto-falls back if busy (default: 41920).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.status:
        return print_status_summary()

    selected_port = find_available_port(args.host, args.port)
    if selected_port != args.port:
        print(f"Port {args.port} is already in use — automatically using port {selected_port}.")

    url = f"http://{args.host}:{selected_port}"
    monitor = SystemMonitor()
    power_manager = PowerManager()
    clipboard_manager = ClipboardManager()
    caffeine_manager = CaffeineManager()
    plugin_manager = PluginManager()

    clipboard_manager.start()
    power_manager.start_auto_unplug_watcher()

    app = create_app(
        monitor=monitor,
        power_manager=power_manager,
        clipboard_manager=clipboard_manager,
        caffeine_manager=caffeine_manager,
        plugin_manager=plugin_manager,
    )

    config = uvicorn.Config(
        app,
        host=args.host,
        port=selected_port,
        log_level="warning",
    )
    server = uvicorn.Server(config)

    def _cleanup() -> None:
        clipboard_manager.stop()
        power_manager.stop_auto_unplug_watcher()
        caffeine_manager.disable()

    if args.web_only:
        print(f"WinBar Liquid Glass Dashboard running at {url} (Ctrl+C to stop)")
        if not args.no_open:
            threading.Timer(0.6, webbrowser.open, args=(url,)).start()
        try:
            server.run()
        finally:
            _cleanup()
        return 0

    # Launch Uvicorn in background thread and run native Windows tray icon on main thread
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    print(f"WinBar tray active  |  Liquid Glass UI: {url}")
    if not args.no_open:
        threading.Timer(0.7, webbrowser.open, args=(url,)).start()

    from winbar.tray import WinBarTray

    def _stop_server() -> None:
        _cleanup()
        server.should_exit = True

    tray = WinBarTray(
        dashboard_url=url,
        power_manager=power_manager,
        caffeine_manager=caffeine_manager,
        clipboard_manager=clipboard_manager,
        on_quit=_stop_server,
    )
    try:
        tray.run()
    except KeyboardInterrupt:
        _stop_server()
    return 0
