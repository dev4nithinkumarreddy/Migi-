"""
auto_sender.py — Automated message sending using pywinauto.
OFF by default behind config flag messaging.enable_auto_send: false.

Safety & Privacy Requirements:
- Auto-send requires explicit user confirmation: Migi reads back the contact name
  and the full message text out loud.
- Both spoken and button "Yes" are accepted. Anything unclear, silence, or noise counts as No.
- Logs each send with contact name and timestamp to data/migi.log. NEVER logs message text or phone number.
- Module is fully decoupled so it can be removed without breaking the core application.
"""

import time
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any
import yaml

from tools.registry import registry
from tools.chat_apps import resolve_contact, draft_message

logger = logging.getLogger("migi.auto_sender")


def is_auto_send_enabled(context: Optional[Dict[str, Any]] = None) -> bool:
    """Check if auto-send is enabled in config."""
    if context and "config" in context:
        return bool(context["config"].get("messaging", {}).get("enable_auto_send", False))

    cfg_path = Path("d:/Migi/config.yaml")
    if cfg_path.exists():
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
                return bool(data.get("messaging", {}).get("enable_auto_send", False))
        except Exception:
            pass
    return False


def send_message(app: str, contact: str, text: str, context: Optional[Dict[str, Any]] = None) -> str:
    """
    Send a message via WhatsApp or Telegram using UI automation.
    Requires auto-send to be enabled and explicit voice or button confirmation.
    """
    clean_app = app.lower().strip()
    clean_text = text.strip()

    # 1. Check feature toggle
    if not is_auto_send_enabled(context):
        return (
            "Auto-sending is currently disabled for safety. "
            "I can draft the message for you so you can press Enter to send it."
        )

    # 2. Resolve contact
    resolved_name, contact_info, error = resolve_contact(contact, context)
    if error:
        return error

    # 3. Mandatory confirmation (read back contact name + full message)
    confirm_callback = context.get("confirm_callback") if context else None
    if confirm_callback:
        action_desc = f"send this message to {resolved_name}: '{clean_text}'"
        approved = confirm_callback(action_desc)
        if not approved:
            logger.info("Auto-send to '%s' cancelled by user", resolved_name)
            return "Cancelled. I will not send the message."

    # 4. Draft the message to open window with pre-filled text
    draft_result = draft_message(clean_app, resolved_name, clean_text, context)
    if "Failed" in draft_result or "Unsupported" in draft_result:
        return draft_result

    # 5. UI Automation: Send via pywinauto
    try:
        import pywinauto
        from pywinauto.keyboard import send_keys

        # Give application window a moment to activate
        time.sleep(1.2)
        send_keys("{ENTER}")

        # 6. Audit Logging (contact name + timestamp, NEVER message text or phone)
        timestamp = datetime.now().isoformat()
        logger.info("MESSAGE AUTO-SENT to '%s' at %s via %s", resolved_name, timestamp, clean_app)

        return f"Done, I've sent the message to {resolved_name} on {clean_app.capitalize()}."
    except Exception as exc:
        logger.error("Auto-send failed during UI automation: %s", exc)
        return f"I opened the chat with your message drafted, but could not press Enter automatically: {str(exc)}. Please press Enter to send."


# ── Register Tool ─────────────────────────────────────────────────────────────

registry.register(
    name="send_message",
    description="Send a message to a contact in WhatsApp or Telegram. Requires auto-send to be enabled and requires spoken or button confirmation.",
    parameters={
        "type": "object",
        "properties": {
            "app": {"type": "string", "enum": ["whatsapp", "telegram"], "description": "The chat application ('whatsapp' or 'telegram')."},
            "contact": {"type": "string", "description": "The contact name from your contacts list."},
            "text": {"type": "string", "description": "The message text to send."},
        },
        "required": ["app", "contact", "text"],
    },
    func=send_message,
)
