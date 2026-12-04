"""
memory.py — Conversation memory with SQLite persistence.

Stores conversation turns in SQLite (data/migi.db) so context survives restarts.
Provides configurable max_turns (default ~10 turns = 20 messages) and option to disable persistence.
Never stores audio.
"""

import sqlite3
import logging
from pathlib import Path
from threading import Lock
from typing import List, Dict

logger = logging.getLogger("migi.memory")


class ConversationMemory:
    """Thread-safe conversation memory backed by SQLite and an in-memory sliding window."""

    def __init__(
        self,
        db_path: Path,
        max_turns: int = 10,
        persist: bool = True,
    ):
        self.db_path = Path(db_path)
        self.max_turns = max_turns
        self.persist = persist
        self._history: List[Dict[str, str]] = []
        self._lock = Lock()

        if self.persist:
            self._init_db()
            self._load_from_db()

    def _get_connection(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(str(self.db_path), check_same_thread=False)

    def _init_db(self) -> None:
        """Create conversation_history table if it does not exist."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS conversation_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.commit()
            logger.info("Conversation database initialized at %s", self.db_path)
        except Exception as exc:
            logger.error("Failed to initialize conversation SQLite table: %s", exc)

    def _load_from_db(self) -> None:
        """Load recent messages from SQLite on startup."""
        max_messages = self.max_turns * 2
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT role, content FROM conversation_history
                    ORDER BY id DESC LIMIT ?
                    """,
                    (max_messages,),
                )
                rows = cursor.fetchall()

            # Rows are in reverse order (newest first), reverse back
            with self._lock:
                self._history = [{"role": row[0], "content": row[1]} for row in reversed(rows)]
            logger.info("Loaded %d previous messages from SQLite database.", len(self._history))
        except Exception as exc:
            logger.error("Failed to load conversation history from SQLite: %s", exc)

    def add_user(self, content: str) -> None:
        """Add a user message."""
        content = content.strip()
        if not content:
            return
        with self._lock:
            self._history.append({"role": "user", "content": content})
            self._trim()

        if self.persist:
            self._persist_message("user", content)

    def add_assistant(self, content: str) -> None:
        """Add an assistant message."""
        content = content.strip()
        if not content:
            return
        with self._lock:
            self._history.append({"role": "assistant", "content": content})
            self._trim()

        if self.persist:
            self._persist_message("assistant", content)

    def _persist_message(self, role: str, content: str) -> None:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO conversation_history (role, content) VALUES (?, ?)",
                    (role, content),
                )
                conn.commit()
        except Exception as exc:
            logger.error("Failed to persist message to SQLite: %s", exc)

    def get_messages(self) -> List[Dict[str, str]]:
        """Return a copy of recent messages for LLM context."""
        with self._lock:
            return list(self._history)

    def clear(self) -> None:
        """Clear conversation history both in-memory and in SQLite."""
        with self._lock:
            self._history.clear()

        if self.persist:
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM conversation_history")
                    conn.commit()
                logger.info("Cleared conversation history from SQLite database.")
            except Exception as exc:
                logger.error("Failed to clear SQLite conversation history: %s", exc)

    def _trim(self) -> None:
        """Ensure in-memory history doesn't exceed 2 * max_turns."""
        max_messages = self.max_turns * 2
        if len(self._history) > max_messages:
            self._history = self._history[-max_messages:]


# Helper for detecting clear history voice requests
_CLEAR_COMMANDS = {
    "clear history",
    "clear our history",
    "clear the history",
    "clear conversation",
    "reset conversation",
    "reset history",
    "forget what we talked about",
    "forget our conversation",
    "forget our chat",
    "wipe memory",
    "delete history",
}


def is_clear_history_command(text: str) -> bool:
    """Return True if text is a command to clear conversation history."""
    normalized = text.lower().strip().rstrip(".!?")
    return normalized in _CLEAR_COMMANDS
