"""
reminders.py — Personal reminder tools for Migi.
Provides:
- set_reminder (absolute/relative time, repeating none/daily/weekly)
- list_reminders (pending, all, fired)
- cancel_reminder
- snooze_reminder
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List

from core.database import get_connection, init_database
from core.reminders_engine import reminders_engine
from tools.registry import registry

logger = logging.getLogger("migi.reminders_tools")


def _resolve_reminder(conn, reminder_id_or_text: str):
    """Find a reminder by numeric ID or case-insensitive text search."""
    clean = reminder_id_or_text.strip()
    cursor = conn.cursor()
    if clean.isdigit():
        cursor.execute("SELECT * FROM reminders WHERE id = ?", (int(clean),))
        row = cursor.fetchone()
        if row:
            return row

    q = f"%{clean.lower()}%"
    cursor.execute("SELECT * FROM reminders WHERE LOWER(text) LIKE ? ORDER BY remind_at ASC, id DESC LIMIT 1", (q,))
    return cursor.fetchone()


def set_reminder(
    text: str,
    remind_at: str,
    repeat: str = "none",
    linked_task_id: Optional[int] = None,
    linked_event_id: Optional[int] = None,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Set a reminder for a specific date and time."""
    try:
        init_database()
        clean_text = text.strip()
        clean_repeat = repeat.lower().strip() if repeat else "none"
        if clean_repeat not in ("none", "daily", "weekly"):
            clean_repeat = "none"

        # Validate datetime ISO string
        now = datetime.now().astimezone()
        try:
            target_dt = datetime.fromisoformat(remind_at.strip())
            if target_dt.tzinfo is None:
                target_dt = target_dt.replace(tzinfo=now.tzinfo)
        except Exception:
            return f"Invalid date format '{remind_at}'. Please specify an ISO 8601 datetime (e.g. '2026-11-27T17:00:00')."

        rem_id = reminders_engine.add_reminder(
            text=clean_text,
            remind_at_iso=target_dt.isoformat(),
            repeat=clean_repeat,
            linked_task_id=linked_task_id,
            linked_event_id=linked_event_id,
        )

        rep_str = f" (repeats {clean_repeat})" if clean_repeat != "none" else ""
        time_display = target_dt.strftime("%I:%M %p on %A, %b %d")
        return f"[Reminder #{rem_id}: '{clean_text}'] Done, reminder set for {time_display}{rep_str}."
    except Exception as exc:
        logger.error("Failed to set reminder: %s", exc)
        return f"Failed to set reminder: {str(exc)}"


def list_reminders(status: str = "pending", context: Optional[Dict[str, Any]] = None) -> str:
    """List reminders by status ('pending', 'fired', 'dismissed', 'all')."""
    try:
        init_database()
        clean_status = status.lower().strip()
        with get_connection() as conn:
            cursor = conn.cursor()
            if clean_status == "all":
                cursor.execute("SELECT * FROM reminders ORDER BY remind_at ASC LIMIT 30")
            elif clean_status in ("fired", "dismissed"):
                cursor.execute("SELECT * FROM reminders WHERE status = ? ORDER BY remind_at DESC LIMIT 20", (clean_status,))
            else:  # default 'pending'
                cursor.execute("SELECT * FROM reminders WHERE status = 'pending' ORDER BY remind_at ASC LIMIT 25")

            rows = cursor.fetchall()

        if not rows:
            return f"You don't have any {clean_status} reminders."

        items = []
        for r in rows:
            rep = f" ({r['repeat']})" if r["repeat"] != "none" else ""
            t_str = r["remind_at"][:16].replace("T", " ")
            items.append(f"#{r['id']} '{r['text']}' at {t_str}{rep}")

        return f"You have {len(rows)} {clean_status} reminder(s): " + "; ".join(items)
    except Exception as exc:
        logger.error("Failed to list reminders: %s", exc)
        return f"Failed to list reminders: {str(exc)}"


def cancel_reminder(reminder_id_or_text: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Cancel / dismiss an existing reminder."""
    try:
        init_database()
        with get_connection() as conn:
            row = _resolve_reminder(conn, reminder_id_or_text)
            if not row:
                return f"Reminder '{reminder_id_or_text}' was not found."

            rem_id = row["id"]
            text = row["text"]

        reminders_engine.cancel_reminder(rem_id)
        return f"[Reminder #{rem_id}: '{text}'] Done, cancelled reminder #{rem_id} '{text}'."
    except Exception as exc:
        logger.error("Failed to cancel reminder: %s", exc)
        return f"Failed to cancel reminder: {str(exc)}"


def snooze_reminder(reminder_id: int, minutes: int = 10, context: Optional[Dict[str, Any]] = None) -> str:
    """Snooze a reminder for X minutes (default: 10 minutes)."""
    try:
        init_database()
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),))
            row = cursor.fetchone()

        if not row:
            return f"Reminder #{reminder_id} was not found."

        text = row["text"]
        new_dt = reminders_engine.snooze_reminder(int(reminder_id), minutes=minutes)
        if not new_dt:
            return f"Failed to snooze reminder #{reminder_id}."

        time_str = new_dt.strftime("%I:%M %p")
        return f"[Reminder #{reminder_id}: '{text}'] Done, snoozed reminder #{reminder_id} for {minutes} minutes until {time_str}."
    except Exception as exc:
        logger.error("Failed to snooze reminder: %s", exc)
        return f"Failed to snooze reminder: {str(exc)}"


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="set_reminder",
    description="Set a personal reminder. Specify text, remind_at in ISO 8601 format (e.g. '2026-11-27T18:00:00'), and optional repeat ('none', 'daily', 'weekly').",
    parameters={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "What to remind the user about (e.g. 'Take medication', 'Call accountant')."},
            "remind_at": {"type": "string", "description": "Target reminder time in ISO 8601 format (e.g. '2026-11-27T17:30:00')."},
            "repeat": {"type": "string", "enum": ["none", "daily", "weekly"], "description": "Repeat frequency.", "default": "none"},
            "linked_task_id": {"type": "integer", "description": "Optional linked task ID.", "default": None},
            "linked_event_id": {"type": "integer", "description": "Optional linked event ID.", "default": None},
        },
        "required": ["text", "remind_at"],
    },
    func=set_reminder,
)

registry.register(
    name="list_reminders",
    description="List the user's reminders. Status filter can be 'pending' (default), 'all', 'fired', or 'dismissed'.",
    parameters={
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "enum": ["pending", "all", "fired", "dismissed"],
                "description": "Status filter.",
                "default": "pending",
            }
        },
        "required": [],
    },
    func=list_reminders,
)

registry.register(
    name="cancel_reminder",
    description="Cancel or dismiss an active reminder by ID or matching text.",
    parameters={
        "type": "object",
        "properties": {
            "reminder_id_or_text": {"type": "string", "description": "The reminder ID or search text to cancel."}
        },
        "required": ["reminder_id_or_text"],
    },
    func=cancel_reminder,
)

registry.register(
    name="snooze_reminder",
    description="Snooze a reminder by ID for a specified number of minutes (default: 10 minutes).",
    parameters={
        "type": "object",
        "properties": {
            "reminder_id": {"type": "integer", "description": "The ID of the reminder to snooze."},
            "minutes": {"type": "integer", "description": "How many minutes to snooze for (default 10).", "default": 10},
        },
        "required": ["reminder_id"],
    },
    func=snooze_reminder,
)
