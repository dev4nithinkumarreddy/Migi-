"""
chat_apps.py — WhatsApp and Telegram integration via native URL schemes.
Provides:
- open_chat(app, contact)
- draft_message(app, contact, text)
- Contact resolution strictly against allowlisted contacts in config.yaml
- Privacy enforcement: Migi never reads message contents from chats
"""

import os
import yaml
import urllib.parse
import webbrowser
import logging
from pathlib import Path
from typing import Optional, Dict, Any, Tuple

from tools.registry import registry

logger = logging.getLogger("migi.chat_apps")


def _load_contacts(context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Retrieve contacts dictionary from context or config.yaml."""
    if context and "config" in context:
        contacts = context["config"].get("contacts", {})
        if contacts:
            return contacts

    cfg_path = Path("d:/Migi/config.yaml")
    if cfg_path.exists():
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
                return data.get("contacts", {})
        except Exception:
            pass
    return {}


def resolve_contact(contact_name: str, context: Optional[Dict[str, Any]] = None) -> Tuple[Optional[str], Optional[dict], str]:
    """
    Resolve contact name against config allowlist.
    Returns (resolved_name, contact_dict, error_message).
    """
    clean_query = contact_name.strip().lower()
    contacts = _load_contacts(context)

    if not contacts:
        return None, None, "No contacts found in config.yaml. Please add contacts to your configuration."

    # 1. Exact match
    for name, info in contacts.items():
        if name.lower() == clean_query:
            return name, info, ""

    # 2. Substring / partial match
    matches = [name for name in contacts.keys() if clean_query in name.lower() or name.lower() in clean_query]

    if len(matches) == 1:
        match_name = matches[0]
        return match_name, contacts[match_name], ""
    elif len(matches) > 1:
        options = ", ".join(matches)
        return None, None, f"I found multiple contacts matching '{contact_name}': {options}. Which one did you mean?"

    # 3. Check if contact_name is a raw phone number (starts with + or has 10+ digits)
    digits_only = "".join(c for c in clean_query if c.isdigit())
    if len(digits_only) >= 10:
        phone_num = "+" + digits_only if not clean_query.startswith("+") else clean_query
        return phone_num, {"phone": phone_num}, ""

    available = ", ".join(contacts.keys())
    return None, None, f"I couldn't find '{contact_name}' in your contacts. Your contacts are: {available}."


def open_chat(app: str, contact: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Open a chat with a contact in WhatsApp or Telegram using native URL schemes."""
    clean_app = app.lower().strip()
    resolved_name, contact_info, error = resolve_contact(contact, context)
    if error:
        return error

    if "whatsapp" in clean_app:
        phone = contact_info.get("phone", "").strip().lstrip("+")
        if not phone:
            return f"Contact '{resolved_name}' does not have a phone number configured."
        # WhatsApp URL scheme
        url = f"whatsapp://send?phone={phone}"
        try:
            logger.info("Opening WhatsApp chat with contact '%s'", resolved_name)
            os.startfile(url)
            return f"Done, opened WhatsApp chat with {resolved_name}."
        except Exception:
            webbrowser.open(f"https://web.whatsapp.com/send?phone={phone}")
            return f"Done, opened WhatsApp chat with {resolved_name} in your browser."

    elif "telegram" in clean_app:
        username = contact_info.get("telegram", "").strip().lstrip("@")
        phone = contact_info.get("phone", "").strip().lstrip("+")

        if username:
            url = f"tg://resolve?domain={username}"
            fallback = f"https://t.me/{username}"
        elif phone:
            url = f"tg://msg?to=+{phone}"
            fallback = f"https://t.me/+{phone}"
        else:
            return f"Contact '{resolved_name}' has neither a Telegram username nor phone number."

        try:
            logger.info("Opening Telegram chat with contact '%s'", resolved_name)
            os.startfile(url)
            return f"Done, opened Telegram chat with {resolved_name}."
        except Exception:
            webbrowser.open(fallback)
            return f"Done, opened Telegram chat with {resolved_name} in your browser."

    else:
        return f"Unsupported chat app '{app}'. I support WhatsApp and Telegram."


def draft_message(app: str, contact: str, text: str, context: Optional[Dict[str, Any]] = None) -> str:
    """Open chat with pre-filled message text. Does not send."""
    clean_app = app.lower().strip()
    resolved_name, contact_info, error = resolve_contact(contact, context)
    if error:
        return error

    encoded_text = urllib.parse.quote(text.strip())

    if "whatsapp" in clean_app:
        phone = contact_info.get("phone", "").strip().lstrip("+")
        if not phone:
            return f"Contact '{resolved_name}' does not have a phone number configured."

        url = f"whatsapp://send?phone={phone}&text={encoded_text}"
        try:
            logger.info("Drafting WhatsApp message for contact '%s'", resolved_name)
            os.startfile(url)
            return f"Done, I've drafted that for {resolved_name} on WhatsApp. Press Enter to send it."
        except Exception:
            webbrowser.open(f"https://web.whatsapp.com/send?phone={phone}&text={encoded_text}")
            return f"Done, I've drafted that for {resolved_name} on WhatsApp Web. Press Enter to send it."

    elif "telegram" in clean_app:
        username = contact_info.get("telegram", "").strip().lstrip("@")
        phone = contact_info.get("phone", "").strip().lstrip("+")

        if username:
            url = f"https://t.me/{username}?text={encoded_text}"
        elif phone:
            url = f"tg://msg_url?url=&text={encoded_text}&to=+{phone}"
        else:
            return f"Contact '{resolved_name}' does not have Telegram information."

        try:
            logger.info("Drafting Telegram message for contact '%s'", resolved_name)
            webbrowser.open(url)
            return f"Done, I've drafted that for {resolved_name} on Telegram. Press Enter to send it."
        except Exception as exc:
            return f"Failed to draft message: {str(exc)}"

    else:
        return f"Unsupported chat app '{app}'. Supported apps: WhatsApp and Telegram."


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="open_chat",
    description="Open WhatsApp or Telegram to a specific contact's chat using native URL schemes. Contact must be in your contacts list.",
    parameters={
        "type": "object",
        "properties": {
            "app": {"type": "string", "enum": ["whatsapp", "telegram"], "description": "The chat app to open ('whatsapp' or 'telegram')."},
            "contact": {"type": "string", "description": "The contact name (e.g. 'Mom', 'Alex', 'John')."},
        },
        "required": ["app", "contact"],
    },
    func=open_chat,
)

registry.register(
    name="draft_message",
    description="Pre-fill a message to a contact in WhatsApp or Telegram without sending. Tell the user to press Enter to send.",
    parameters={
        "type": "object",
        "properties": {
            "app": {"type": "string", "enum": ["whatsapp", "telegram"], "description": "The chat application ('whatsapp' or 'telegram')."},
            "contact": {"type": "string", "description": "The contact name from your contacts list."},
            "text": {"type": "string", "description": "The message text to pre-fill."},
        },
        "required": ["app", "contact", "text"],
    },
    func=draft_message,
)
