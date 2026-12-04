"""
reminders_engine.py — APScheduler-backed reminder engine with SQLite persistence.
Handles:
- Scheduling exact date reminders with repeat options (none, daily, weekly)
- Missed reminders detection on startup ("You missed this one: ...")
- Queueing reminders if Migi is busy in an active voice turn
- Chime + voice announcement + interactive popup dispatch
- Snooze and repeating reschedule logic
"""

import logging
import threading
from datetime import datetime, timedelta
from typing import Optional, Callable, Dict, Any, List

from apscheduler.schedulers.background import BackgroundScheduler
from core.database import get_connection, init_database
from core.tts import play_audio

logger = logging.getLogger("migi.reminders")


class RemindersEngine:
    """Manages scheduling and firing of personal reminders."""

    def __init__(self, chime_path: Optional[str] = None):
        self.chime_path = chime_path or "data/chime.wav"
        self.scheduler = BackgroundScheduler()
        self._is_running = False
        self._lock = threading.Lock()

        # Callbacks hooked by dispatcher & UI
        self.on_reminder_alert: Optional[Callable[[Dict[str, Any], bool], None]] = None
        # on_reminder_alert(reminder_dict, is_missed: bool)

        # Queue for reminders that fire while Migi is busy (speaking, listening, thinking)
        self._pending_queue: List[Dict[str, Any]] = []
        self._is_migi_busy_func: Optional[Callable[[], bool]] = None

    def set_busy_check(self, busy_func: Callable[[], bool]) -> None:
        self._is_migi_busy_func = busy_func

    def start(self) -> None:
        """Start scheduler and load existing reminders."""
        init_database()
        if not self._is_running:
            self.scheduler.start()
            self._is_running = True
            logger.info("RemindersEngine APScheduler started.")

        self._load_and_reschedule()

    def shutdown(self) -> None:
        """Gracefully shutdown scheduler."""
        if self._is_running:
            self.scheduler.shutdown(wait=False)
            self._is_running = False
            logger.info("RemindersEngine shut down.")

    def _load_and_reschedule(self) -> None:
        """Load pending reminders from SQLite. Detect missed vs future reminders."""
        now = datetime.now().astimezone()
        now_iso = now.isoformat()

        missed_reminders = []
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM reminders WHERE status = 'pending' ORDER BY remind_at ASC"
            )
            rows = cursor.fetchall()

        for r in rows:
            rem = dict(r)
            rem_id = rem["id"]
            rem_time_str = rem["remind_at"]

            try:
                rem_dt = datetime.fromisoformat(rem_time_str)
                # Ensure timezone aware
                if rem_dt.tzinfo is None:
                    rem_dt = rem_dt.replace(tzinfo=now.tzinfo)
            except Exception as e:
                logger.error("Invalid remind_at datetime '%s' for reminder #%d: %s", rem_time_str, rem_id, e)
                continue

            if rem_dt <= now:
                # Missed reminder while app was offline
                logger.warning("Detected missed reminder #%d ('%s', was due %s)", rem_id, rem["text"], rem_time_str)
                missed_reminders.append(rem)
            else:
                # Future reminder: schedule APScheduler date job
                job_id = f"reminder_{rem_id}"
                self._schedule_job(rem_id, rem_dt)

        # Trigger missed reminders in background after a brief startup delay
        if missed_reminders:
            threading.Timer(2.0, self._process_missed_reminders, args=(missed_reminders,)).start()

    def _schedule_job(self, reminder_id: int, run_dt: datetime) -> None:
        """Schedule an individual date job in APScheduler."""
        job_id = f"reminder_{reminder_id}"
        try:
            # Remove any existing job with the same ID
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)

            self.scheduler.add_job(
                func=self._on_job_fired,
                trigger="date",
                run_date=run_dt,
                id=job_id,
                args=[reminder_id],
                replace_existing=True,
                misfire_grace_time=300,
            )
            logger.info("Scheduled reminder #%d for %s", reminder_id, run_dt.isoformat())
        except Exception as exc:
            logger.error("Failed to schedule reminder #%d: %s", reminder_id, exc)

    def _process_missed_reminders(self, missed_list: List[Dict[str, Any]]) -> None:
        """Fire alerts for reminders that were due while the app was closed."""
        for rem in missed_list:
            rem_id = rem["id"]
            logger.info("Firing missed reminder alert for #%d: '%s'", rem_id, rem["text"])
            self._handle_alert(rem, is_missed=True)

            # Handle repeat or mark fired
            self._handle_recurrence_or_complete(rem)

    def _on_job_fired(self, reminder_id: int) -> None:
        """Called by APScheduler when a reminder's time arrives."""
        logger.info("APScheduler triggered reminder #%d", reminder_id)
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,))
            row = cursor.fetchone()

        if not row:
            logger.warning("Reminder #%d not found in DB on trigger.", reminder_id)
            return

        rem = dict(row)
        if rem["status"] != "pending":
            logger.info("Reminder #%d status is '%s', skipping alert.", reminder_id, rem["status"])
            return

        self._handle_alert(rem, is_missed=False)
        self._handle_recurrence_or_complete(rem)

    def _handle_alert(self, rem: dict, is_missed: bool = False) -> None:
        """Deliver alert to user or queue it if Migi is currently busy."""
        is_busy = False
        if self._is_migi_busy_func:
            is_busy = self._is_migi_busy_func()

        if is_busy:
            logger.info("Migi is busy speaking/recording. Queuing reminder #%d.", rem["id"])
            with self._lock:
                self._pending_queue.append((rem, is_missed))
        else:
            self._dispatch_alert(rem, is_missed)

    def on_interaction_completed(self) -> None:
        """Called when Migi finishes a conversational turn; drains queued reminders."""
        with self._lock:
            if not self._pending_queue:
                return
            rem, is_missed = self._pending_queue.pop(0)

        logger.info("Draining queued reminder #%d now that Migi is idle.", rem["id"])
        threading.Timer(0.5, self._dispatch_alert, args=(rem, is_missed)).start()

    def _dispatch_alert(self, rem: dict, is_missed: bool) -> None:
        """Play chime and trigger on_reminder_alert callback."""
        try:
            play_audio(self.chime_path)
        except Exception:
            pass

        if self.on_reminder_alert:
            self.on_reminder_alert(rem, is_missed)

    def _handle_recurrence_or_complete(self, rem: dict) -> None:
        """If repeating, advance to next cycle; otherwise mark as fired."""
        rem_id = rem["id"]
        repeat = rem.get("repeat", "none").lower()
        now = datetime.now().astimezone()

        if repeat in ("daily", "weekly"):
            try:
                curr_dt = datetime.fromisoformat(rem["remind_at"])
                if curr_dt.tzinfo is None:
                    curr_dt = curr_dt.replace(tzinfo=now.tzinfo)

                delta = timedelta(days=1) if repeat == "daily" else timedelta(weeks=1)
                next_dt = curr_dt + delta
                # If next_dt is still in past, advance until future
                while next_dt <= now:
                    next_dt += delta

                next_iso = next_dt.isoformat()
                now_iso = now.isoformat()
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE reminders SET remind_at = ?, updated_at = ? WHERE id = ?",
                        (next_iso, now_iso, rem_id),
                    )
                    conn.commit()

                self._schedule_job(rem_id, next_dt)
                logger.info("Rescheduled repeating (%s) reminder #%d for %s", repeat, rem_id, next_iso)
                return
            except Exception as exc:
                logger.error("Error calculating next recurrence for reminder #%d: %s", rem_id, exc)

        # Mark as fired
        now_iso = now.isoformat()
        with get_connection() as conn:
            conn.execute(
                "UPDATE reminders SET status = 'fired', updated_at = ? WHERE id = ?",
                (now_iso, rem_id),
            )
            conn.commit()

    # ── Public API for Tools & UI ────────────────────────────────────────────

    def add_reminder(
        self,
        text: str,
        remind_at_iso: str,
        repeat: str = "none",
        linked_task_id: Optional[int] = None,
        linked_event_id: Optional[int] = None,
    ) -> int:
        """Add and schedule a new reminder."""
        init_database()
        clean_text = text.strip()
        clean_repeat = repeat.lower().strip() if repeat else "none"
        if clean_repeat not in ("none", "daily", "weekly"):
            clean_repeat = "none"

        now = datetime.now().astimezone()
        now_iso = now.isoformat()

        # Parse target datetime
        rem_dt = datetime.fromisoformat(remind_at_iso.strip())
        if rem_dt.tzinfo is None:
            rem_dt = rem_dt.replace(tzinfo=now.tzinfo)

        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO reminders (text, remind_at, repeat, status, linked_task_id, linked_event_id, created_at, updated_at)
                VALUES (?, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (clean_text, rem_dt.isoformat(), clean_repeat, linked_task_id, linked_event_id, now_iso, now_iso),
            )
            rem_id = cursor.lastrowid
            conn.commit()

        self._schedule_job(rem_id, rem_dt)
        return rem_id

    def cancel_reminder(self, reminder_id: int) -> bool:
        """Cancel a reminder."""
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE reminders SET status = 'dismissed' WHERE id = ?", (reminder_id,))
            conn.commit()
            rows_affected = cursor.rowcount

        job_id = f"reminder_{reminder_id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)

        return rows_affected > 0

    def snooze_reminder(self, reminder_id: int, minutes: int = 10) -> Optional[datetime]:
        """Snooze a reminder for X minutes (default: 10m)."""
        now = datetime.now().astimezone()
        new_dt = now + timedelta(minutes=minutes)
        new_iso = new_dt.isoformat()
        now_iso = now.isoformat()

        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE reminders SET remind_at = ?, status = 'pending', updated_at = ? WHERE id = ?",
                (new_iso, now_iso, reminder_id),
            )
            conn.commit()

        self._schedule_job(reminder_id, new_dt)
        logger.info("Snoozed reminder #%d for %d minutes (new time: %s)", reminder_id, minutes, new_iso)
        return new_dt

    def dismiss_reminder(self, reminder_id: int) -> None:
        """Dismiss a reminder (marked dismissed)."""
        now_iso = datetime.now().astimezone().isoformat()
        with get_connection() as conn:
            conn.execute(
                "UPDATE reminders SET status = 'dismissed', updated_at = ? WHERE id = ?",
                (now_iso, reminder_id),
            )
            conn.commit()

        job_id = f"reminder_{reminder_id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)


# Global singleton instance
reminders_engine = RemindersEngine()
