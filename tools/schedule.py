"""
schedule.py — Calendar and event management for Migi with conflict detection.
Provides:
- add_event (checks overlaps and warns of conflicts)
- list_events (today, tomorrow, this_week, date_range, all)
- update_event (reschedule / move events)
- delete_event (requires confirmation)
- check_conflicts
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List

from core.database import get_connection, init_database
from tools.registry import registry

logger = logging.getLogger("migi.schedule")


def _resolve_event(conn, event_id_or_title: str):
    """Find an event by numeric ID or case-insensitive title search."""
    clean = event_id_or_title.strip()
    cursor = conn.cursor()
    if clean.isdigit():
        cursor.execute("SELECT * FROM events WHERE id = ?", (int(clean),))
        row = cursor.fetchone()
        if row:
            return row

    q = f"%{clean.lower()}%"
    cursor.execute("SELECT * FROM events WHERE LOWER(title) LIKE ? ORDER BY start_at DESC, id DESC LIMIT 1", (q,))
    return cursor.fetchone()


def _find_conflicts(conn, start_iso: str, end_iso: str, exclude_id: Optional[int] = None) -> List[dict]:
    """Find events that overlap with [start_iso, end_iso]."""
    cursor = conn.cursor()
    query = """
        SELECT id, title, start_at, end_at FROM events
        WHERE (end_at IS NULL OR end_at > ?)
          AND start_at < ?
    """
    params = [start_iso, end_iso]
    if exclude_id:
        query += " AND id != ?"
        params.append(exclude_id)

    cursor.execute(query, tuple(params))
    rows = cursor.fetchall()
    return [dict(r) for r in rows]


def add_event(
    title: str,
    start_at: str,
    end_at: Optional[str] = None,
    location: Optional[str] = None,
    notes: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Add a calendar event and check for time conflicts."""
    try:
        init_database()
        clean_title = title.strip()
        start_clean = start_at.strip()

        # If end_at is not provided, default to 1 hour after start
        if not end_at:
            try:
                st_dt = datetime.fromisoformat(start_clean)
                end_clean = (st_dt + timedelta(hours=1)).isoformat()
            except Exception:
                end_clean = None
        else:
            end_clean = end_at.strip()

        now_iso = datetime.now().astimezone().isoformat()
        with get_connection() as conn:
            # Check conflicts
            conflicts = _find_conflicts(conn, start_clean, end_clean or start_clean)

            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO events (title, start_at, end_at, location, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clean_title, start_clean, end_clean, location.strip() if location else None, notes.strip() if notes else "", now_iso),
            )
            event_id = cursor.lastrowid
            conn.commit()

        conflict_msg = ""
        if conflicts:
            conflict_names = [f"'{c['title']}' ({c['start_at'][:16]} to {c['end_at'][:16] if c['end_at'] else '?'})" for c in conflicts]
            conflict_msg = f" Note: this conflicts with {', '.join(conflict_names)}."

        return f"[Event #{event_id}: '{clean_title}'] Done, scheduled '{clean_title}' starting {start_clean}.{conflict_msg}"
    except Exception as exc:
        logger.error("Failed to add event: %s", exc)
        return f"Failed to add event: {str(exc)}"


def list_events(
    filter: str = "today",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """List calendar events by filter ('today', 'tomorrow', 'this_week', 'date_range', 'all')."""
    try:
        init_database()
        now = datetime.now().astimezone()
        clean_filter = filter.lower().strip()

        with get_connection() as conn:
            cursor = conn.cursor()
            if clean_filter == "tomorrow":
                tomorrow = now + timedelta(days=1)
                t_str = tomorrow.strftime("%Y-%m-%d")
                cursor.execute("SELECT * FROM events WHERE start_at LIKE ? ORDER BY start_at ASC", (f"{t_str}%",))
            elif clean_filter == "this_week":
                next_week = (now + timedelta(days=7)).isoformat()
                now_iso = now.isoformat()
                cursor.execute(
                    "SELECT * FROM events WHERE start_at >= ? AND start_at <= ? ORDER BY start_at ASC",
                    (now_iso, next_week),
                )
            elif clean_filter == "date_range" and start_date and end_date:
                cursor.execute(
                    "SELECT * FROM events WHERE start_at >= ? AND start_at <= ? ORDER BY start_at ASC",
                    (start_date.strip(), end_date.strip()),
                )
            elif clean_filter == "all":
                cursor.execute("SELECT * FROM events ORDER BY start_at ASC LIMIT 30")
            else:  # default "today"
                today_str = now.strftime("%Y-%m-%d")
                cursor.execute("SELECT * FROM events WHERE start_at LIKE ? ORDER BY start_at ASC", (f"{today_str}%",))

            rows = cursor.fetchall()

        if not rows:
            return f"You have no scheduled events for {clean_filter}."

        items = []
        for r in rows:
            st = r["start_at"][11:16] if len(r["start_at"]) >= 16 else r["start_at"]
            et = f" - {r['end_at'][11:16]}" if r["end_at"] and len(r["end_at"]) >= 16 else ""
            loc = f" at {r['location']}" if r["location"] else ""
            items.append(f"#{r['id']} '{r['title']}' ({st}{et}{loc})")

        return f"Found {len(rows)} event(s) for {clean_filter}: " + "; ".join(items)
    except Exception as exc:
        logger.error("Failed to list events: %s", exc)
        return f"Failed to list events: {str(exc)}"


def update_event(
    event_id_or_title: str,
    start_at: Optional[str] = None,
    end_at: Optional[str] = None,
    title: Optional[str] = None,
    location: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Move or reschedule an existing event."""
    try:
        init_database()
        with get_connection() as conn:
            row = _resolve_event(conn, event_id_or_title)
            if not row:
                return f"Event '{event_id_or_title}' was not found."

            event_id = row["id"]
            old_title = row["title"]
            new_start = start_at.strip() if start_at else row["start_at"]
            new_end = end_at.strip() if end_at else row["end_at"]

            # Check conflicts if time is changing
            conflict_msg = ""
            if start_at or end_at:
                conflicts = _find_conflicts(conn, new_start, new_end or new_start, exclude_id=event_id)
                if conflicts:
                    c_names = [f"'{c['title']}' ({c['start_at'][:16]})" for c in conflicts]
                    conflict_msg = f" Note: this overlaps with {', '.join(c_names)}."

            updates = []
            params = []
            if title is not None:
                updates.append("title = ?")
                params.append(title.strip())
            if start_at is not None:
                updates.append("start_at = ?")
                params.append(new_start)
            if end_at is not None:
                updates.append("end_at = ?")
                params.append(new_end)
            if location is not None:
                updates.append("location = ?")
                params.append(location.strip())

            if not updates:
                return f"[Event #{event_id}: '{old_title}'] No updates were specified."

            params.append(event_id)
            query = f"UPDATE events SET {', '.join(updates)} WHERE id = ?"
            conn.execute(query, tuple(params))
            conn.commit()

        name = title.strip() if title else old_title
        return f"[Event #{event_id}: '{name}'] Done, updated event #{event_id} '{name}' (starts at {new_start}).{conflict_msg}"
    except Exception as exc:
        logger.error("Failed to update event: %s", exc)
        return f"Failed to update event: {str(exc)}"


def delete_event(event_id_or_title: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Delete a calendar event. Requires confirmation."""
    try:
        init_database()
        with get_connection() as conn:
            row = _resolve_event(conn, event_id_or_title)
            if not row:
                return f"Event '{event_id_or_title}' was not found."

            event_id = row["id"]
            title = row["title"]

        confirm = context.get("confirm_callback") if context else None
        if confirm:
            confirmed = confirm(f"delete event '{title}'")
            if not confirmed:
                return f"[Event #{event_id}: '{title}'] Cancelled: User declined to delete event '{title}'."
        else:
            return f"Deleting event '{title}' requires confirmation."

        with get_connection() as conn:
            conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            conn.commit()

        return f"[Event #{event_id}: '{title}'] Done, deleted event #{event_id} '{title}'."
    except Exception as exc:
        logger.error("Failed to delete event: %s", exc)
        return f"Failed to delete event: {str(exc)}"


def check_conflicts(start_at: str, end_at: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> str:
    """Check if a time slot has conflicting events."""
    try:
        init_database()
        st = start_at.strip()
        et = end_at.strip() if end_at else st
        with get_connection() as conn:
            conflicts = _find_conflicts(conn, st, et)

        if not conflicts:
            return f"No conflicts found for {st}."

        c_names = [f"#{c['id']} '{c['title']}' ({c['start_at'][:16]} to {c['end_at'][:16] if c['end_at'] else '?'})" for c in conflicts]
        return f"Found {len(conflicts)} conflict(s): " + "; ".join(c_names)
    except Exception as exc:
        return f"Failed to check conflicts: {str(exc)}"


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="add_event",
    description="Schedule a new calendar event. Specify title, start_at in ISO format (e.g. '2026-11-27T15:00:00'), optional end_at, location, and notes. Checks for schedule conflicts.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "The title of the event (e.g. 'Team Standup', 'Doctor Appointment')."},
            "start_at": {"type": "string", "description": "Start time in ISO 8601 format (e.g. '2026-11-27T15:00:00')."},
            "end_at": {"type": "string", "description": "End time in ISO 8601 format. If omitted, defaults to 1 hour after start.", "default": None},
            "location": {"type": "string", "description": "Location or meeting link.", "default": None},
            "notes": {"type": "string", "description": "Notes or agenda.", "default": None},
        },
        "required": ["title", "start_at"],
    },
    func=add_event,
)

registry.register(
    name="list_events",
    description="List scheduled calendar events. Filter can be 'today' (default), 'tomorrow', 'this_week', 'date_range', or 'all'.",
    parameters={
        "type": "object",
        "properties": {
            "filter": {
                "type": "string",
                "enum": ["today", "tomorrow", "this_week", "date_range", "all"],
                "description": "Filter timeframe for events.",
                "default": "today",
            },
            "start_date": {"type": "string", "description": "Required if filter is 'date_range' (ISO date).", "default": None},
            "end_date": {"type": "string", "description": "Required if filter is 'date_range' (ISO date).", "default": None},
        },
        "required": [],
    },
    func=list_events,
)

registry.register(
    name="update_event",
    description="Move, reschedule, or update an existing calendar event by ID or title (e.g. 'move dentist to 5pm').",
    parameters={
        "type": "object",
        "properties": {
            "event_id_or_title": {"type": "string", "description": "The ID or title of the event to move/update."},
            "start_at": {"type": "string", "description": "New start time in ISO 8601 format.", "default": None},
            "end_at": {"type": "string", "description": "New end time in ISO 8601 format.", "default": None},
            "title": {"type": "string", "description": "New title for the event.", "default": None},
            "location": {"type": "string", "description": "New location.", "default": None},
        },
        "required": ["event_id_or_title"],
    },
    func=update_event,
)

registry.register(
    name="delete_event",
    description="Delete a calendar event by its ID or title. Always requires user confirmation.",
    parameters={
        "type": "object",
        "properties": {
            "event_id_or_title": {"type": "string", "description": "The ID or title of the event to delete."}
        },
        "required": ["event_id_or_title"],
    },
    func=delete_event,
)

registry.register(
    name="check_conflicts",
    description="Check if a specific time slot overlaps with any scheduled calendar events.",
    parameters={
        "type": "object",
        "properties": {
            "start_at": {"type": "string", "description": "Start time in ISO format."},
            "end_at": {"type": "string", "description": "End time in ISO format.", "default": None},
        },
        "required": ["start_at"],
    },
    func=check_conflicts,
)
