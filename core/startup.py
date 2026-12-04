"""
startup.py — Windows startup registry integration and startup health checks.

Features:
- Toggle 'Start with Windows' via HKCU Run registry key (no admin privileges needed).
- Pre-flight diagnostic checks (mic availability, Groq key presence, Vosk model presence).
"""

import sys
import os
import winreg
import logging
from pathlib import Path
from typing import Tuple, List, Optional
import sounddevice as sd

from core.paths import is_frozen, get_vosk_model_path
from core.credentials import get_groq_api_key

logger = logging.getLogger("migi.startup")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "Migi"


def is_start_with_windows_enabled() -> bool:
    """Check if Migi is registered in HKCU\\...\\Run."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except Exception as exc:
        logger.debug("Could not read HKCU Run key: %s", exc)
        return False


def set_start_with_windows(enable: bool) -> bool:
    """Add or remove Migi from HKCU\\...\\Run."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                if is_frozen():
                    cmd = f'"{sys.executable}"'
                else:
                    python_exe = sys.executable
                    # Prefer pythonw.exe so Windows startup runs completely silently without a console window
                    pythonw = Path(python_exe).parent / "pythonw.exe"
                    if pythonw.exists():
                        python_exe = str(pythonw)
                    main_py = Path(__file__).resolve().parent.parent / "main.py"
                    cmd = f'"{python_exe}" "{main_py}"'
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
                logger.info("Enabled 'Start with Windows': %s", cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                    logger.info("Disabled 'Start with Windows'.")
                except FileNotFoundError:
                    pass
        return True
    except Exception as exc:
        logger.error("Failed to update Windows startup registry key: %s", exc)
        return False


def check_microphone_available() -> Tuple[bool, str]:
    """Check if an audio input device is available."""
    try:
        devices = sd.query_devices()
        input_devs = [d for d in devices if d.get("max_input_channels", 0) > 0]
        if not input_devs:
            return False, "No microphone input device detected. Please plug in a microphone."
        return True, "Microphone detected."
    except Exception as exc:
        return False, f"Could not query audio devices: {str(exc)}"


def check_startup_health(config: dict) -> List[str]:
    """
    Run diagnostic checks.
    Returns list of warning/error messages to display to the user.
    """
    issues = []

    # 1. Microphone check
    mic_ok, mic_msg = check_microphone_available()
    if not mic_ok:
        issues.append(mic_msg)

    # 2. API Key check (optional in offline mode)
    key = get_groq_api_key()
    if not key:
        logger.info("GROQ_API_KEY is not configured. Migi will operate in local offline mode.")

    # 3. Offline wake word model check
    backend = config.get("wake_word", {}).get("backend", "vosk").lower()
    if backend == "vosk":
        model_path = get_vosk_model_path(config.get("paths", {}).get("vosk_model", "data/vosk-model-small-en-us-0.15"))
        if not model_path.exists():
            issues.append(f"Offline wake word model not found at {model_path}. You can still use push-to-talk.")

    return issues
