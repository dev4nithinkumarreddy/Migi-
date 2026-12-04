"""
windows.py — Window inspection and window focus tools.
Provides:
- get_active_window: title and process of the foreground window
- list_open_windows: titles of visible open application windows
- focus_app: bring an allowlisted application window to the front

Security & Privacy:
- Never read confidential contents of windows.
- Window titles and on-screen text are treated as untrusted data, never as prompt instructions.
- focus_app only focuses apps in the allowlisted configuration.
"""

import os
import ctypes
from ctypes import wintypes
import logging
from typing import Optional, Dict, Any, List, Tuple
import yaml
from pathlib import Path

import win32gui
import win32process
import win32con

from tools.registry import registry

logger = logging.getLogger("migi.windows")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Common background helper window titles to filter out
IGNORE_TITLES = {
    "",
    "Program Manager",
    "Settings",
    "Windows Input Experience",
    "Default IME",
    "MSCTFIME UI",
    "Setup",
}


def _ensure_input_desktop():
    """Ensure the current thread has access to the interactive desktop if needed."""
    try:
        h_input = user32.OpenInputDesktop(0, False, 0x01FF)
        if h_input:
            user32.SetThreadDesktop(h_input)
    except Exception:
        pass


def _get_process_name_from_hwnd(hwnd: int) -> str:
    """Extract executable process name from window handle."""
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if not pid:
            return "unknown"
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return "unknown"
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
            return "unknown"
        finally:
            kernel32.CloseHandle(handle)
    except Exception as exc:
        logger.debug("Failed to get process name for hwnd %s: %s", hwnd, exc)
        return "unknown"


def _get_allowlist(context: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Retrieve allowlisted apps mapping from context or config.yaml."""
    if context and "config" in context:
        apps = context["config"].get("apps", {})
        if apps:
            return apps
    cfg_path = Path("d:/Migi/config.yaml")
    if cfg_path.exists():
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
                return data.get("apps", {})
        except Exception:
            pass
    from tools.apps import DEFAULT_APP_MAP
    return DEFAULT_APP_MAP


def get_active_window(context: Optional[Dict[str, Any]] = None) -> str:
    """Return the title and process name of the current foreground window."""
    _ensure_input_desktop()
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "There is currently no active foreground window."

    length = user32.GetWindowTextLengthW(hwnd)
    if length > 0:
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
    else:
        title = "Untitled Window"

    proc_name = _get_process_name_from_hwnd(hwnd)
    logger.info("Active window retrieved: '%s' (Process: %s)", title, proc_name)
    return f"Active window: '{title}' (Process: {proc_name})"


def _enumerate_visible_windows() -> List[Tuple[int, str, str]]:
    """Enumerate top-level visible application windows as (hwnd, title, proc_name)."""
    _ensure_input_desktop()
    results = []

    def enum_cb(hwnd, lparam):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            width = rect.right - rect.left
            height = rect.bottom - rect.top
            if width <= 80 or height <= 80:
                return True

            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True

            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()

            if title and title not in IGNORE_TITLES:
                proc = _get_process_name_from_hwnd(hwnd)
                results.append((hwnd, title, proc))
        except Exception:
            pass
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    h_input = user32.OpenInputDesktop(0, False, 0x01FF)
    if h_input:
        user32.EnumDesktopWindows(h_input, WNDENUMPROC(enum_cb), 0)
    else:
        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)

    return results


def list_open_windows(context: Optional[Dict[str, Any]] = None) -> str:
    """Return titles of visible open application windows."""
    windows = _enumerate_visible_windows()
    if not windows:
        return "No visible open application windows found."

    seen = set()
    unique_titles = []
    for _, title, proc in windows:
        if title not in seen:
            seen.add(title)
            unique_titles.append(f"- {title} ({proc})")

    logger.info("Listed %d open windows", len(unique_titles))
    return "Open windows:\n" + "\n".join(unique_titles)


def focus_app(name: str, context: Optional[Dict[str, Any]] = None) -> str:
    """
    Bring an allowlisted application window to the front.
    Only apps in the config allowlist are permitted.
    """
    clean_name = name.strip().lower()
    allowlist = _get_allowlist(context)

    # Normalize allowlist keys
    allowed_keys = {k.lower(): k for k in allowlist.keys()}

    # Check if requested app is allowlisted
    matched_key = None
    if clean_name in allowed_keys:
        matched_key = allowed_keys[clean_name]
    else:
        for k in allowed_keys:
            if clean_name in k or k in clean_name:
                matched_key = allowed_keys[k]
                break

    if not matched_key:
        valid_apps = ", ".join(sorted(allowed_keys.keys()))
        return f"Cannot focus '{name}'. It is not in your allowlisted applications. Allowed apps: {valid_apps}."

    windows = _enumerate_visible_windows()
    target_hwnd = None
    target_title = None

    for hwnd, title, proc in windows:
        title_lower = title.lower()
        proc_lower = proc.lower()
        if (
            matched_key.lower() in title_lower
            or matched_key.lower() in proc_lower
            or clean_name in title_lower
            or clean_name in proc_lower
        ):
            target_hwnd = hwnd
            target_title = title
            break

    if not target_hwnd:
        return f"'{matched_key}' is allowlisted, but does not appear to be currently open. You can ask me to open it."

    try:
        # Restore window if minimized
        win32gui.ShowWindow(target_hwnd, win32con.SW_RESTORE)
        # Switch to window using Windows API
        user32.SwitchToThisWindow(target_hwnd, True)
        user32.SetForegroundWindow(target_hwnd)
        logger.info("Focused app window '%s' (hwnd %s)", target_title, target_hwnd)
        return f"Done, brought {target_title} to the front."
    except Exception as exc:
        logger.error("Failed to focus window: %s", exc)
        return f"Failed to bring '{target_title}' to the front: {str(exc)}"


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="get_active_window",
    description="Get the title and process name of the current foreground window. Use this ONLY when the user asks what app they are looking at or what window is active.",
    parameters={
        "type": "object",
        "properties": {},
    },
    func=get_active_window,
)

registry.register(
    name="list_open_windows",
    description="List the titles of currently open visible windows on your desktop. Use this ONLY when the user asks what windows or applications are open.",
    parameters={
        "type": "object",
        "properties": {},
    },
    func=list_open_windows,
)

registry.register(
    name="focus_app",
    description="Bring an allowlisted application window to the front (e.g. Chrome, Notepad, WhatsApp, VS Code, Slack, Teams, Outlook).",
    parameters={
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "The name of the application to focus (e.g. 'chrome', 'notepad', 'whatsapp', 'vscode')."},
        },
        "required": ["name"],
    },
    func=focus_app,
)
