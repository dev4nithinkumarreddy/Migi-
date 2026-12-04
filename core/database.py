"""
database.py — Unified SQLite database manager with migrations for Migi.
Manages:
- conversation_history
- notes
- tasks
- events
- reminders
"""

import sqlite3
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional

from core.paths import get_database_path

logger = logging.getLogger("migi.database")


def get_db_path(config: Optional[dict] = None) -> Path:
    return get_database_path()


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = db_path or get_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # Enable WAL mode for smooth concurrent reads and writes across background threads
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
    except Exception:
        pass
    return conn


def init_database(db_path: Optional[Path] = None) -> None:
    """Run migrations to ensure all tables and columns exist safely without data loss."""
    path = db_path or get_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with get_connection(path) as conn:
        cursor = conn.cursor()

        # 1. Conversation History table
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

        # 2. Notes table
        cursor.execute(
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

        # 3. Tasks table
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                notes TEXT DEFAULT '',
                due_at TEXT,
                priority TEXT DEFAULT 'normal',
                status TEXT DEFAULT 'open',
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )

        # 4. Events table (Schedule)
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                start_at TEXT NOT NULL,
                end_at TEXT,
                location TEXT,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )

        # 5. Reminders table
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                remind_at TEXT NOT NULL,
                repeat TEXT DEFAULT 'none',
                status TEXT DEFAULT 'pending',
                linked_task_id INTEGER,
                linked_event_id INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # ── Column Migration Verification ──────────────────────────────────
        def _ensure_columns(table: str, required_cols: dict):
            cursor.execute(f"PRAGMA table_info({table});")
            existing = {row["name"].lower() for row in cursor.fetchall()}
            for col, col_type in required_cols.items():
                if col.lower() not in existing:
                    logger.info("Migrating table '%s': adding column '%s'", table, col)
                    cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type};")

        _ensure_columns("tasks", {
            "title": "TEXT NOT NULL DEFAULT ''",
            "notes": "TEXT DEFAULT ''",
            "due_at": "TEXT",
            "priority": "TEXT DEFAULT 'normal'",
            "status": "TEXT DEFAULT 'open'",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "completed_at": "TEXT",
        })

        _ensure_columns("events", {
            "title": "TEXT NOT NULL DEFAULT ''",
            "start_at": "TEXT NOT NULL DEFAULT ''",
            "end_at": "TEXT",
            "location": "TEXT",
            "notes": "TEXT DEFAULT ''",
            "created_at": "TEXT NOT NULL DEFAULT ''",
        })

        _ensure_columns("reminders", {
            "text": "TEXT NOT NULL DEFAULT ''",
            "remind_at": "TEXT NOT NULL DEFAULT ''",
            "repeat": "TEXT DEFAULT 'none'",
            "status": "TEXT DEFAULT 'pending'",
            "linked_task_id": "INTEGER",
            "linked_event_id": "INTEGER",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
        })

        conn.commit()

    logger.info("Database initialized and migrations verified at %s", path)
