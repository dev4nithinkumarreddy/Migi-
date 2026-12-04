"""
credentials.py — Secure credential storage using Windows Credential Manager (keyring) and .env fallback.
Rules:
- Never log the API key.
- Masked display only in UI.
- Test connection helper to verify connectivity before saving.
"""

import os
import re
import logging
from typing import Optional, Tuple
from pathlib import Path
from dotenv import load_dotenv, set_key

from core.paths import get_env_path

logger = logging.getLogger("migi.credentials")

KEYRING_SERVICE = "MigiVoiceAssistant"
KEYRING_USERNAME = "groq_api_key"


def get_groq_api_key() -> str:
    """
    Retrieve GROQ_API_KEY securely.
    Checks keyring first, then environment and .env file.
    """
    # 1. Try Windows Credential Manager (keyring)
    try:
        import keyring
        key = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
        if key and key.strip():
            return key.strip()
    except Exception as exc:
        logger.debug("Keyring retrieval skipped or failed: %s", exc)

    # 2. Check process environment
    env_key = os.environ.get("GROQ_API_KEY")
    if env_key and env_key.strip():
        return env_key.strip()

    # 3. Check .env file
    env_file = get_env_path()
    if env_file.exists():
        try:
            load_dotenv(env_file, override=False)
            loaded_key = os.environ.get("GROQ_API_KEY")
            if loaded_key and loaded_key.strip():
                return loaded_key.strip()
        except Exception:
            pass

    return ""


def set_groq_api_key(api_key: str) -> bool:
    """
    Save GROQ_API_KEY to Windows Credential Manager and .env file.
    Never logs the key content.
    """
    clean_key = api_key.strip()
    if not clean_key:
        return False

    success = False

    # 1. Save to Windows Credential Manager
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, clean_key)
        success = True
        logger.info("Saved Groq API key to Windows Credential Manager.")
    except Exception as exc:
        logger.warning("Could not save to keyring: %s", exc)

    # 2. Save to .env file
    try:
        env_file = get_env_path()
        env_file.parent.mkdir(parents=True, exist_ok=True)
        if not env_file.exists():
            env_file.write_text(f"GROQ_API_KEY={clean_key}\n", encoding="utf-8")
        else:
            set_key(str(env_file), "GROQ_API_KEY", clean_key)
        os.environ["GROQ_API_KEY"] = clean_key
        success = True
        logger.info("Saved Groq API key to %s", env_file)
    except Exception as exc:
        logger.warning("Could not write to .env file: %s", exc)

    return success


def test_groq_connection(api_key: str) -> Tuple[bool, str]:
    """
    Test connectivity to Groq API with provided key.
    Returns (success: bool, message: str).
    """
    clean_key = api_key.strip()
    if not clean_key:
        return False, "API key cannot be empty."

    try:
        from groq import Groq
        client = Groq(api_key=clean_key, timeout=10.0)
        models_page = client.models.list()
        count = len(models_page.data) if hasattr(models_page, "data") else 0
        return True, f"Connection successful! Access verified ({count} models available)."
    except Exception as exc:
        err_msg = str(exc)
        if "401" in err_msg or "invalid_api_key" in err_msg.lower():
            return False, "Authentication failed: Invalid API key."
        elif "connection" in err_msg.lower():
            return False, "Network error: Could not reach Groq servers."
        return False, f"Connection error: {err_msg[:80]}"
