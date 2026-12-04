"""
paths.py — Centralized path resolution for development and frozen (packaged) execution.

Rules:
- When running in development: uses project repository root (d:/Migi).
- When running frozen (PyInstaller bundle):
    - Writable user data (config.yaml, data/migi.db, data/migi.log, .env) is stored in %APPDATA%/Migi.
    - Read-only assets (Vosk model, chime.wav, icons) are bundled in sys._MEIPASS.
"""

import sys
import os
import shutil
import logging
from pathlib import Path

logger = logging.getLogger("migi.paths")


def is_frozen() -> bool:
    """Return True if running inside a PyInstaller frozen bundle."""
    return getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")


def get_bundle_dir() -> Path:
    """Return directory containing read-only bundled application files."""
    if is_frozen():
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_app_data_dir() -> Path:
    """
    Return writable application data directory.
    In frozen mode: %APPDATA%/Migi.
    In dev mode: project root directory.
    """
    if is_frozen():
        appdata = os.environ.get("APPDATA")
        if appdata:
            base = Path(appdata) / "Migi"
        else:
            base = Path.home() / "AppData" / "Roaming" / "Migi"
        base.mkdir(parents=True, exist_ok=True)
        return base
    return Path(__file__).resolve().parent.parent


def get_config_path() -> Path:
    """Return path to active config.yaml. In frozen mode, initialize from bundle if missing."""
    if is_frozen():
        target = get_app_data_dir() / "config.yaml"
        if not target.exists():
            bundle_cfg = get_bundle_dir() / "config.yaml"
            if bundle_cfg.exists():
                try:
                    shutil.copy2(bundle_cfg, target)
                    logger.info("Initialized default config.yaml in %s", target)
                except Exception as exc:
                    logger.error("Failed to copy default config.yaml: %s", exc)
        return target
    return get_app_data_dir() / "config.yaml"


def get_database_path() -> Path:
    """Return path to SQLite database (data/migi.db)."""
    db_path = get_app_data_dir() / "data" / "migi.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


def get_log_path() -> Path:
    """Return path to rotating log file (data/migi.log)."""
    log_path = get_app_data_dir() / "data" / "migi.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    return log_path


def get_env_path() -> Path:
    """Return path to .env file."""
    return get_app_data_dir() / ".env"


def get_chime_path() -> Path:
    """Return path to chime.wav sound file."""
    # Check writable app data first, then bundle
    appdata_chime = get_app_data_dir() / "data" / "chime.wav"
    if appdata_chime.exists():
        return appdata_chime
    bundle_chime = get_bundle_dir() / "data" / "chime.wav"
    return bundle_chime


def get_vosk_model_path(configured_path: str = "data/vosk-model-small-en-us-0.15") -> Path:
    """Return path to offline Vosk model folder."""
    # 1. Direct path check
    direct = Path(configured_path)
    if direct.is_absolute() and direct.exists():
        return direct

    # 2. Check in app data
    appdata_model = get_app_data_dir() / configured_path
    if appdata_model.exists():
        return appdata_model

    # 3. Check in bundle dir
    bundle_model = get_bundle_dir() / configured_path
    if bundle_model.exists():
        return bundle_model

    # Default fallback
    return get_bundle_dir() / configured_path


def ensure_data_dirs() -> None:
    """Ensure data/ and app data directories exist."""
    data_dir = get_app_data_dir() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
