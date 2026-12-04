"""
clipboard_tools.py — Smart Clipboard Intelligence for MIGI.

Provides:
- get_clipboard: Retrieve text currently stored in the system clipboard.
- set_clipboard: Copy text to clipboard.
- task_from_clipboard: Directly create a task from clipboard contents.
- note_from_clipboard: Directly save clipboard contents to a note.
"""

import logging
from typing import Optional, Dict, Any
from PySide6.QtWidgets import QApplication

from tools.registry import registry
from tools.tasks import add_task
from tools.notes import add_note

logger = logging.getLogger("migi.clipboard")


def _get_qclipboard():
    """Ensure QApplication is initialized and return clipboard instance."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app.clipboard()


def get_clipboard(context: Optional[Dict[str, Any]] = None) -> str:
    """Read the current text content from the system clipboard."""
    try:
        cb = _get_qclipboard()
        text = cb.text().strip()
        if not text:
            return "Your clipboard is currently empty or contains non-text content."
        preview = text if len(text) <= 120 else text[:117] + "..."
        logger.info("Retrieved clipboard: '%s'", preview)
        return f"Clipboard content: '{preview}'"
    except Exception as exc:
        logger.error("Failed to read clipboard: %s", exc)
        return f"Failed to read clipboard: {str(exc)}"


def set_clipboard(text: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Copy text to the system clipboard."""
    try:
        cb = _get_qclipboard()
        cb.setText(text.strip())
        preview = text if len(text) <= 60 else text[:57] + "..."
        logger.info("Copied to clipboard: '%s'", preview)
        return f"Copied to clipboard: '{preview}'"
    except Exception as exc:
        logger.error("Failed to set clipboard: %s", exc)
        return f"Failed to set clipboard: {str(exc)}"


def task_from_clipboard(
    priority: str = "normal",
    due_at: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Read clipboard text and add it as a new task."""
    cb = _get_qclipboard()
    text = cb.text().strip()
    if not text:
        return "Clipboard is empty. Copy some text first to create a task."

    # Use first line or up to 80 chars as title, remainder as notes
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = lines[0] if lines else text[:80]
    if len(title) > 80:
        title = title[:77] + "..."
    notes = "\n".join(lines[1:]) if len(lines) > 1 else ""

    return add_task(title=title, notes=notes, due_at=due_at, priority=priority, context=context)


def note_from_clipboard(
    title: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Read clipboard text and save it as a new note."""
    cb = _get_qclipboard()
    text = cb.text().strip()
    if not text:
        return "Clipboard is empty. Copy some text first to save a note."

    clean_title = (title or "").strip()
    if not clean_title:
        first_line = text.splitlines()[0].strip() if text else "Clipboard Note"
        clean_title = first_line[:30] if len(first_line) > 30 else first_line

    return add_note(title=clean_title, content=text, context=context)


# ── Register Tools ───────────────────────────────────────────────────────────

registry.register(
    name="get_clipboard",
    description="Read the text currently stored in the Windows system clipboard.",
    parameters={"type": "object", "properties": {}},
    func=get_clipboard,
)

registry.register(
    name="set_clipboard",
    description="Copy given text to the Windows system clipboard.",
    parameters={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Text content to copy."}
        },
        "required": ["text"],
    },
    func=set_clipboard,
)

registry.register(
    name="task_from_clipboard",
    description="Create a task using the text currently on the system clipboard.",
    parameters={
        "type": "object",
        "properties": {
            "priority": {"type": "string", "description": "Priority: low, normal, or high."},
            "due_at": {"type": "string", "description": "Optional ISO 8601 due datetime."},
        },
    },
    func=task_from_clipboard,
)

registry.register(
    name="note_from_clipboard",
    description="Save the text currently on the system clipboard into a note.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Optional title for the note."}
        },
    },
    func=note_from_clipboard,
)
