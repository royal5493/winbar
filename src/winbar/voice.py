"""Natural-language Voice-to-Action Command Engine for WinBar."""

from __future__ import annotations

import re
from typing import Any

from winbar.ocr import capture_and_ocr
from winbar.ports import kill_process_by_pid, scan_listening_ports
from winbar.wsl import reclaim_memory

_PORT_KILL_RE = re.compile(
    r"\b(?:kill|stop|close|terminate|end|free)\s+(?:the\s+)?port\s+(\d{2,5})\b",
    re.IGNORECASE,
)
_CAFFEINE_DUR_RE = re.compile(
    r"\b(\d+)\s*(?:(h|hr|hrs|hour|hours)|(m|min|mins|minute|minutes))\b",
    re.IGNORECASE,
)

SUPPORTED_EXAMPLES = [
    "kill port 3000",
    "focus mode on",
    "battery mode",
    "normal mode",
    "reclaim ram",
    "caffeine 30 minutes",
    "caffeine off",
    "start pomodoro",
    "pause pomodoro",
    "screenshot ocr",
    "status",
]


def parse_voice_command(transcript: str) -> dict[str, Any]:
    """Parse a natural-language voice or text command into a structured intent."""
    raw = (transcript or "").strip()
    cleaned = re.sub(r"[?!.,;]+", " ", raw.lower()).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)

    if not cleaned:
        return {"intent": "unknown", "params": {}, "transcript": raw}

    # 1. Kill / stop port <number>
    m_port = _PORT_KILL_RE.search(cleaned)
    if m_port:
        port = int(m_port.group(1))
        if 1 <= port <= 65535:
            return {"intent": "kill_port", "params": {"port": port}, "transcript": raw}

    # 2. Power modes (focus / battery / normal / balanced)
    if any(k in cleaned for k in ("focus mode off", "battery mode off", "normal mode", "balanced mode", "restore power", "reset power")):
        return {"intent": "power_mode", "params": {"mode": "normal"}, "transcript": raw}
    if any(k in cleaned for k in ("focus mode", "high performance", "performance mode")):
        return {"intent": "power_mode", "params": {"mode": "focus"}, "transcript": raw}
    if any(k in cleaned for k in ("battery mode", "power saver", "eco mode", "save battery")):
        return {"intent": "power_mode", "params": {"mode": "battery"}, "transcript": raw}

    # 3. Reclaim RAM / WSL shutdown
    if any(k in cleaned for k in ("shutdown wsl", "shut down wsl", "stop wsl", "kill wsl")):
        return {"intent": "reclaim_ram", "params": {"shutdown_wsl": True}, "transcript": raw}
    if any(k in cleaned for k in ("reclaim ram", "free memory", "free ram", "trim ram", "clean memory", "clear ram", "reclaim memory")):
        return {"intent": "reclaim_ram", "params": {"shutdown_wsl": False}, "transcript": raw}

    # 4. Caffeine / Keep-Awake
    if any(k in cleaned for k in ("caffeine off", "stop caffeine", "disable caffeine", "turn off caffeine", "allow sleep", "sleep mode")):
        return {"intent": "caffeine", "params": {"enabled": False, "duration_minutes": 0}, "transcript": raw}
    if any(k in cleaned for k in ("caffeine", "keep awake", "stay awake", "prevent sleep")):
        duration_minutes = 0
        m_dur = _CAFFEINE_DUR_RE.search(cleaned)
        if m_dur:
            val = int(m_dur.group(1))
            if m_dur.group(2):  # hours
                duration_minutes = val * 60
            else:  # minutes
                duration_minutes = val
        return {
            "intent": "caffeine",
            "params": {"enabled": True, "duration_minutes": duration_minutes},
            "transcript": raw,
        }

    # 5. Pomodoro Focus Timer
    if "pomodoro" in cleaned or "focus timer" in cleaned:
        if any(k in cleaned for k in ("pause", "stop", "halt")):
            return {"intent": "pomodoro", "params": {"action": "pause"}, "transcript": raw}
        if any(k in cleaned for k in ("reset", "restart", "clear")):
            return {"intent": "pomodoro", "params": {"action": "reset"}, "transcript": raw}
        if "break" in cleaned:
            return {"intent": "pomodoro", "params": {"action": "switch_phase", "phase": "break"}, "transcript": raw}
        return {"intent": "pomodoro", "params": {"action": "start"}, "transcript": raw}

    # 6. Screenshot OCR
    if any(k in cleaned for k in ("screenshot ocr", "capture text", "read screen", "screen ocr", "extract text", "ocr")):
        mode = "active_window" if "window" in cleaned else "full"
        return {"intent": "ocr", "params": {"mode": mode}, "transcript": raw}

    # 7. System Status / Telemetry query
    if any(
        k in cleaned
        for k in (
            "status",
            "how is my cpu",
            "how's my cpu",
            "cpu usage",
            "how much ram",
            "memory usage",
            "ram usage",
            "battery level",
            "system info",
            "telemetry",
        )
    ):
        return {"intent": "status", "params": {}, "transcript": raw}

    return {"intent": "unknown", "params": {}, "transcript": raw}


def execute_voice_command(transcript: str, managers: dict[str, Any]) -> dict[str, Any]:
    """Parse and execute a voice/text command against WinBar managers."""
    parsed = parse_voice_command(transcript)
    intent = parsed["intent"]
    params = parsed["params"]

    if intent == "kill_port":
        target_port = int(params["port"])
        ports = scan_listening_ports(include_all=True)
        matches = [p for p in ports if int(p["port"]) == target_port]
        if not matches:
            return {
                "ok": False,
                "intent": intent,
                "transcript": parsed["transcript"],
                "params": params,
                "message": f"No listening process found on port :{target_port}.",
                "result": None,
            }
        # Kill the first killable matching PID (or report why it couldn't be killed)
        match = next((m for m in matches if m.get("killable")), matches[0])
        res = kill_process_by_pid(int(match["pid"]))
        return {
            "ok": bool(res.get("ok")),
            "intent": intent,
            "transcript": parsed["transcript"],
            "params": params,
            "message": res.get("message") or f"Processed port :{target_port}.",
            "result": res,
        }

    if intent == "power_mode":
        pwr = managers.get("power")
        if pwr is None:
            return {
                "ok": False,
                "intent": intent,
                "transcript": parsed["transcript"],
                "params": params,
                "message": "Power manager is unavailable.",
                "result": None,
            }
        res = pwr.toggle_mode(params["mode"])
        return {
            "ok": bool(res.get("ok")),
            "intent": intent,
            "transcript": parsed["transcript"],
            "params": params,
            "message": res.get("message") or f"Updated power mode to {params['mode']}.",
            "result": res,
        }

    if intent == "reclaim_ram":
        shutdown_wsl = bool(params.get("shutdown_wsl", False))
        res = reclaim_memory(shutdown_wsl=shutdown_wsl)
        msg = (
            res.get("wsl_message")
            if shutdown_wsl and res.get("wsl_message")
            else f"Reclaimed {res.get('freed_display', '0 B')} · Available RAM: {res.get('available_after_display', '--')}."
        )
        return {
            "ok": bool(res.get("ok")),
            "intent": intent,
            "transcript": parsed["transcript"],
            "params": params,
            "message": msg,
            "result": res,
        }

    if intent == "caffeine":
        caff = managers.get("caffeine")
        if caff is None:
            return {
                "ok": False,
                "intent": intent,
                "transcript": parsed["transcript"],
                "params": params,
                "message": "Caffeine manager is unavailable.",
                "result": None,
            }
        if not params.get("enabled", True):
            res = caff.disable()
        else:
            res = caff.enable(duration_minutes=int(params.get("duration_minutes", 0)))
        return {
            "ok": bool(res.get("ok")),
            "intent": intent,
            "transcript": parsed["transcript"],
            "params": params,
            "message": res.get("message") or "Updated Caffeine state.",
            "result": res,
        }

    if intent == "pomodoro":
        plugins = managers.get("plugins")
        if plugins is None:
            return {
                "ok": False,
                "intent": intent,
                "transcript": parsed["transcript"],
                "params": params,
                "message": "Plugin manager is unavailable.",
                "result": None,
            }
        action = params.get("action", "start")
        payload = {"phase": params["phase"]} if "phase" in params else {}
        res = plugins.dispatch_action("pomodoro", action, payload)
        return {
            "ok": bool(res.get("ok")),
            "intent": intent,
            "transcript": parsed["transcript"],
            "params": params,
            "message": res.get("message") or f"Pomodoro action '{action}' executed.",
            "result": res,
        }

    if intent == "ocr":
        clip = managers.get("clipboard")
        res = capture_and_ocr(mode=params.get("mode", "full"), clipboard_manager=clip)
        return {
            "ok": bool(res.get("ok")),
            "intent": intent,
            "transcript": parsed["transcript"],
            "params": params,
            "message": res.get("message") or "OCR completed.",
            "result": res,
        }

    if intent == "status":
        monitor = managers.get("monitor")
        if monitor is None:
            return {
                "ok": False,
                "intent": intent,
                "transcript": parsed["transcript"],
                "params": params,
                "message": "System monitor is unavailable.",
                "result": None,
            }
        snap = monitor.snapshot()
        cpu = snap["cpu"]
        mem = snap["memory"]
        batt = snap["battery"]
        batt_str = f"{batt['percent']}% ({batt['status']})" if batt["present"] else batt["status"]
        msg = (
            f"CPU {cpu['percent']:.1f}% · RAM {mem['percent']:.1f}% "
            f"({mem['used_display']}/{mem['total_display']}) · Battery {batt_str}"
        )
        return {
            "ok": True,
            "intent": intent,
            "transcript": parsed["transcript"],
            "params": params,
            "message": msg,
            "result": snap,
        }

    return {
        "ok": False,
        "intent": "unknown",
        "transcript": parsed["transcript"],
        "params": {},
        "message": (
            f"Unrecognized command: '{parsed['transcript']}'. "
            "Try: 'kill port 3000', 'focus mode on', 'reclaim ram', 'caffeine 30 minutes', 'start pomodoro', or 'status'."
        ),
        "result": {"examples": SUPPORTED_EXAMPLES},
    }
