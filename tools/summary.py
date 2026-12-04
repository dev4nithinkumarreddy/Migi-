"""
summary.py — Daily summary tool for Migi.
Provides:
- get_today_summary: returns today's events, due/overdue tasks, and pending reminders in 2-3 short spoken sentences.
"""

import logging
from datetime import datetime
from typing import Optional, Dict, Any

from core.database import get_connection, init_database
from tools.registry import registry

logger = logging.getLogger("migi.summary")


def get_today_summary(context: Optional[Dict[str, Any]] = None) -> str:
    """Return a concise summary of today's events, due/overdue tasks, and pending reminders."""
    try:
        init_database()
        now = datetime.now().astimezone()
        today_prefix = now.strftime("%Y-%m-%d")
        now_iso = now.isoformat()

        with get_connection() as conn:
            cursor = conn.cursor()

            # 1. Today's events
            cursor.execute(
                "SELECT title, start_at FROM events WHERE start_at LIKE ? ORDER BY start_at ASC",
                (f"{today_prefix}%",),
            )
            events = cursor.fetchall()

            # 2. Due and overdue tasks
            cursor.execute(
                """
                SELECT title, due_at FROM tasks
                WHERE status = 'open' AND (due_at LIKE ? OR (due_at IS NOT NULL AND due_at < ?))
                ORDER BY due_at ASC
                """,
                (f"{today_prefix}%", now_iso),
            )
            tasks = cursor.fetchall()

            # 3. Pending reminders for today
            cursor.execute(
                "SELECT text, remind_at FROM reminders WHERE status = 'pending' AND remind_at LIKE ? ORDER BY remind_at ASC",
                (f"{today_prefix}%",),
            )
            reminders = cursor.fetchall()

        parts = []

        # Events
        if events:
            event_strs = [f"'{e['title']}' at {e['start_at'][11:16]}" for e in events[:3]]
            parts.append(f"You have {len(events)} event(s) scheduled today: {', '.join(event_strs)}.")
        else:
            parts.append("You have no events scheduled for today.")

        # Tasks
        if tasks:
            task_strs = [f"'{t['title']}'" for t in tasks[:3]]
            parts.append(f"You have {len(tasks)} open task(s) due: {', '.join(task_strs)}.")
        else:
            parts.append("No open tasks are due today.")

        # Reminders
        if reminders:
            rem_strs = [f"'{r['text']}' at {r['remind_at'][11:16]}" for r in reminders[:3]]
            parts.append(f"You have {len(reminders)} reminder(s) pending: {', '.join(rem_strs)}.")

        return " ".join(parts)
    except Exception as exc:
        logger.error("Failed to get today summary: %s", exc)
        return f"Failed to get today's summary: {str(exc)}"


registry.register(
    name="get_today_summary",
    description="Get a spoken overview of today's schedule, including today's calendar events, due and overdue tasks, and pending reminders.",
    parameters={
        "type": "object",
        "properties": {},
        "required": [],
    },
    func=get_today_summary,
)
