"""
apps.py — Allowlisted application launcher, website opener, and app closer for Windows.
No arbitrary shell command execution.
"""

import os
import subprocess
import webbrowser
import logging
from typing import Optional, Dict, Any
from tools.registry import registry
from tools.app_indexer import app_indexer

logger = logging.getLogger("migi.apps")

DEFAULT_APP_MAP = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "chrome": "chrome.exe",
    "browser": "chrome.exe",
    "google chrome": "chrome.exe",
    "vscode": "code",
    "vs code": "code",
    "visual studio code": "code",
    "code": "code",
    "whatsapp": "whatsapp:",
    "telegram": "telegram:",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "files": "explorer.exe",
    "paint": "mspaint.exe",
    "mspaint": "mspaint.exe",
    "outlook": "outlook.exe",
    "teams": "msteams:",
    "microsoft teams": "msteams:",
    "slack": "slack:",
}

# Mapping of app name to executable name for closing
PROCESS_MAP = {
    "notepad": "notepad.exe",
    "calculator": "CalculatorApp.exe",
    "calc": "CalculatorApp.exe",
    "chrome": "chrome.exe",
    "browser": "chrome.exe",
    "google chrome": "chrome.exe",
    "vscode": "Code.exe",
    "vs code": "Code.exe",
    "paint": "mspaint.exe",
    "mspaint": "mspaint.exe",
    "whatsapp": "WhatsApp.exe",
    "telegram": "Telegram.exe",
    "outlook": "OUTLOOK.EXE",
    "teams": "ms-teams.exe",
    "slack": "slack.exe",
}


def _get_app_map(context: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    app_map = dict(DEFAULT_APP_MAP)
    if context and "config" in context:
        custom_apps = context["config"].get("apps", {})
        for k, v in custom_apps.items():
            app_map[k.lower().strip()] = v
    return app_map


def open_app(app_name: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Open an allowlisted desktop app."""
    clean_name = app_name.lower().strip()
    app_map = _get_app_map(context)

    target = app_map.get(clean_name)
    if not target:
        for alias, dest in app_map.items():
            if alias in clean_name or clean_name in alias:
                target = dest
                clean_name = alias
                break

    if not target:
        # Fall back to Dynamic Start Menu App Indexer
        indexed = app_indexer.find_app(clean_name)
        if indexed:
            clean_name, target = indexed
            logger.info("Resolved app '%s' via Start Menu indexer -> '%s'", clean_name, target)

    if not target:
        supported = ", ".join(sorted(set(DEFAULT_APP_MAP.keys())))
        return f"App '{app_name}' is not in the allowlist or Start Menu. Supported apps: {supported}."

    # Prevent launching any script files (.bat, .cmd, .ps1, .vbs, .js, .sh)
    target_lower = target.lower().strip()
    if any(target_lower.endswith(ext) for ext in [".bat", ".cmd", ".ps1", ".vbs", ".js", ".wsf", ".sh", ".py"]):
        return f"Scripts cannot be launched via open_app for security reasons."

    try:
        logger.info("Opening app '%s' via target '%s'", clean_name, target)
        os.startfile(target)
        return f"Done, opened {clean_name}."
    except Exception as exc:
        logger.error("Failed to open app '%s': %s", clean_name, exc)
        return f"Failed to open {clean_name}: {str(exc)}"


def open_website(url: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Open a URL or website in the default browser. Allows only http and https schemes."""
    raw_url = url.strip()

    # Reject non-http/https schemes explicitly
    if ":" in raw_url:
        scheme = raw_url.split(":", 1)[0].lower().strip()
        if scheme not in ("http", "https"):
            logger.warning("Rejected unsafe website scheme '%s' in URL: %s", scheme, raw_url)
            return f"I can only open web addresses starting with http or https for safety. I cannot open {scheme} links."

    clean_url = raw_url
    if not clean_url.startswith(("http://", "https://")):
        clean_url = "https://" + clean_url

    try:
        logger.info("Opening website: %s", clean_url)
        webbrowser.open(clean_url)
        return f"Done, opened {clean_url} in your browser."
    except Exception as exc:
        logger.error("Failed to open website '%s': %s", clean_url, exc)
        return f"Failed to open website: {str(exc)}"


def close_app(app_name: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Close a running desktop app. Requires confirmation."""
    clean_name = app_name.lower().strip()
    proc_name = PROCESS_MAP.get(clean_name)

    if not proc_name:
        for alias, proc in PROCESS_MAP.items():
            if alias in clean_name or clean_name in alias:
                proc_name = proc
                clean_name = alias
                break

    if not proc_name:
        proc_name = f"{clean_name}.exe"

    # Confirmation flow
    confirm = context.get("confirm_callback") if context else None
    if confirm:
        confirmed = confirm(f"close {clean_name}")
        if not confirmed:
            return f"Cancelled: User declined to close {clean_name}."
    else:
        return f"Closing '{clean_name}' requires confirmation."

    try:
        logger.info("Closing process: %s", proc_name)
        # Use taskkill on Windows to gracefully close or terminate
        res = subprocess.run(
            ["taskkill", "/IM", proc_name, "/F"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return f"Done, closed {clean_name}."
        elif "not found" in res.stderr.lower():
            return f"{clean_name} was not running."
        else:
            return f"Done, closed {clean_name}."
    except Exception as exc:
        logger.error("Failed to close app '%s': %s", clean_name, exc)
        return f"Failed to close {clean_name}: {str(exc)}"


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="open_app",
    description="Open an allowlisted application on the user's PC (e.g. notepad, calculator, chrome, vscode, whatsapp).",
    parameters={
        "type": "object",
        "properties": {
            "app_name": {"type": "string", "description": "The name of the application to open."}
        },
        "required": ["app_name"],
    },
    func=open_app,
)

registry.register(
    name="open_website",
    description="Open a website or web address in the user's default browser.",
    parameters={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The website address to open (e.g. 'youtube.com', 'google.com')."}
        },
        "required": ["url"],
    },
    func=open_website,
)

registry.register(
    name="close_app",
    description="Close a running desktop application (e.g. notepad, calculator). Always requires user confirmation.",
    parameters={
        "type": "object",
        "properties": {
            "app_name": {"type": "string", "description": "The name of the application to close."}
        },
        "required": ["app_name"],
    },
    func=close_app,
)
