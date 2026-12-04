"""
notes.py — SQLite-backed notes manager for Migi (stored in data/migi.db).
"""

import sqlite3
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List
from tools.registry import registry

logger = logging.getLogger("migi.notes")

DEFAULT_DB_PATH = Path("d:/Migi/data/migi.db")


def _get_db_path(context: Optional[Dict[str, Any]] = None) -> Path:
    if context and "config" in context:
        db_str = context["config"].get("paths", {}).get("database", "data/migi.db")
        root = Path("d:/Migi")
        return (root / db_str).resolve()
    return DEFAULT_DB_PATH


def _init_notes_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def add_note(title: str, content: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Save a new note."""
    try:
        db_path = _get_db_path(context)
        _init_notes_db(db_path)

        with sqlite3.connect(str(db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO notes (title, content) VALUES (?, ?)",
                (title.strip(), content.strip()),
            )
            note_id = cursor.lastrowid
            conn.commit()

        return f"Done, saved note '{title.strip()}' (ID: {note_id})."
    except Exception as exc:
        logger.error("Failed to add note: %s", exc)
        return f"Failed to add note: {str(exc)}"


def list_notes(context: Optional[Dict[str, Any]] = None) -> str:
    """List all saved notes."""
    try:
        db_path = _get_db_path(context)
        _init_notes_db(db_path)

        with sqlite3.connect(str(db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, title, created_at FROM notes ORDER BY id DESC")
            rows = cursor.fetchall()

        if not rows:
            return "You don't have any saved notes yet."

        items = [f"#{r[0]}: {r[1]}" for r in rows]
        return f"You have {len(rows)} notes: " + ", ".join(items)
    except Exception as exc:
        logger.error("Failed to list notes: %s", exc)
        return f"Failed to list notes: {str(exc)}"


def search_notes(query: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Search notes by title or content."""
    try:
        db_path = _get_db_path(context)
        _init_notes_db(db_path)

        q = f"%{query.strip().lower()}%"
        with sqlite3.connect(str(db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, title, content FROM notes
                WHERE LOWER(title) LIKE ? OR LOWER(content) LIKE ?
                ORDER BY id DESC
                """,
                (q, q),
            )
            rows = cursor.fetchall()

        if not rows:
            return f"No notes found matching '{query}'."

        summaries = [f"#{r[0]} '{r[1]}': {r[2][:60]}" for r in rows]
        return f"Found {len(rows)} matching note(s): " + " | ".join(summaries)
    except Exception as exc:
        logger.error("Failed to search notes: %s", exc)
        return f"Failed to search notes: {str(exc)}"


def read_note(title_or_id: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Read full content of a note by ID or title."""
    try:
        db_path = _get_db_path(context)
        _init_notes_db(db_path)

        with sqlite3.connect(str(db_path)) as conn:
            cursor = conn.cursor()
            # Try by numeric ID
            if title_or_id.strip().isdigit():
                cursor.execute("SELECT id, title, content FROM notes WHERE id = ?", (int(title_or_id.strip()),))
            else:
                q = f"%{title_or_id.strip().lower()}%"
                cursor.execute("SELECT id, title, content FROM notes WHERE LOWER(title) LIKE ? ORDER BY id DESC LIMIT 1", (q,))
            row = cursor.fetchone()

        if not row:
            return f"Note '{title_or_id}' was not found."

        return f"Note #{row[0]} '{row[1]}': {row[2]}"
    except Exception as exc:
        logger.error("Failed to read note: %s", exc)
        return f"Failed to read note: {str(exc)}"


def delete_note(title_or_id: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Delete a note by ID or title. Always requires user confirmation."""
    try:
        db_path = _get_db_path(context)
        _init_notes_db(db_path)

        with sqlite3.connect(str(db_path)) as conn:
            cursor = conn.cursor()
            if title_or_id.strip().isdigit():
                cursor.execute("SELECT id, title FROM notes WHERE id = ?", (int(title_or_id.strip()),))
            else:
                q = f"%{title_or_id.strip().lower()}%"
                cursor.execute("SELECT id, title FROM notes WHERE LOWER(title) LIKE ? ORDER BY id DESC LIMIT 1", (q,))
            row = cursor.fetchone()

        if not row:
            return f"Note '{title_or_id}' was not found."

        note_id, title = row[0], row[1]

        # Confirmation flow
        confirm = context.get("confirm_callback") if context else None
        if confirm:
            confirmed = confirm(f"delete the note '{title}'")
            if not confirmed:
                return f"Cancelled: User declined to delete note '{title}'."
        else:
            return f"Deleting note '{title}' requires confirmation."

        with sqlite3.connect(str(db_path)) as conn:
            conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            conn.commit()

        return f"Done, deleted note #{note_id} '{title}'."
    except Exception as exc:
        logger.error("Failed to delete note: %s", exc)
        return f"Failed to delete note: {str(exc)}"


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="add_note",
    description="Save a new note with a title and content.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short title for the note (e.g. 'Groceries', 'Book ideas')."},
            "content": {"type": "string", "description": "The detailed content of the note."},
        },
        "required": ["title", "content"],
    },
    func=add_note,
)

registry.register(
    name="list_notes",
    description="List all notes previously saved by the user.",
    parameters={
        "type": "object",
        "properties": {},
        "required": [],
    },
    func=list_notes,
)

registry.register(
    name="search_notes",
    description="Search for notes containing specific words or topics in title or content.",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Search term or keyword."}
        },
        "required": ["query"],
    },
    func=search_notes,
)

registry.register(
    name="read_note",
    description="Read the complete text of a specific note by title or ID.",
    parameters={
        "type": "object",
        "properties": {
            "title_or_id": {"type": "string", "description": "The title or ID number of the note to read."}
        },
        "required": ["title_or_id"],
    },
    func=read_note,
)

registry.register(
    name="delete_note",
    description="Delete a note by title or ID. Always requires user confirmation.",
    parameters={
        "type": "object",
        "properties": {
            "title_or_id": {"type": "string", "description": "The title or ID number of the note to delete."}
        },
        "required": ["title_or_id"],
    },
    func=delete_note,
)
