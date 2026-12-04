"""
screen_intelligence.py — Screen Intelligence & Snapshot Tools for MIGI.

Provides:
- capture_active_window: Capture a visual snapshot of the foreground window.
- inspect_screen: Retrieve details about screen resolution, active window dimensions, and monitor setup.

Security:
- Never captures screenshots passively in the background.
- Captures are only triggered by explicit user voice request.
"""

import os
import ctypes
import logging
from pathlib import Path
from typing import Optional, Dict, Any
from PySide6.QtWidgets import QApplication

import win32gui
import win32process
from tools.registry import registry
from tools.windows import _get_process_name_from_hwnd

logger = logging.getLogger("migi.screen")


def capture_active_window(
    save_filename: Optional[str] = "active_window.png",
    context: Optional[Dict[str, Any]] = None,
) -> str:
    """Capture a screenshot of the foreground application window."""
    try:
        app = QApplication.instance()
        if app is None:
            app = QApplication([])

        screen = app.primaryScreen()
        if not screen:
            return "Failed to access screen for capture."

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            # Fall back to full screen if no foreground window is focused
            geo = screen.geometry()
            x, y, w, h = geo.x(), geo.y(), geo.width(), geo.height()
            title = "Desktop Screen"
            proc_name = "desktop"
        else:
            title = win32gui.GetWindowText(hwnd).strip() or "Untitled"
            proc_name = _get_process_name_from_hwnd(hwnd)
            rect = win32gui.GetWindowRect(hwnd)
            x, y, r, b = rect
            w = max(50, r - x)
            h = max(50, b - y)

        # Grab window rectangle
        pixmap = screen.grabWindow(0, x, y, w, h)
        if pixmap.isNull():
            return "Could not capture active window."

        # Save to data/screenshots
        screenshots_dir = Path(__file__).resolve().parent.parent / "data" / "screenshots"
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        filename = (save_filename or "active_window.png").replace("/", "_").replace("\\", "_")
        target_path = screenshots_dir / filename

        success = pixmap.save(str(target_path), "PNG")
        if not success:
            return f"Failed to save screenshot to {target_path}."

        logger.info("Captured active window '%s' (%s) -> %s", title, proc_name, target_path)
        return f"Captured active window '{title}' ({proc_name}, {w}x{h} px). Screenshot saved to {target_path}."

    except Exception as exc:
        logger.error("Failed to capture active window: %s", exc)
        return f"Failed to capture window snapshot: {str(exc)}"


def inspect_screen(context: Optional[Dict[str, Any]] = None) -> str:
    """Query screen dimensions, scale factor, and active window layout."""
    try:
        app = QApplication.instance()
        if app is None:
            app = QApplication([])

        screen = app.primaryScreen()
        geom = screen.geometry()
        dpr = screen.devicePixelRatio()

        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd).strip() if hwnd else "None"
        proc = _get_process_name_from_hwnd(hwnd) if hwnd else "unknown"

        return (
            f"Display resolution: {geom.width()}x{geom.height()} at {int(dpr*100)}% scaling. "
            f"Active foreground app: '{proc}' (Window: '{title}')."
        )
    except Exception as exc:
        logger.error("Failed to inspect screen: %s", exc)
        return f"Failed to inspect screen: {str(exc)}"


# ── Register Tools ───────────────────────────────────────────────────────────

registry.register(
    name="capture_active_window",
    description="Take a visual snapshot of the currently focused application window.",
    parameters={
        "type": "object",
        "properties": {
            "save_filename": {
                "type": "string",
                "description": "Optional filename for the snapshot (default 'active_window.png').",
            }
        },
    },
    func=capture_active_window,
)

registry.register(
    name="inspect_screen",
    description="Inspect display resolution, scaling, and the active foreground window geometry.",
    parameters={"type": "object", "properties": {}},
    func=inspect_screen,
)
