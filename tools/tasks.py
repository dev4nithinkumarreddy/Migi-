"""
tasks.py — SQLite-backed task management for Migi.
Provides:
- add_task
- list_tasks (open, done, today, overdue, all)
- complete_task
- update_task
- delete_task (requires confirmation)
"""

import logging
from datetime import datetime
from typing import Optional, Dict, Any, List

from core.database import get_connection, init_database
from tools.registry import registry

logger = logging.getLogger("migi.tasks")


def _resolve_task(conn, task_id_or_title: str):
    """Find a task by numeric ID or case-insensitive title search."""
    clean = task_id_or_title.strip()
    cursor = conn.cursor()
    if clean.isdigit():
        cursor.execute("SELECT * FROM tasks WHERE id = ?", (int(clean),))
        row = cursor.fetchone()
        if row:
            return row

    q = f"%{clean.lower()}%"
    cursor.execute("SELECT * FROM tasks WHERE LOWER(title) LIKE ? ORDER BY id DESC LIMIT 1", (q,))
    return cursor.fetchone()


def add_task(
    title: str,
    notes: str = "",
    due_at: Optional[str] = None,
    priority: str = "normal",
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Add a new task."""
    try:
        init_database()
        clean_title = title.strip()
        clean_prio = priority.lower().strip() if priority else "normal"
        if clean_prio not in ("low", "normal", "high"):
            clean_prio = "normal"

        now_iso = datetime.now().astimezone().isoformat()
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO tasks (title, notes, due_at, priority, status, created_at)
                VALUES (?, ?, ?, ?, 'open', ?)
                """,
                (clean_title, notes.strip() if notes else "", due_at.strip() if due_at else None, clean_prio, now_iso),
            )
            task_id = cursor.lastrowid
            conn.commit()

        due_info = f", due at {due_at}" if due_at else ""
        return f"[Task #{task_id}: '{clean_title}'] Done, added task #{task_id} '{clean_title}' (Priority: {clean_prio}{due_info})."
    except Exception as exc:
        logger.error("Failed to add task: %s", exc)
        return f"Failed to add task: {str(exc)}"


def list_tasks(filter: str = "open", context: Optional[Dict[str, Any]] = None) -> str:
    """List tasks based on filter ('open', 'done', 'today', 'overdue', 'all')."""
    try:
        init_database()
        clean_filter = filter.lower().strip()
        now = datetime.now().astimezone()
        today_date = now.strftime("%Y-%m-%d")
        now_iso = now.isoformat()

        with get_connection() as conn:
            cursor = conn.cursor()
            if clean_filter == "done":
                cursor.execute("SELECT * FROM tasks WHERE status = 'done' ORDER BY completed_at DESC, id DESC LIMIT 25")
            elif clean_filter == "today":
                cursor.execute(
                    "SELECT * FROM tasks WHERE status = 'open' AND due_at LIKE ? ORDER BY due_at ASC, id DESC",
                    (f"{today_date}%",),
                )
            elif clean_filter == "overdue":
                cursor.execute(
                    "SELECT * FROM tasks WHERE status = 'open' AND due_at IS NOT NULL AND due_at < ? ORDER BY due_at ASC",
                    (now_iso,),
                )
            elif clean_filter == "all":
                cursor.execute("SELECT * FROM tasks ORDER BY status ASC, id DESC LIMIT 30")
            else:  # default "open"
                cursor.execute("SELECT * FROM tasks WHERE status = 'open' ORDER BY due_at IS NULL, due_at ASC, id DESC LIMIT 25")

            rows = cursor.fetchall()

        if not rows:
            return f"You don't have any {clean_filter} tasks."

        items = []
        for r in rows:
            prio_tag = f" [{r['priority'].upper()}]" if r["priority"] != "normal" else ""
            due_tag = f" (due: {r['due_at'][:16]})" if r["due_at"] else ""
            status_tag = " (Done)" if r["status"] == "done" else ""
            items.append(f"#{r['id']} '{r['title']}'{prio_tag}{due_tag}{status_tag}")

        return f"Found {len(rows)} {clean_filter} task(s): " + "; ".join(items)
    except Exception as exc:
        logger.error("Failed to list tasks: %s", exc)
        return f"Failed to list tasks: {str(exc)}"


def complete_task(task_id_or_title: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Mark a task as completed."""
    try:
        init_database()
        with get_connection() as conn:
            row = _resolve_task(conn, task_id_or_title)
            if not row:
                return f"Task '{task_id_or_title}' was not found."

            task_id = row["id"]
            title = row["title"]
            now_iso = datetime.now().astimezone().isoformat()
            conn.execute(
                "UPDATE tasks SET status = 'done', completed_at = ? WHERE id = ?",
                (now_iso, task_id),
            )
            conn.commit()

        return f"[Task #{task_id}: '{title}'] Done, marked task #{task_id} '{title}' as completed."
    except Exception as exc:
        logger.error("Failed to complete task: %s", exc)
        return f"Failed to complete task: {str(exc)}"


def update_task(
    task_id_or_title: str,
    title: Optional[str] = None,
    notes: Optional[str] = None,
    due_at: Optional[str] = None,
    priority: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Update details of an existing task (move due time, change title or priority)."""
    try:
        init_database()
        with get_connection() as conn:
            row = _resolve_task(conn, task_id_or_title)
            if not row:
                return f"Task '{task_id_or_title}' was not found."

            task_id = row["id"]
            old_title = row["title"]

            updates = []
            params = []
            if title is not None:
                updates.append("title = ?")
                params.append(title.strip())
            if notes is not None:
                updates.append("notes = ?")
                params.append(notes.strip() if notes else "")
            if due_at is not None:
                updates.append("due_at = ?")
                params.append(due_at.strip())
            if priority is not None:
                prio = priority.lower().strip()
                if prio in ("low", "normal", "high"):
                    updates.append("priority = ?")
                    params.append(prio)

            if not updates:
                return f"[Task #{task_id}: '{old_title}'] No fields were specified to update."

            params.append(task_id)
            query = f"UPDATE tasks SET {', '.join(updates)} WHERE id = ?"
            conn.execute(query, tuple(params))
            conn.commit()

        updated_name = title.strip() if title else old_title
        return f"[Task #{task_id}: '{updated_name}'] Done, updated task #{task_id} '{updated_name}'."
    except Exception as exc:
        logger.error("Failed to update task: %s", exc)
        return f"Failed to update task: {str(exc)}"


def delete_task(task_id_or_title: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Delete a task. Requires confirmation."""
    try:
        init_database()
        with get_connection() as conn:
            row = _resolve_task(conn, task_id_or_title)
            if not row:
                return f"Task '{task_id_or_title}' was not found."

            task_id = row["id"]
            title = row["title"]

        # Confirmation required
        confirm = context.get("confirm_callback") if context else None
        if confirm:
            confirmed = confirm(f"delete task '{title}'")
            if not confirmed:
                return f"[Task #{task_id}: '{title}'] Cancelled: User declined to delete task '{title}'."
        else:
            return f"Deleting task '{title}' requires confirmation."

        with get_connection() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            conn.commit()

        return f"[Task #{task_id}: '{title}'] Done, deleted task #{task_id} '{title}'."
    except Exception as exc:
        logger.error("Failed to delete task: %s", exc)
        return f"Failed to delete task: {str(exc)}"


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="add_task",
    description="Add a new task or to-do item to the user's task list. Specify title, optional due_at in ISO format (e.g. '2026-11-27T17:00:00'), priority ('low', 'normal', 'high'), and notes.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "The title or action of the task (e.g. 'Buy groceries', 'Submit report')."},
            "notes": {"type": "string", "description": "Additional notes or details.", "default": ""},
            "due_at": {"type": "string", "description": "Due date and time in ISO 8601 format (e.g. '2026-11-27T18:00:00').", "default": None},
            "priority": {"type": "string", "enum": ["low", "normal", "high"], "description": "Priority level.", "default": "normal"},
        },
        "required": ["title"],
    },
    func=add_task,
)

registry.register(
    name="list_tasks",
    description="List the user's tasks. Filter can be 'open' (default), 'done', 'today', 'overdue', or 'all'.",
    parameters={
        "type": "object",
        "properties": {
            "filter": {
                "type": "string",
                "enum": ["open", "done", "today", "overdue", "all"],
                "description": "Which tasks to view.",
                "default": "open",
            }
        },
        "required": [],
    },
    func=list_tasks,
)

registry.register(
    name="complete_task",
    description="Mark a task as finished/completed by its ID or title.",
    parameters={
        "type": "object",
        "properties": {
            "task_id_or_title": {"type": "string", "description": "The numeric ID or title of the task to mark as done."}
        },
        "required": ["task_id_or_title"],
    },
    func=complete_task,
)

registry.register(
    name="update_task",
    description="Update or reschedule an existing task by its ID or title (e.g. move due time, update priority, change title).",
    parameters={
        "type": "object",
        "properties": {
            "task_id_or_title": {"type": "string", "description": "The ID or title of the task to update."},
            "title": {"type": "string", "description": "New title for the task.", "default": None},
            "notes": {"type": "string", "description": "New notes.", "default": None},
            "due_at": {"type": "string", "description": "New due date/time in ISO 8601 format (e.g. '2026-11-27T17:00:00').", "default": None},
            "priority": {"type": "string", "enum": ["low", "normal", "high"], "description": "New priority.", "default": None},
        },
        "required": ["task_id_or_title"],
    },
    func=update_task,
)

registry.register(
    name="delete_task",
    description="Delete a task by its ID or title. Always requires user confirmation.",
    parameters={
        "type": "object",
        "properties": {
            "task_id_or_title": {"type": "string", "description": "The ID or title of the task to delete."}
        },
        "required": ["task_id_or_title"],
    },
    func=delete_task,
)
