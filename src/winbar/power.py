"""Windows Focus / Battery power scheme manager via native `powercfg`."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Standard Windows power scheme GUIDs
GUID_BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
GUID_HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
GUID_POWER_SAVER = "a1841308-3541-4fab-bc81-f71556f20b4a"

SCHEME_LINE_RE = re.compile(
    r"Power Scheme GUID:\s*([0-9a-fA-F-]{36})\s*\(([^)]+)\)\s*(\*)?",
    re.IGNORECASE,
)


@dataclass(slots=True)
class PowerScheme:
    guid: str
    name: str
    active: bool = False


class PowerManager:
    """Manages Windows power plans and Focus/Battery mode toggling with clean restore."""

    def __init__(self, state_file: Path | None = None) -> None:
        self.state_file = state_file or (Path.home() / ".winbar" / "power_state.json")
        self._state: dict[str, Any] = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        try:
            if self.state_file.exists():
                return json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {"mode": "normal", "previous_guid": None}

    def _save_state(self) -> None:
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
        except Exception:
            pass

    @staticmethod
    def _run_powercfg(args: list[str], timeout: float = 4.0) -> subprocess.CompletedProcess[str] | None:
        if os.name != "nt":
            return None
        try:
            return subprocess.run(
                ["powercfg", *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return None

    def list_schemes(self) -> list[PowerScheme]:
        """List all installed Windows power schemes."""
        res = self._run_powercfg(["/list"])
        if res is None or res.returncode != 0:
            return []
        schemes: list[PowerScheme] = []
        for line in res.stdout.splitlines():
            match = SCHEME_LINE_RE.search(line)
            if match:
                schemes.append(
                    PowerScheme(
                        guid=match.group(1).lower(),
                        name=match.group(2).strip(),
                        active=bool(match.group(3)),
                    )
                )
        return schemes

    def get_active_scheme(self) -> PowerScheme | None:
        """Return the currently active Windows power scheme."""
        res = self._run_powercfg(["/getactivescheme"])
        if res is None or res.returncode != 0:
            return None
        match = SCHEME_LINE_RE.search(res.stdout)
        if not match:
            return None
        return PowerScheme(
            guid=match.group(1).lower(),
            name=match.group(2).strip(),
            active=True,
        )

    def _resolve_target_guid(self, mode: str, schemes: list[PowerScheme]) -> str | None:
        """Find the best matching power scheme GUID for 'focus', 'battery', or 'balanced'."""
        available = {s.guid: s for s in schemes}
        if mode == "focus":
            if GUID_HIGH_PERF in available:
                return GUID_HIGH_PERF
            for s in schemes:
                if any(k in s.name.lower() for k in ("high", "ultimate", "performance")):
                    return s.guid
            return GUID_BALANCED if GUID_BALANCED in available else (schemes[0].guid if schemes else None)
        if mode == "battery":
            if GUID_POWER_SAVER in available:
                return GUID_POWER_SAVER
            for s in schemes:
                if any(k in s.name.lower() for k in ("saver", "battery", "eco")):
                    return s.guid
            return GUID_BALANCED if GUID_BALANCED in available else (schemes[0].guid if schemes else None)
        if mode == "balanced":
            if GUID_BALANCED in available:
                return GUID_BALANCED
            for s in schemes:
                if "balanced" in s.name.lower():
                    return s.guid
            return schemes[0].guid if schemes else None
        return None

    def set_scheme(self, guid: str) -> bool:
        """Activate a Windows power scheme by GUID."""
        res = self._run_powercfg(["/setactive", guid])
        return bool(res is not None and res.returncode == 0)

    def get_status(self) -> dict[str, Any]:
        """Return current active power plan, available schemes, and Focus/Battery mode state."""
        active = self.get_active_scheme()
        schemes = self.list_schemes()
        return {
            "supported": os.name == "nt" and active is not None,
            "mode": self._state.get("mode", "normal"),
            "previous_guid": self._state.get("previous_guid"),
            "active_scheme": asdict(active) if active else None,
            "schemes": [asdict(s) for s in schemes],
        }

    def toggle_mode(self, mode: str) -> dict[str, Any]:
        """Toggle 'focus' (High Performance) or 'battery' (Power Saver), or restore previous plan.

        Calling toggle_mode with the already-active mode (or mode='normal') restores the previous scheme.
        """
        mode = mode.lower().strip()
        if mode not in {"focus", "battery", "balanced", "normal"}:
            return {"ok": False, "message": f"Unsupported power mode: {mode}", "status": self.get_status()}

        active = self.get_active_scheme()
        schemes = self.list_schemes()
        if active is None:
            return {
                "ok": False,
                "message": "powercfg is unavailable on this platform.",
                "status": self.get_status(),
            }

        current_mode = self._state.get("mode", "normal")

        # Toggle OFF if clicking the same active mode or explicitly requesting 'normal'
        if mode == "normal" or mode == current_mode:
            restore_guid = self._state.get("previous_guid") or self._resolve_target_guid("balanced", schemes)
            ok = self.set_scheme(restore_guid) if restore_guid else False
            self._state["mode"] = "normal"
            self._state["previous_guid"] = None
            self._save_state()
            return {
                "ok": ok,
                "mode": "normal",
                "message": "Restored previous power scheme." if ok else "Could not restore previous power scheme.",
                "status": self.get_status(),
            }

        # Save previous scheme only when transitioning from normal
        if current_mode == "normal":
            self._state["previous_guid"] = active.guid

        target_guid = self._resolve_target_guid(mode, schemes)
        if not target_guid:
            return {
                "ok": False,
                "message": f"No matching Windows power scheme found for '{mode}' mode.",
                "status": self.get_status(),
            }

        ok = self.set_scheme(target_guid)
        if ok:
            self._state["mode"] = mode
            self._save_state()
            new_active = self.get_active_scheme()
            plan_name = new_active.name if new_active else target_guid
            return {
                "ok": True,
                "mode": mode,
                "message": f"Switched to {mode.title()} Mode ({plan_name}).",
                "status": self.get_status(),
            }

        return {
            "ok": False,
            "mode": current_mode,
            "message": f"Failed to switch power scheme to {target_guid}.",
            "status": self.get_status(),
        }
