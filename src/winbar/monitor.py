"""Live system telemetry monitor for WinBar."""

from __future__ import annotations

import os
import platform
import time
from dataclasses import asdict, dataclass
from typing import Any

import psutil


def format_bytes(num_bytes: float) -> str:
    """Format a byte count into a crisp human-readable string."""
    value = float(max(0.0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} TB"


def format_speed(bytes_per_sec: float) -> str:
    """Format a transfer rate in bytes/sec into a readable speed string."""
    return f"{format_bytes(bytes_per_sec)}/s"


@dataclass(slots=True)
class CpuMetrics:
    percent: float
    cores_logical: int
    cores_physical: int
    freq_mhz: float | None


@dataclass(slots=True)
class MemoryMetrics:
    used_bytes: int
    total_bytes: int
    available_bytes: int
    percent: float
    used_display: str
    total_display: str
    available_display: str


@dataclass(slots=True)
class DiskMetrics:
    mount: str
    used_bytes: int
    total_bytes: int
    free_bytes: int
    percent: float
    used_display: str
    total_display: str


@dataclass(slots=True)
class BatteryMetrics:
    present: bool
    percent: float | None
    plugged_in: bool | None
    secs_left: int | None
    status: str


@dataclass(slots=True)
class NetworkMetrics:
    upload_bps: float
    download_bps: float
    upload_display: str
    download_display: str
    bytes_sent_total: int
    bytes_recv_total: int


class SystemMonitor:
    """Stateful system telemetry sampler with accurate network speed deltas."""

    def __init__(self, disk_path: str | None = None) -> None:
        self.disk_path = disk_path or self._default_disk_path()
        try:
            self._last_net = psutil.net_io_counters()
        except Exception:
            self._last_net = None
        self._last_net_ts = time.monotonic()
        # Prime psutil CPU percent so subsequent non-blocking calls are accurate.
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass

    @staticmethod
    def _default_disk_path() -> str:
        if os.name == "nt":
            return os.environ.get("SystemDrive", "C:") + "\\"
        return "/"

    def sample_cpu(self, interval: float | None = None) -> CpuMetrics:
        pct = float(psutil.cpu_percent(interval=interval))
        try:
            freq = psutil.cpu_freq()
        except Exception:
            freq = None
        return CpuMetrics(
            percent=round(pct, 1),
            cores_logical=psutil.cpu_count(logical=True) or 1,
            cores_physical=psutil.cpu_count(logical=False) or 1,
            freq_mhz=round(freq.current, 0) if freq else None,
        )

    def sample_memory(self) -> MemoryMetrics:
        vm = psutil.virtual_memory()
        return MemoryMetrics(
            used_bytes=int(vm.used),
            total_bytes=int(vm.total),
            available_bytes=int(vm.available),
            percent=round(float(vm.percent), 1),
            used_display=format_bytes(vm.used),
            total_display=format_bytes(vm.total),
            available_display=format_bytes(vm.available),
        )

    def sample_disk(self) -> DiskMetrics:
        usage = psutil.disk_usage(self.disk_path)
        return DiskMetrics(
            mount=self.disk_path,
            used_bytes=int(usage.used),
            total_bytes=int(usage.total),
            free_bytes=int(usage.free),
            percent=round(float(usage.percent), 1),
            used_display=format_bytes(usage.used),
            total_display=format_bytes(usage.total),
        )

    def sample_battery(self) -> BatteryMetrics:
        try:
            batt = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        except Exception:
            batt = None
        if batt is None:
            return BatteryMetrics(
                present=False,
                percent=None,
                plugged_in=None,
                secs_left=None,
                status="Desktop / AC",
            )
        plugged = bool(batt.power_plugged)
        pct = round(float(batt.percent), 1)
        secs = None
        if batt.secsleft not in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED):
            secs = max(0, int(batt.secsleft))
        if plugged:
            status = "Charged" if pct >= 99.0 else "Charging"
        else:
            status = "On Battery"
        return BatteryMetrics(
            present=True,
            percent=pct,
            plugged_in=plugged,
            secs_left=secs,
            status=status,
        )

    def sample_network(self) -> NetworkMetrics:
        now = time.monotonic()
        try:
            current = psutil.net_io_counters()
        except Exception:
            current = None
        if current is None:
            return NetworkMetrics(
                upload_bps=0.0,
                download_bps=0.0,
                upload_display=format_speed(0.0),
                download_display=format_speed(0.0),
                bytes_sent_total=0,
                bytes_recv_total=0,
            )
        elapsed = max(now - self._last_net_ts, 1e-3)
        prev = self._last_net or current

        up_bps = max(0.0, (current.bytes_sent - prev.bytes_sent) / elapsed)
        down_bps = max(0.0, (current.bytes_recv - prev.bytes_recv) / elapsed)

        self._last_net = current
        self._last_net_ts = now

        return NetworkMetrics(
            upload_bps=round(up_bps, 1),
            download_bps=round(down_bps, 1),
            upload_display=format_speed(up_bps),
            download_display=format_speed(down_bps),
            bytes_sent_total=int(current.bytes_sent),
            bytes_recv_total=int(current.bytes_recv),
        )

    def snapshot(self, cpu_interval: float | None = None) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of all live system metrics."""
        uptime_secs = int(max(0.0, time.time() - psutil.boot_time()))
        return {
            "timestamp": time.time(),
            "hostname": platform.node(),
            "os": f"{platform.system()} {platform.release()}",
            "uptime_seconds": uptime_secs,
            "cpu": asdict(self.sample_cpu(interval=cpu_interval)),
            "memory": asdict(self.sample_memory()),
            "disk": asdict(self.sample_disk()),
            "battery": asdict(self.sample_battery()),
            "network": asdict(self.sample_network()),
        }
