"""
system_control.py — Native Windows Hardware, System Health & Media Control for MIGI.

Provides:
- media_control: Play, pause, resume, next, previous (universal Windows multimedia keys).
- set_volume: Volume up, down, mute, or set step.
- get_system_health: Real-time battery %, AC power state, and memory load.
"""

import ctypes
import logging
from typing import Optional, Dict, Any
from tools.registry import registry

logger = logging.getLogger("migi.system_control")

# ── Windows Virtual Key Codes ────────────────────────────────────────────────
VK_VOLUME_MUTE = 0xAD        # 173
VK_VOLUME_DOWN = 0xAE        # 174
VK_VOLUME_UP = 0xAF          # 175
VK_MEDIA_NEXT_TRACK = 0xB0   # 176
VK_MEDIA_PREV_TRACK = 0xB1   # 177
VK_MEDIA_STOP = 0xB2         # 178
VK_MEDIA_PLAY_PAUSE = 0xB3   # 179

KEYEVENTF_KEYUP = 0x0002


def _press_key(vk_code: int) -> None:
    """Send a momentary virtual key down and key up event."""
    ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)


def media_control(action: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Control multimedia playback (play, pause, next, previous, stop)."""
    clean_action = action.lower().strip()
    if clean_action in ("play", "pause", "toggle", "resume"):
        _press_key(VK_MEDIA_PLAY_PAUSE)
        logger.info("Media control: triggered play/pause toggle.")
        return "Toggled media playback."
    elif clean_action in ("next", "skip", "forward"):
        _press_key(VK_MEDIA_NEXT_TRACK)
        logger.info("Media control: triggered next track.")
        return "Skipped to next track."
    elif clean_action in ("previous", "prev", "back"):
        _press_key(VK_MEDIA_PREV_TRACK)
        logger.info("Media control: triggered previous track.")
        return "Returned to previous track."
    elif clean_action == "stop":
        _press_key(VK_MEDIA_STOP)
        logger.info("Media control: triggered stop.")
        return "Stopped playback."
    else:
        return f"Unknown media action: '{action}'. Supported actions: play, pause, next, previous, stop."


def set_volume(
    action: Optional[str] = "toggle_mute",
    steps: Optional[int] = 2,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Adjust system volume or toggle mute."""
    act = (action or "toggle_mute").lower().strip()
    count = max(1, min(10, int(steps or 2)))

    if act in ("mute", "toggle_mute", "unmute"):
        _press_key(VK_VOLUME_MUTE)
        logger.info("Volume: toggled mute state.")
        return "Toggled system mute."
    elif act in ("up", "raise", "increase", "louder"):
        for _ in range(count):
            _press_key(VK_VOLUME_UP)
        logger.info("Volume: raised by %d steps.", count)
        return f"Turned volume up."
    elif act in ("down", "lower", "decrease", "quieter"):
        for _ in range(count):
            _press_key(VK_VOLUME_DOWN)
        logger.info("Volume: lowered by %d steps.", count)
        return f"Turned volume down."
    else:
        return f"Unknown volume action: '{action}'. Use up, down, or mute."


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("Reserved1", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_system_health(context: Optional[Dict[str, Any]] = None) -> str:
    """Query system battery, charging state, and memory utilization."""
    parts = []

    # 1. Battery status
    try:
        sps = SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
            batt_pct = sps.BatteryLifePercent
            ac_state = sps.ACLineStatus

            if batt_pct != 255:  # 255 means no battery / desktop PC
                charging_str = "plugged in and charging" if ac_state == 1 else "on battery power"
                parts.append(f"Battery is at {batt_pct}% ({charging_str})")
            else:
                parts.append("Running on AC desktop power")
    except Exception as exc:
        logger.debug("Could not query battery status: %s", exc)

    # 2. RAM utilization
    try:
        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            ram_pct = mem.dwMemoryLoad
            total_gb = round(mem.ullTotalPhys / (1024**3), 1)
            parts.append(f"memory usage is at {ram_pct}% of {total_gb} GB")
    except Exception as exc:
        logger.debug("Could not query memory status: %s", exc)

    if not parts:
        return "System telemetry is currently unavailable."

    result = ". And ".join(parts) + "."
    logger.info("System health: %s", result)
    return result


# ── Register Tools in Registry ───────────────────────────────────────────────

registry.register(
    name="media_control",
    description="Control media playback globally on Windows (play, pause, next track, previous track, stop).",
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "description": "Action to take: 'play', 'pause', 'toggle', 'next', 'previous', or 'stop'.",
            }
        },
        "required": ["action"],
    },
    func=media_control,
)

registry.register(
    name="set_volume",
    description="Adjust system audio volume or toggle mute state.",
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "description": "Action: 'up', 'down', or 'mute'.",
            },
            "steps": {
                "type": "integer",
                "description": "Number of volume steps to change (1 to 10, default 2).",
            },
        },
        "required": [],
    },
    func=set_volume,
)

registry.register(
    name="get_system_health",
    description="Check system battery level, charging status, and RAM memory load.",
    parameters={"type": "object", "properties": {}},
    func=get_system_health,
)
