"""
bubble.py — Speech bubble with support for text responses and interactive confirmation buttons.

Shows Migi's reply text with a rounded-rectangle background.
Supports interactive Yes/No buttons for confirmation flows.
Automatically hides after a configurable timeout and fades in/out.
"""

from typing import Optional, Callable
from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPushButton,
    QGraphicsOpacityEffect,
)
from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QFont, QPen, QLinearGradient, QBrush


class SpeechBubble(QWidget):
    """Tooltip-style bubble that appears above the floating icon."""

    # Signal emitted when a confirmation button is clicked
    confirmation_answered = Signal(bool)

    def __init__(self, parent_icon, config: dict):
        super().__init__()  # no Qt parent — independent top-level window
        self._parent_icon = parent_icon
        self._max_width = config["ui"]["bubble_max_width"]
        self._confirmation_callback: Optional[Callable[[bool], None]] = None

        # ── Window flags ─────────────────────────────────────────────────────
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

        # ── Layout + label ───────────────────────────────────────────────────
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 14)

        self._label = QLabel()
        self._label.setWordWrap(True)
        self._label.setMaximumWidth(self._max_width - 28)
        self._label.setFont(QFont("Segoe UI", 10))
        self._label.setStyleSheet("color: #e0e0e0;")
        layout.addWidget(self._label)

        # ── Card container for Generative UI cards ───────────────────────────
        self._card_slot = QWidget()
        self._card_layout = QVBoxLayout(self._card_slot)
        self._card_layout.setContentsMargins(0, 4, 0, 4)
        self._card_layout.setSpacing(0)
        self._card_slot.hide()
        layout.addWidget(self._card_slot)

        # ── Confirmation buttons container ───────────────────────────────────
        self._btn_widget = QWidget()
        btn_layout = QHBoxLayout(self._btn_widget)
        btn_layout.setContentsMargins(0, 6, 0, 0)
        btn_layout.setSpacing(10)

        self._btn_yes = QPushButton("✅ Yes")
        self._btn_yes.setCursor(Qt.PointingHandCursor)
        self._btn_yes.setFocusPolicy(Qt.NoFocus)
        self._btn_yes.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22c55e, stop:1 #16a34a);
                color: white;
                border: 1px solid rgba(255, 255, 255, 0.2);
                border-radius: 8px;
                padding: 6px 16px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #16a34a;
            }
            QPushButton:pressed {
                background: #15803d;
            }
        """)

        self._btn_no = QPushButton("❌ No")
        self._btn_no.setCursor(Qt.PointingHandCursor)
        self._btn_no.setFocusPolicy(Qt.NoFocus)
        self._btn_no.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ef4444, stop:1 #dc2626);
                color: white;
                border: 1px solid rgba(255, 255, 255, 0.2);
                border-radius: 8px;
                padding: 6px 16px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #dc2626;
            }
            QPushButton:pressed {
                background: #b91c1c;
            }
        """)

        btn_layout.addWidget(self._btn_yes)
        btn_layout.addWidget(self._btn_no)
        self._btn_widget.hide()
        layout.addWidget(self._btn_widget)

        # Connect button signals
        self._btn_yes.clicked.connect(lambda: self._on_button_clicked(True))
        self._btn_no.clicked.connect(lambda: self._on_button_clicked(False))

        # ── Fade effect ──────────────────────────────────────────────────────
        self._opacity_fx = QGraphicsOpacityEffect(self)
        self._opacity_fx.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity_fx)

        self._fade_anim = QPropertyAnimation(self._opacity_fx, b"opacity")
        self._fade_anim.setDuration(220)
        self._fade_anim.setEasingCurve(QEasingCurve.OutCubic)

        # ── Auto-hide timer ──────────────────────────────────────────────────
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_timeout)

    # ── Public API ───────────────────────────────────────────────────────────

    def clear_cards(self):
        """Remove any active card widget."""
        while self._card_layout.count():
            item = self._card_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._card_slot.hide()

    def show_message(self, text: str, duration_ms: int = 8000):
        """Display *text* in the bubble and auto-hide after *duration_ms*."""
        self._btn_widget.hide()
        self.clear_cards()
        self._confirmation_callback = None
        self._label.setText(text)
        self.adjustSize()
        self._position_above_icon()
        self.bring_to_front()

        # Fade in
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._opacity_fx.opacity())
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()

        # Schedule auto-hide
        self._hide_timer.start(duration_ms)

    def show_card(self, card_widget: QWidget, text: Optional[str] = None, duration_ms: int = 12000):
        """Display an interactive Generative UI card with optional intro text."""
        self._btn_widget.hide()
        self.clear_cards()
        self._confirmation_callback = None

        if text:
            self._label.setText(text)
            self._label.show()
        else:
            self._label.hide()

        self._card_layout.addWidget(card_widget)
        self._card_slot.show()
        self.adjustSize()
        self._position_above_icon()
        self.bring_to_front()

        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._opacity_fx.opacity())
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()

        self._hide_timer.start(duration_ms)

    def show_confirmation(
        self,
        text: str,
        on_response: Optional[Callable[[bool], None]] = None,
        timeout_sec: float = 8.0,
    ):
        """Show a confirmation prompt with Yes / No buttons."""
        self._label.setText(text)
        self._confirmation_callback = on_response
        self._btn_widget.show()
        self.adjustSize()
        self._position_above_icon()
        self.bring_to_front()

        # Fade in
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._opacity_fx.opacity())
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()

        # Timeout automatically rejects after timeout_sec
        self._hide_timer.start(int(timeout_sec * 1000))

    def bring_to_front(self):
        """Ensure bubble is visible and stays on top on Windows."""
        self.show()
        self.raise_()
        try:
            import ctypes
            hwnd = int(self.winId())
            ctypes.windll.user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0043)
        except Exception:
            pass

    def hide_message(self):
        """Fade out and hide the bubble."""
        self._hide_timer.stop()
        self._btn_widget.hide()
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._opacity_fx.opacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self._on_fade_out_done)
        self._fade_anim.start()

    def _on_button_clicked(self, answer: bool):
        """Handle button click on Yes or No."""
        self._hide_timer.stop()
        if self._confirmation_callback:
            cb = self._confirmation_callback
            self._confirmation_callback = None
            cb(answer)
        self.confirmation_answered.emit(answer)
        self.hide_message()

    def _on_timeout(self):
        """Handle timeout."""
        if self._confirmation_callback:
            cb = self._confirmation_callback
            self._confirmation_callback = None
            # Timeout resolves to False (safe decline)
            cb(False)
            self.confirmation_answered.emit(False)
        self.hide_message()

    # ── Painting ─────────────────────────────────────────────────────────────

    def paintEvent(self, _event):
        """Draw a dark rounded rectangle with a small tail pointer."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        tail_h = 8  # small triangular tail

        # Rounded rect body (above the tail)
        body_rect = self.rect().adjusted(2, 2, -2, -(tail_h + 2))
        path = QPainterPath()
        path.addRoundedRect(body_rect, 14, 14)

        # Tail triangle (centered at bottom)
        cx = w / 2
        path.moveTo(cx - 8, body_rect.bottom())
        path.lineTo(cx, h - 2)
        path.lineTo(cx + 8, body_rect.bottom())

        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, QColor(26, 30, 46, 245))
        grad.setColorAt(1.0, QColor(16, 18, 30, 252))

        painter.setPen(QPen(QColor(148, 163, 184, 50), 1.2))
        painter.setBrush(grad)
        painter.drawPath(path)
        painter.end()

    # ── Internals ────────────────────────────────────────────────────────────

    def _position_above_icon(self):
        """Position the bubble centred above the parent icon widget."""
        if not self._parent_icon:
            return
        icon_pos = self._parent_icon.pos()
        icon_size = self._parent_icon.width()
        sh = self.sizeHint()
        bw = max(sh.width(), self.width(), 80)
        bh = max(sh.height(), self.height(), 40)
        x = icon_pos.x() + icon_size // 2 - bw // 2
        y = icon_pos.y() - bh - 6
        if y < 10:
            y = icon_pos.y() + icon_size + 6  # show below if no room above
        self.setGeometry(max(10, x), y, bw, bh)

    def _on_fade_out_done(self):
        """Called when the fade-out animation finishes."""
        try:
            self._fade_anim.finished.disconnect(self._on_fade_out_done)
        except RuntimeError:
            pass
        self.hide()
