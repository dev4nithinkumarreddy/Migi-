"""
lists_window.py — Modern UI window displaying Tasks and Notes lists.
Features:
- Tasks tab with filter (Open, Today, Done, All) and interactive checkboxes to mark tasks done
- Notes tab with search filter and full content view
"""

import logging
from PySide6.QtWidgets import (
    QWidget, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QListWidget, QListWidgetItem, QCheckBox, QLineEdit,
    QComboBox, QScrollArea, QFrame
)
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QFont, QColor

from core.database import get_connection, init_database
from tools.tasks import complete_task

logger = logging.getLogger("migi.lists_window")


class ListsWindow(QDialog):
    """Window showing user's tasks and notes."""

    def __init__(self, initial_tab: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Migi — Tasks & Notes")
        self.resize(520, 580)
        self.setStyleSheet("""
            QDialog {
                background-color: #1e1e2e;
                color: #cdd6f4;
            }
            QTabWidget::pane {
                border: 1px solid #313244;
                border-radius: 8px;
                background-color: #181825;
            }
            QTabBar::tab {
                background: #181825;
                color: #a6adc8;
                padding: 8px 20px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-weight: bold;
            }
            QTabBar::tab:selected {
                background: #313244;
                color: #89b4fa;
            }
            QLineEdit, QComboBox {
                background: #313244;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 12px;
            }
            QScrollArea {
                border: none;
                background: transparent;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Header title
        header_layout = QHBoxLayout()
        lbl_title = QLabel("Migi Workspace")
        lbl_title.setFont(QFont("Segoe UI", 14, QFont.Bold))
        lbl_title.setStyleSheet("color: #cdd6f4;")
        header_layout.addWidget(lbl_title)
        header_layout.addStretch()

        btn_refresh = QPushButton("🔄 Refresh")
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.setStyleSheet("background: #313244; color: #cdd6f4; border: 1px solid #45475a; border-radius: 6px; padding: 4px 10px;")
        btn_refresh.clicked.connect(self.refresh_data)
        header_layout.addWidget(btn_refresh)
        layout.addLayout(header_layout)

        # Tab Widget
        self.tabs = QTabWidget()
        self.tab_tasks = QWidget()
        self.tab_notes = QWidget()

        self._init_tasks_tab()
        self._init_notes_tab()

        self.tabs.addTab(self.tab_tasks, "📋 Tasks")
        self.tabs.addTab(self.tab_notes, "📝 Notes")
        self.tabs.setCurrentIndex(initial_tab)
        layout.addWidget(self.tabs)

        self.refresh_data()

    def _init_tasks_tab(self):
        t_layout = QVBoxLayout(self.tab_tasks)
        t_layout.setContentsMargins(12, 12, 12, 12)
        t_layout.setSpacing(10)

        # Filter bar
        f_layout = QHBoxLayout()
        lbl_f = QLabel("Filter:")
        lbl_f.setStyleSheet("color: #a6adc8;")
        f_layout.addWidget(lbl_f)

        self.cb_task_filter = QComboBox()
        self.cb_task_filter.addItems(["Open", "Today", "Done", "All"])
        self.cb_task_filter.currentTextChanged.connect(lambda: self.load_tasks())
        f_layout.addWidget(self.cb_task_filter)
        f_layout.addStretch()
        t_layout.addLayout(f_layout)

        # Scroll area for tasks
        self.tasks_scroll = QScrollArea()
        self.tasks_scroll.setWidgetResizable(True)
        self.tasks_container = QWidget()
        self.tasks_layout = QVBoxLayout(self.tasks_container)
        self.tasks_layout.setContentsMargins(4, 4, 4, 4)
        self.tasks_layout.setSpacing(8)
        self.tasks_layout.addStretch()
        self.tasks_scroll.setWidget(self.tasks_container)
        t_layout.addWidget(self.tasks_scroll)

    def _init_notes_tab(self):
        n_layout = QVBoxLayout(self.tab_notes)
        n_layout.setContentsMargins(12, 12, 12, 12)
        n_layout.setSpacing(10)

        # Search box
        self.txt_notes_search = QLineEdit()
        self.txt_notes_search.setPlaceholderText("🔍 Search notes by title or content...")
        self.txt_notes_search.textChanged.connect(lambda: self.load_notes())
        n_layout.addWidget(self.txt_notes_search)

        # Scroll area for notes
        self.notes_scroll = QScrollArea()
        self.notes_scroll.setWidgetResizable(True)
        self.notes_container = QWidget()
        self.notes_layout = QVBoxLayout(self.notes_container)
        self.notes_layout.setContentsMargins(4, 4, 4, 4)
        self.notes_layout.setSpacing(8)
        self.notes_layout.addStretch()
        self.notes_scroll.setWidget(self.notes_container)
        n_layout.addWidget(self.notes_scroll)

    def refresh_data(self):
        self.load_tasks()
        self.load_notes()

    def load_tasks(self):
        # Clear existing task widgets
        while self.tasks_layout.count() > 1:
            item = self.tasks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        filter_name = self.cb_task_filter.currentText().lower()
        init_database()
        from datetime import datetime
        now = datetime.now().astimezone()
        today_prefix = now.strftime("%Y-%m-%d")

        with get_connection() as conn:
            cursor = conn.cursor()
            if filter_name == "done":
                cursor.execute("SELECT * FROM tasks WHERE status = 'done' ORDER BY completed_at DESC, id DESC")
            elif filter_name == "today":
                cursor.execute("SELECT * FROM tasks WHERE status = 'open' AND due_at LIKE ? ORDER BY due_at ASC", (f"{today_prefix}%",))
            elif filter_name == "all":
                cursor.execute("SELECT * FROM tasks ORDER BY status ASC, id DESC")
            else:  # open
                cursor.execute("SELECT * FROM tasks WHERE status = 'open' ORDER BY due_at IS NULL, due_at ASC, id DESC")
            rows = cursor.fetchall()

        if not rows:
            lbl_empty = QLabel(f"No {filter_name} tasks found.")
            lbl_empty.setStyleSheet("color: #6c7086; font-style: italic; padding: 20px;")
            lbl_empty.setAlignment(Qt.AlignCenter)
            self.tasks_layout.insertWidget(0, lbl_empty)
            return

        for r in rows:
            card = self._create_task_card(r)
            self.tasks_layout.insertWidget(self.tasks_layout.count() - 1, card)

    def _create_task_card(self, row) -> QWidget:
        task_id = row["id"]
        title = row["title"]
        status = row["status"]
        priority = row["priority"]
        due_at = row["due_at"]

        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background: #1e1e2e;
                border: 1px solid #313244;
                border-radius: 8px;
                padding: 6px;
            }
        """)
        c_layout = QHBoxLayout(card)
        c_layout.setContentsMargins(8, 6, 8, 6)

        # Checkbox
        chk = QCheckBox()
        chk.setChecked(status == "done")
        chk.setCursor(Qt.PointingHandCursor)
        chk.stateChanged.connect(lambda state, tid=task_id: self._on_task_check_changed(tid, state))
        c_layout.addWidget(chk)

        # Title & details
        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        lbl_title = QLabel(f"#{task_id} {title}")
        lbl_title.setFont(QFont("Segoe UI", 10, QFont.Bold if status == "open" else QFont.Normal))
        if status == "done":
            lbl_title.setStyleSheet("color: #6c7086; text-decoration: line-through;")
        else:
            lbl_title.setStyleSheet("color: #cdd6f4;")
        text_layout.addWidget(lbl_title)

        sub_parts = []
        if due_at:
            sub_parts.append(f"Due: {due_at[:16].replace('T', ' ')}")
        if priority != "normal":
            sub_parts.append(f"Priority: {priority.upper()}")
        if sub_parts:
            lbl_sub = QLabel(" • ".join(sub_parts))
            lbl_sub.setFont(QFont("Segoe UI", 8))
            lbl_sub.setStyleSheet("color: #89b4fa;")
            text_layout.addWidget(lbl_sub)

        c_layout.addLayout(text_layout)
        c_layout.addStretch()
        return card

    def _on_task_check_changed(self, task_id: int, state: int):
        init_database()
        from datetime import datetime
        now_iso = datetime.now().astimezone().isoformat()
        is_done = state == Qt.Checked.value or state == 2
        with get_connection() as conn:
            if is_done:
                conn.execute("UPDATE tasks SET status = 'done', completed_at = ? WHERE id = ?", (now_iso, task_id))
            else:
                conn.execute("UPDATE tasks SET status = 'open', completed_at = NULL WHERE id = ?", (task_id,))
            conn.commit()
        logger.info("Task #%d status updated to %s via UI", task_id, "done" if is_done else "open")
        self.load_tasks()

    def load_notes(self):
        while self.notes_layout.count() > 1:
            item = self.notes_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        query = self.txt_notes_search.text().strip().lower()
        init_database()
        with get_connection() as conn:
            cursor = conn.cursor()
            if query:
                q_param = f"%{query}%"
                cursor.execute(
                    "SELECT * FROM notes WHERE LOWER(title) LIKE ? OR LOWER(content) LIKE ? ORDER BY id DESC",
                    (q_param, q_param),
                )
            else:
                cursor.execute("SELECT * FROM notes ORDER BY id DESC")
            rows = cursor.fetchall()

        if not rows:
            lbl_empty = QLabel("No notes found.")
            lbl_empty.setStyleSheet("color: #6c7086; font-style: italic; padding: 20px;")
            lbl_empty.setAlignment(Qt.AlignCenter)
            self.notes_layout.insertWidget(0, lbl_empty)
            return

        for r in rows:
            card = self._create_note_card(r)
            self.notes_layout.insertWidget(self.notes_layout.count() - 1, card)

    def _create_note_card(self, row) -> QWidget:
        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background: #1e1e2e;
                border: 1px solid #313244;
                border-radius: 8px;
                padding: 8px;
            }
        """)
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(8, 6, 8, 6)
        c_layout.setSpacing(4)

        lbl_title = QLabel(f"#{row['id']} {row['title']}")
        lbl_title.setFont(QFont("Segoe UI", 10, QFont.Bold))
        lbl_title.setStyleSheet("color: #89b4fa;")
        c_layout.addWidget(lbl_title)

        lbl_content = QLabel(row["content"])
        lbl_content.setFont(QFont("Segoe UI", 9))
        lbl_content.setStyleSheet("color: #cdd6f4;")
        lbl_content.setWordWrap(True)
        c_layout.addWidget(lbl_content)

        lbl_date = QLabel(f"Created: {row['created_at']}")
        lbl_date.setFont(QFont("Segoe UI", 8))
        lbl_date.setStyleSheet("color: #6c7086;")
        c_layout.addWidget(lbl_date)

        return card
