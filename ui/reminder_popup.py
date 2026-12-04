"""
reminder_popup.py — Interactive desktop alert popup for firing reminders.
Provides:
- Chime + notification dialog
- Done, Snooze 10 min, Dismiss buttons
"""

import logging
from typing import Optional, Callable, Dict, Any
from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPushButton, QGraphicsDropShadowEffect
)
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont

logger = logging.getLogger("migi.reminder_popup")


class ReminderPopup(QWidget):
    """Notification popup displayed when a reminder fires."""

    action_selected = Signal(str, int)  # action ('done', 'snooze', 'dismiss'), reminder_id

    def __init__(self, reminder: Dict[str, Any], is_missed: bool = False, on_action: Optional[Callable[[str, int], None]] = None, parent=None):
        super().__init__(parent)
        self.reminder = reminder
        self.rem_id = reminder["id"]
        self.is_missed = is_missed
        self._on_action_cb = on_action

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        self._init_ui()
        self._center_on_screen()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(12, 12, 12, 12)

        # Container card with dark theme
        container = QWidget()
        container.setStyleSheet("""
            QWidget {
                background-color: #1e1e2e;
                border: 1px solid #45475a;
                border-radius: 12px;
            }
        """)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 160))
        shadow.setOffset(0, 4)
        container.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(container)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(10)

        # Header badge
        badge_text = "⚠️ Missed Reminder" if self.is_missed else "🔔 Reminder"
        badge_color = "#f59e0b" if self.is_missed else "#89b4fa"
        lbl_badge = QLabel(badge_text)
        lbl_badge.setFont(QFont("Segoe UI", 10, QFont.Bold))
        lbl_badge.setStyleSheet(f"color: {badge_color}; border: none; background: transparent;")
        card_layout.addWidget(lbl_badge)

        # Reminder text
        lbl_text = QLabel(self.reminder.get("text", "Reminder"))
        lbl_text.setFont(QFont("Segoe UI", 13, QFont.Bold))
        lbl_text.setStyleSheet("color: #ffffff; border: none; background: transparent;")
        lbl_text.setWordWrap(True)
        lbl_text.setMaximumWidth(320)
        card_layout.addWidget(lbl_text)

        # Due time subtitle
        t_str = self.reminder.get("remind_at", "")[:16].replace("T", " ")
        repeat = self.reminder.get("repeat", "none")
        rep_str = f" • Repeats {repeat}" if repeat != "none" else ""
        lbl_time = QLabel(f"Scheduled for {t_str}{rep_str}")
        lbl_time.setFont(QFont("Segoe UI", 9))
        lbl_time.setStyleSheet("color: #a6adc8; border: none; background: transparent;")
        card_layout.addWidget(lbl_time)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        # 1. Done button
        btn_done = QPushButton("✅ Done")
        btn_done.setCursor(Qt.PointingHandCursor)
        btn_done.setStyleSheet("""
            QPushButton {
                background-color: #22c55e;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 6px 12px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover { background-color: #16a34a; }
        """)
        btn_done.clicked.connect(lambda: self._handle_click("done"))
        btn_layout.addWidget(btn_done)

        # 2. Snooze 10m button
        btn_snooze = QPushButton("⏰ Snooze 10m")
        btn_snooze.setCursor(Qt.PointingHandCursor)
        btn_snooze.setStyleSheet("""
            QPushButton {
                background-color: #3b82f6;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 6px 12px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover { background-color: #2563eb; }
        """)
        btn_snooze.clicked.connect(lambda: self._handle_click("snooze"))
        btn_layout.addWidget(btn_snooze)

        # 3. Dismiss button
        btn_dismiss = QPushButton("❌ Dismiss")
        btn_dismiss.setCursor(Qt.PointingHandCursor)
        btn_dismiss.setStyleSheet("""
            QPushButton {
                background-color: #45475a;
                color: #cdd6f4;
                border: none;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 11px;
            }
            QPushButton:hover { background-color: #585b70; color: white; }
        """)
        btn_dismiss.clicked.connect(lambda: self._handle_click("dismiss"))
        btn_layout.addWidget(btn_dismiss)

        card_layout.addLayout(btn_layout)
        root_layout.addWidget(container)

    def _center_on_screen(self):
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        # Top-right corner of screen (similar to Windows toast notification)
        x = screen.right() - self.width() - 24
        y = screen.top() + 48
        self.move(x, y)

    def _handle_click(self, action: str):
        logger.info("ReminderPopup action: '%s' for reminder #%d", action, self.rem_id)
        if self._on_action_cb:
            self._on_action_cb(action, self.rem_id)
        self.action_selected.emit(action, self.rem_id)
        self.close()
