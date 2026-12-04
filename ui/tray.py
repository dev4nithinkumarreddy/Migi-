"""
tray.py — System-tray icon with Show / Mute / Clear History / Quit actions.

Provides a persistent tray icon so the user can always find Migi
even when the floating icon is obscured, and can toggle mute or clear history.
"""

from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, Qt


def _make_tray_pixmap(size: int = 64) -> QPixmap:
    """Draw a simple blue circle with 'M' as the tray icon."""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))  # transparent background

    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)

    # Blue circle
    painter.setBrush(QColor("#4A9EFF"))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(2, 2, size - 4, size - 4)

    # White "M"
    font = QFont("Segoe UI", int(size * 0.35), QFont.Bold)
    painter.setFont(font)
    painter.setPen(QColor("white"))
    painter.drawText(pix.rect(), Qt.AlignCenter, "M")

    painter.end()
    return pix


class SystemTray(QSystemTrayIcon):
    """System-tray icon with Show, Mute Wake Word, Clear History, and Quit actions."""

    def __init__(self, icon_widget, dispatcher, app: QApplication):
        super().__init__()
        self._icon_widget = icon_widget
        self._dispatcher = dispatcher

        self.setIcon(QIcon(_make_tray_pixmap()))
        self.setToolTip("Migi — Voice Assistant")

        # ── Context menu ─────────────────────────────────────────────────────
        self._menu = QMenu()
        self._show_action = self._menu.addAction("Show Migi", self._show_icon)
        self._menu.addSeparator()

        self._mute_action = self._menu.addAction("🔇 Mute Wake Word", self._toggle_mute)
        self._clear_action = self._menu.addAction("🧹 Clear History", self._clear_history)
        self._menu.addSeparator()
        self._menu.addAction("📋 Show Tasks", self._icon_widget.show_tasks_requested.emit)
        self._menu.addAction("📝 Show Notes", self._icon_widget.show_notes_requested.emit)
        self._menu.addSeparator()
        self._menu.addAction("⚙ Settings", self._icon_widget.settings_requested.emit)
        self._menu.addSeparator()
        self._menu.addAction("Quit", app.quit)
        self.setContextMenu(self._menu)

        # Connect mute state changes to update tray menu text
        self._dispatcher.mute_state_changed.connect(self._on_mute_changed)

        # Connect native Windows 10/11 Action Center toast notifications
        if hasattr(self._dispatcher, "toast_requested"):
            self._dispatcher.toast_requested.connect(self.show_toast)

        # Double-click on tray icon → show the floating icon
        self.activated.connect(self._on_activated)

        self.show()

    # ── Slots ────────────────────────────────────────────────────────────────

    def show_toast(self, title: str, message: str, msecs: int = 8000) -> None:
        """Display a native Windows 10/11 Action Center toast notification."""
        try:
            self.showMessage(title, message, QSystemTrayIcon.Information, msecs)
        except Exception:
            pass

    def _show_icon(self):
        self._icon_widget.bring_to_front()

    def _toggle_mute(self):
        self._dispatcher.toggle_wake_mute()

    def _clear_history(self):
        self._dispatcher.clear_memory()

    def _on_mute_changed(self, is_muted: bool):
        if is_muted:
            self._mute_action.setText("🔔 Unmute Wake Word")
        else:
            self._mute_action.setText("🔇 Mute Wake Word")

    def _on_activated(self, reason):
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self._show_icon()
