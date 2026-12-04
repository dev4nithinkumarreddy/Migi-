"""
proactive_engine.py — Proactive Morning Briefing & Ambient Awareness for MIGI.

Provides:
- Proactive Morning Briefing: Scheduled at 09:00 AM (configurable) to prepare the user's day.
- Ambient Battery Warnings: Alerts when battery drops below 15% and is not charging.
- Integrates seamlessly with MigiDispatcher via Qt signals.
"""

import logging
from datetime import datetime
from typing import Optional, Callable, Dict, Any
from PySide6.QtCore import QObject, Signal, QTimer

from tools.summary import get_today_summary
from tools.system_control import get_system_health, SYSTEM_POWER_STATUS
import ctypes

logger = logging.getLogger("migi.proactive")


class ProactiveEngine(QObject):
    """Monitors scheduled briefing times and ambient system state."""

    briefing_triggered = Signal(str, dict)  # summary_text, details_dict
    battery_low_warning = Signal(int)       # battery percentage

    def __init__(self, config: Optional[dict] = None, parent=None):
        super().__init__(parent)
        self.config = config or {}
        self._briefing_time = self.config.get("proactive", {}).get("briefing_time", "09:00")
        self._briefing_enabled = self.config.get("proactive", {}).get("enabled", True)

        self._last_briefing_date: Optional[str] = None
        self._last_battery_alert_time: float = 0.0

        # Check every 60 seconds
        self._timer = QTimer(self)
        self._timer.setInterval(60_000)
        self._timer.timeout.connect(self._check_triggers)

    def start(self) -> None:
        """Start the background proactive monitoring loop."""
        if self._briefing_enabled:
            logger.info("ProactiveEngine started (Morning briefing scheduled for %s).", self._briefing_time)
            self._timer.start()

    def stop(self) -> None:
        """Stop proactive monitoring."""
        self._timer.stop()

    def trigger_briefing_now(self) -> str:
        """Manually trigger today's briefing."""
        logger.info("Generating morning briefing...")
        now = datetime.now()
        date_str = now.strftime("%A, %B %d")

        # 1. Gather summary from tools
        summary = get_today_summary()

        # 2. Add battery status if on laptop
        health = get_system_health()
        batt_clause = ""
        if "Battery is at" in health:
            batt_clause = f" Your {health.split('.')[0].lower()}."

        full_briefing = f"Good morning! Today is {date_str}. {summary}{batt_clause}"
        self.briefing_triggered.emit(full_briefing, {"date": date_str, "summary": summary})
        return full_briefing

    def _check_triggers(self) -> None:
        """Periodic check for morning briefing and low battery warnings."""
        now = datetime.now()
        current_hm = now.strftime("%H:%M")
        today_date = now.strftime("%Y-%m-%d")

        # 1. Morning briefing trigger
        if current_hm == self._briefing_time and self._last_briefing_date != today_date:
            self._last_briefing_date = today_date
            logger.info("Morning briefing time reached (%s). Firing proactive alert.", current_hm)
            self.trigger_briefing_now()

        # 2. Low battery ambient warning (< 15% and discharging)
        try:
            sps = SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
                pct = sps.BatteryLifePercent
                charging = sps.ACLineStatus == 1
                if pct <= 15 and not charging and pct != 255:
                    import time
                    if time.time() - self._last_battery_alert_time > 1800:  # once per 30 mins
                        self._last_battery_alert_time = time.time()
                        logger.warning("Low battery detected (%d%%, discharging).", pct)
                        self.battery_low_warning.emit(pct)
        except Exception:
            pass


# Global singleton
proactive_engine = ProactiveEngine()
