"""
cards.py — Generative UI Cards for Migi Voice Assistant.

Provides interactive, glassmorphic visual widgets rendered inside or alongside the speech bubble:
1. TaskCardWidget: Interactive task card with priority badge and complete checkbox.
2. ConflictCardWidget: Schedule conflict card showing overlapping events and resolution actions.
3. NoteCardWidget: Note preview card with copy-to-clipboard and open actions.
4. LiveTranscriptWidget: Real-time listening indicator with animated soundwave bars.
"""

from typing import Optional, Callable
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox,
    QFrame, QApplication
)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QFont, QColor, QPainter, QBrush, QPen


class CardContainer(QFrame):
    """Base glassmorphic styled frame for all Migi cards."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            CardContainer {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(30, 34, 48, 235), stop:1 rgba(20, 23, 34, 245));
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
            }
        """)


class TaskCardWidget(CardContainer):
    """Interactive card for a Task with checkbox and priority badge."""

    task_completed = Signal(int)  # emits task_id when checked

    def __init__(self, task_id: int, title: str, priority: str = "normal", due_at: Optional[str] = None, parent=None):
        super().__init__(parent)
        self._task_id = task_id

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Header row: Priority badge + Due date
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)

        prio_color = {
            "high": "#EF4444",    # red
            "normal": "#3B82F6",  # blue
            "low": "#10B981",     # green
        }.get(priority.lower(), "#3B82F6")

        prio_badge = QLabel(f"● {priority.upper()}")
        prio_badge.setFont(QFont("Segoe UI", 8, QFont.Bold))
        prio_badge.setStyleSheet(f"color: {prio_color}; background: rgba(0,0,0,0.25); border-radius: 4px; padding: 2px 6px;")
        header_layout.addWidget(prio_badge)

        header_layout.addStretch()

        if due_at:
            # Shorten ISO date if present
            due_clean = due_at[11:16] if "T" in due_at else due_at
            due_label = QLabel(f"Due {due_clean}")
            due_label.setFont(QFont("Segoe UI", 8))
            due_label.setStyleSheet("color: #94A3B8;")
            header_layout.addWidget(due_label)

        layout.addLayout(header_layout)

        # Task content row: Checkbox + Title
        content_layout = QHBoxLayout()
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(8)

        self._check = QCheckBox()
        self._check.setCursor(Qt.PointingHandCursor)
        self._check.setStyleSheet("""
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border-radius: 5px;
                border: 2px solid #64748B;
                background: rgba(15, 23, 42, 0.6);
            }
            QCheckBox::indicator:hover {
                border-color: #38BDF8;
            }
            QCheckBox::indicator:checked {
                background: #10B981;
                border-color: #10B981;
            }
        """)
        self._check.toggled.connect(self._on_toggled)
        content_layout.addWidget(self._check)

        self._title_label = QLabel(title)
        self._title_label.setFont(QFont("Segoe UI", 10, QFont.Medium))
        self._title_label.setStyleSheet("color: #F8FAFC;")
        self._title_label.setWordWrap(True)
        content_layout.addWidget(self._title_label, stretch=1)

        layout.addLayout(content_layout)

    def _on_toggled(self, checked: bool):
        if checked:
            self._title_label.setStyleSheet("color: #64748B; text-decoration: line-through;")
            self.task_completed.emit(self._task_id)


class ConflictCardWidget(CardContainer):
    """Card displaying a calendar conflict with visual warning and action button."""

    action_clicked = Signal(str)  # emits action name e.g. 'reschedule'

    def __init__(self, new_event_title: str, conflict_text: str, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # Warning Header
        header = QHBoxLayout()
        warn_icon = QLabel("⚠️")
        warn_icon.setFont(QFont("Segoe UI", 11))
        header.addWidget(warn_icon)

        title_lbl = QLabel("Schedule Conflict Detected")
        title_lbl.setFont(QFont("Segoe UI", 9, QFont.Bold))
        title_lbl.setStyleSheet("color: #F59E0B;")
        header.addWidget(title_lbl)
        header.addStretch()
        layout.addLayout(header)

        # Conflict Details
        desc_lbl = QLabel(f"'{new_event_title}' overlaps with:\n{conflict_text}")
        desc_lbl.setFont(QFont("Segoe UI", 9))
        desc_lbl.setStyleSheet("color: #CBD5E1;")
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        # Quick action buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        btn_resched = QPushButton("Reschedule")
        btn_resched.setCursor(Qt.PointingHandCursor)
        btn_resched.setFont(QFont("Segoe UI", 8, QFont.Bold))
        btn_resched.setStyleSheet("""
            QPushButton {
                background: #3B82F6;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 4px 10px;
            }
            QPushButton:hover { background: #2563EB; }
        """)
        btn_resched.clicked.connect(lambda: self.action_clicked.emit("reschedule"))
        btn_layout.addWidget(btn_resched)

        btn_keep = QPushButton("Keep Both")
        btn_keep.setCursor(Qt.PointingHandCursor)
        btn_keep.setFont(QFont("Segoe UI", 8))
        btn_keep.setStyleSheet("""
            QPushButton {
                background: rgba(255, 255, 255, 0.1);
                color: #CBD5E1;
                border: 1px solid rgba(255, 255, 255, 0.15);
                border-radius: 6px;
                padding: 4px 10px;
            }
            QPushButton:hover { background: rgba(255, 255, 255, 0.18); }
        """)
        btn_keep.clicked.connect(lambda: self.action_clicked.emit("keep"))
        btn_layout.addWidget(btn_keep)

        btn_layout.addStretch()
        layout.addLayout(btn_layout)


class NoteCardWidget(CardContainer):
    """Card displaying a note preview with a copy-to-clipboard button."""

    def __init__(self, title: str, content: str, parent=None):
        super().__init__(parent)
        self._content = content

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Header
        header = QHBoxLayout()
        note_badge = QLabel("📝 Note")
        note_badge.setFont(QFont("Segoe UI", 8, QFont.Bold))
        note_badge.setStyleSheet("color: #A78BFA; background: rgba(167, 139, 250, 0.15); border-radius: 4px; padding: 2px 6px;")
        header.addWidget(note_badge)

        title_lbl = QLabel(title)
        title_lbl.setFont(QFont("Segoe UI", 9, QFont.Bold))
        title_lbl.setStyleSheet("color: #F8FAFC;")
        header.addWidget(title_lbl)
        header.addStretch()

        self._btn_copy = QPushButton("Copy")
        self._btn_copy.setCursor(Qt.PointingHandCursor)
        self._btn_copy.setFont(QFont("Segoe UI", 8))
        self._btn_copy.setStyleSheet("""
            QPushButton {
                background: rgba(255, 255, 255, 0.1);
                color: #CBD5E1;
                border: 1px solid rgba(255, 255, 255, 0.15);
                border-radius: 4px;
                padding: 2px 8px;
            }
            QPushButton:hover { background: rgba(255, 255, 255, 0.2); }
        """)
        self._btn_copy.clicked.connect(self._copy_content)
        header.addWidget(self._btn_copy)
        layout.addLayout(header)

        # Content preview
        content_lbl = QLabel(content)
        content_lbl.setFont(QFont("Segoe UI", 9))
        content_lbl.setStyleSheet("color: #CBD5E1;")
        content_lbl.setWordWrap(True)
        content_lbl.setMaximumHeight(80)
        layout.addWidget(content_lbl)

    def _copy_content(self):
        clipboard = QApplication.clipboard()
        clipboard.setText(self._content)
        self._btn_copy.setText("Copied! ✓")
        self._btn_copy.setStyleSheet("background: #10B981; color: white; border: none; border-radius: 4px; padding: 2px 8px;")
        QTimer.singleShot(2000, lambda: self._btn_copy.setText("Copy"))


class LiveTranscriptWidget(QWidget):
    """Soundwave visualizer bars + live transcription text during recording."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._level = 0.0
        self._text = "Listening..."

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(8)

        self._lbl = QLabel(self._text)
        self._lbl.setFont(QFont("Segoe UI", 9, QFont.Normal))
        self._lbl.setStyleSheet("color: #38BDF8; font-style: italic;")
        layout.addWidget(self._lbl)

        layout.addStretch()

    def set_level(self, level: float):
        self._level = max(0.0, min(1.0, level))
        self.update()

    def set_text(self, text: str):
        self._text = text
        self._lbl.setText(text)
