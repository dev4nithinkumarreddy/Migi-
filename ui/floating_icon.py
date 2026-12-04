"""
floating_icon.py — Draggable, animated floating circle widget.

The icon is a small frameless, always-on-top circle that lives on the desktop.
It has four visual states (idle, listening, thinking, speaking), each with a
distinct colour and pulse animation.  Left-click to push-to-talk, right-click
for a context menu, and drag to reposition.
"""

from typing import Optional, Dict, Any
from PySide6.QtWidgets import QWidget, QMenu, QApplication
from PySide6.QtCore import (
    Qt, Signal, Slot, QPropertyAnimation, QEasingCurve,
    Property, QTimer, QPoint, QSize, QRect,
)
from PySide6.QtGui import (
    QPainter, QColor, QRadialGradient, QPen, QFont,
    QRegion, QCursor,
)

from ui.bubble import SpeechBubble


# ── State definitions ────────────────────────────────────────────────────────

_STATE_STYLES = {
    # state: (base_colour, glow_colour, pulse_duration_ms)
    "idle":      (QColor("#4A9EFF"), QColor(74, 158, 255, 60),  3000),
    "listening": (QColor("#4ADE80"), QColor(74, 222, 128, 80),   800),
    "thinking":  (QColor("#FBBF24"), QColor(251, 191, 36, 70),  1200),
    "speaking":  (QColor("#A78BFA"), QColor(167, 139, 250, 70), 1000),
}


class FloatingIcon(QWidget):
    """Small draggable floating circle with animated state colours."""

    # ── Signals ──────────────────────────────────────────────────────────────
    clicked = Signal()           # emitted on a left-click (push-to-talk)
    state_changed = Signal(str)  # emitted when the visual state changes
    mute_toggled = Signal()      # emitted to toggle wake word mute
    clear_history_requested = Signal()  # emitted to clear conversation history
    show_tasks_requested = Signal()     # emitted to open Tasks window
    show_notes_requested = Signal()     # emitted to open Notes window
    settings_requested = Signal()       # emitted to open Settings window

    # ── Construction ─────────────────────────────────────────────────────────

    def __init__(self, config: dict, parent=None):
        super().__init__(parent)
        self._config = config
        self._size = config["ui"]["icon_size"]  # e.g. 64 or 72
        self._margin = 16  # generous margin for audio waves and glow
        self._total_size = self._size + self._margin * 2
        self._state = "idle"
        self._is_muted = False
        self._audio_level: float = 0.0
        self._target_audio_level: float = 0.0

        # Drag tracking
        self._drag_start_pos = None   # global pos at mouse-press
        self._drag_origin = None      # widget pos at mouse-press
        self._dragged = False         # True when a real drag happened
        self._snap_anim: Optional[QPropertyAnimation] = None

        # ── Window flags ─────────────────────────────────────────────────────
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool               # hides from taskbar
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(self._total_size, self._total_size)

        # ── Position: bottom-right of the primary screen with margin ─────────
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(
            screen.x() + screen.width() - self._total_size - 40,
            screen.y() + screen.height() - self._total_size - 80,
        )

        # ── Pulse animation ──────────────────────────────────────────────────
        self._pulse_value: float = 0.0
        self._anim = QPropertyAnimation(self, b"pulse")
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.InOutSine)
        self._anim.setLoopCount(-1)  # loop forever

        # ── Audio amplitude smoothing decay timer ────────────────────────────
        self._decay_timer = QTimer(self)
        self._decay_timer.setInterval(25)  # 40 fps
        self._decay_timer.timeout.connect(self._on_audio_decay)
        self._decay_timer.start()

        # ── Speech bubble ────────────────────────────────────────────────────
        self._bubble = SpeechBubble(self, config)

        # Start in idle state
        self.set_state("idle")
        self.bring_to_front()

    # ── Pulse property (drives the animation) ────────────────────────────────

    def _get_pulse(self) -> float:
        return self._pulse_value

    def _set_pulse(self, v: float):
        self._pulse_value = v
        self.update()  # trigger repaint

    pulse = Property(float, _get_pulse, _set_pulse)

    def _on_audio_decay(self):
        """Smoothly interpolate current audio level towards target with decay."""
        if abs(self._audio_level - self._target_audio_level) > 0.01:
            self._audio_level += (self._target_audio_level - self._audio_level) * 0.35
            self.update()
        elif self._target_audio_level > 0.0:
            self._target_audio_level = max(0.0, self._target_audio_level - 0.08)

    @Slot(float)
    def set_audio_level(self, level: float):
        """Set real-time audio amplitude (0.0 to 1.0) from listener or TTS."""
        self._target_audio_level = max(0.0, min(1.0, float(level)))

    # ── Public API / Slots ───────────────────────────────────────────────────

    def bring_to_front(self):
        """Ensure widget is visible and stays on top of all windows on Windows."""
        self.show()
        self.raise_()
        self.activateWindow()
        try:
            import ctypes
            hwnd = int(self.winId())
            # HWND_TOPMOST = -1, SWP_NOMOVE = 0x0002, SWP_NOSIZE = 0x0001, SWP_SHOWWINDOW = 0x0040
            ctypes.windll.user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0043)
        except Exception:
            pass

    @Slot(str)
    def set_state(self, state: str):
        """Change the visual state: 'idle', 'listening', 'thinking', 'speaking'."""
        if state not in _STATE_STYLES:
            return
        self._state = state

        # Restart the animation with the new state's duration
        _, _, duration = _STATE_STYLES[state]
        self._anim.stop()
        self._anim.setDuration(duration)
        self._anim.start()

        self.state_changed.emit(state)
        self.bring_to_front()
        self.update()

    @Slot(str)
    @Slot(str, int)
    @Slot(str)
    @Slot(str, int)
    def show_bubble(self, text: str, duration_ms: int = -1):
        """Show *text* in the speech bubble above the icon."""
        if duration_ms <= 0:
            duration_ms = self._config["ui"]["bubble_timeout_ms"]
        self._bubble.show_message(text, duration_ms)

    @Slot(object)
    @Slot(object, str)
    @Slot(object, str, int)
    def show_card(self, card_widget, text: Optional[str] = None, duration_ms: int = 12000):
        """Show interactive Generative UI card in speech bubble."""
        self._bubble.show_card(card_widget, text=text, duration_ms=duration_ms)

    @Slot(str, object)
    @Slot(str, object, float)
    def show_confirmation(self, text: str, on_response=None, timeout_sec: float = 8.0):
        """Show confirmation prompt with interactive Yes/No buttons."""
        self._bubble.show_confirmation(text, on_response=on_response, timeout_sec=timeout_sec)

    @Slot()
    @Slot(bool)
    def set_muted(self, muted: bool):
        """Update muted visual state."""
        self._is_muted = bool(muted)
        self.update()

    # ── Painting ─────────────────────────────────────────────────────────────

    def paintEvent(self, _event):
        """Draw the 3D fluid orb, audio amplitude ripples, specular highlight, and mute badge."""
        base, glow_colour, _ = _STATE_STYLES[self._state]
        p = self._pulse_value  # 0.0 → 1.0
        lvl = self._audio_level  # 0.0 → 1.0

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        cx, cy = self._total_size / 2, self._total_size / 2
        radius = self._size / 2 - 2

        # ── 1. Audio-reactive ripple wave (when listening/speaking or audio present) ──
        if self._state in ("listening", "speaking") or lvl > 0.05:
            wave_radius = radius + 4 + (self._margin - 5) * (0.3 * p + 0.7 * lvl)
            wave_alpha = int(40 + 90 * lvl)
            wave_col = QColor(glow_colour)
            wave_col.setAlpha(min(255, wave_alpha))
            painter.setPen(QPen(wave_col, 2.2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(
                cx - wave_radius, cy - wave_radius,
                wave_radius * 2, wave_radius * 2,
            )

        # ── 2. Ambient outer glow ───────────────────────────────────────────
        glow_alpha = int(45 + 60 * p + 50 * lvl)
        glow = QColor(glow_colour)
        glow.setAlpha(min(255, glow_alpha))
        glow_radius = radius + 2 + 5 * p + 4 * lvl
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(
            cx - glow_radius, cy - glow_radius,
            glow_radius * 2, glow_radius * 2,
        )

        # ── 3. 3D Spherical Orb with specular highlight ──────────────────────
        hx, hy = cx - radius * 0.3, cy - radius * 0.35
        grad = QRadialGradient(hx, hy, radius * 1.3)
        grad.setColorAt(0.0, QColor(255, 255, 255, 230))  # glossy glint
        grad.setColorAt(0.25, base.lighter(135))
        grad.setColorAt(0.75, base)
        grad.setColorAt(1.0, base.darker(135))

        painter.setBrush(grad)
        painter.setPen(QPen(base.lighter(120), 1.2))
        painter.drawEllipse(
            cx - radius, cy - radius, radius * 2, radius * 2
        )

        # ── 4. Center letter "M" with subtle drop shadow ─────────────────────
        font = QFont("Segoe UI", int(self._size * 0.35), QFont.Bold)
        painter.setFont(font)
        # Drop shadow
        painter.setPen(QColor(0, 0, 0, 95))
        painter.drawText(
            QRect(1, 1, int(self._total_size), int(self._total_size)),
            Qt.AlignCenter,
            "M",
        )
        # Main text
        painter.setPen(QColor("white"))
        painter.drawText(
            QRect(0, 0, int(self._total_size), int(self._total_size)),
            Qt.AlignCenter,
            "M",
        )

        # ── 5. Mute Badge ────────────────────────────────────────────────────
        if self._is_muted:
            badge_radius = 8
            bx = cx + radius * 0.68
            by = cy + radius * 0.68
            painter.setPen(QPen(QColor("#1e1e2e"), 2.2))
            painter.setBrush(QColor("#EF4444"))
            painter.drawEllipse(
                bx - badge_radius, by - badge_radius,
                badge_radius * 2, badge_radius * 2,
            )
            painter.setPen(QPen(QColor("white"), 2.0))
            painter.drawLine(int(bx - 3.5), int(by + 3.5), int(bx + 3.5), int(by - 3.5))

        painter.end()

    # ── Mouse handling (drag + click + magnetic edge-snapping) ───────────────

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self._snap_anim and self._snap_anim.state() == QPropertyAnimation.Running:
                self._snap_anim.stop()
            self._drag_start_pos = event.globalPosition().toPoint()
            self._drag_origin = self.pos()
            self._dragged = False
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_start_pos is not None:
            delta = event.globalPosition().toPoint() - self._drag_start_pos
            if delta.manhattanLength() > 5:
                self._dragged = True
                self.move(self._drag_origin + delta)
                if self._bubble.isVisible():
                    self._bubble._position_above_icon()
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if not self._dragged:
                # A click, not a drag → push-to-talk
                self.clicked.emit()
            else:
                # Magnetic screen edge snap with fluid spring physics
                screen = QApplication.primaryScreen().availableGeometry()
                cur_pos = self.pos()
                target_x = cur_pos.x()
                target_y = cur_pos.y()
                snap_margin = 20
                threshold = 85

                if cur_pos.x() < screen.x() + threshold:
                    target_x = screen.x() + snap_margin
                elif cur_pos.x() > screen.x() + screen.width() - self._total_size - threshold:
                    target_x = screen.x() + screen.width() - self._total_size - snap_margin

                if cur_pos.y() < screen.y() + threshold:
                    target_y = screen.y() + snap_margin
                elif cur_pos.y() > screen.y() + screen.height() - self._total_size - threshold:
                    target_y = screen.y() + screen.height() - self._total_size - snap_margin

                if target_x != cur_pos.x() or target_y != cur_pos.y():
                    self._snap_anim = QPropertyAnimation(self, b"pos")
                    self._snap_anim.setDuration(350)
                    self._snap_anim.setStartValue(cur_pos)
                    self._snap_anim.setEndValue(QPoint(target_x, target_y))
                    self._snap_anim.setEasingCurve(QEasingCurve.OutBack)
                    self._snap_anim.valueChanged.connect(lambda: self._bubble._position_above_icon() if self._bubble.isVisible() else None)
                    self._snap_anim.start()

            self._drag_start_pos = None
            event.accept()

    # ── Context menu (right-click) ───────────────────────────────────────────

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1e1e2e; color: #cdd6f4; border: 1px solid #45475a; }"
            "QMenu::item:selected { background: #45475a; }"
        )

        mute_label = "🔔  Unmute Wake Word" if self._is_muted else "🔇  Mute Wake Word"
        menu.addAction(mute_label, self.mute_toggled.emit)
        menu.addAction("🧹  Clear History", self.clear_history_requested.emit)
        menu.addSeparator()
        menu.addAction("📋  Show Tasks", self.show_tasks_requested.emit)
        menu.addAction("📝  Show Notes", self.show_notes_requested.emit)
        menu.addSeparator()
        menu.addAction("⚙   Settings", self.settings_requested.emit)
        menu.addAction("❌  Quit", QApplication.instance().quit)

        menu.exec(event.globalPos())
