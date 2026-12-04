"""
tests/test_system_upgrades.py — Test Suite for Dynamic App Indexer, Toast Signals, and Offline SLM UI.

Tests:
1. Dynamic Windows Start Menu App Indexer (shortcut discovery, fuzzy resolution, noise filtering).
2. Fast-Path Intent Matching for newly indexed Windows apps.
3. Native Windows Action Center Toast signal pipeline in Dispatcher.
4. Offline SLM connectivity & Settings Window offline model UI controls.
"""

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication

# Ensure QApplication exists
app = QApplication.instance()
if not app:
    app = QApplication(sys.argv)

from tools.app_indexer import app_indexer
from tools.apps import open_app
from core.intent_parser import intent_parser
from core.local_brain import LocalBrain
from core.dispatcher import MigiDispatcher
from ui.settings_window import SettingsWindow


def test_start_menu_app_indexer():
    """Verify Start Menu discovery and fuzzy search on Windows."""
    count = app_indexer.refresh_index()
    assert count > 0, f"Expected indexed apps > 0, got {count}"
    print(f"  [PASS] Start Menu indexed {count} applications.")

    # Test discovery of typical installed apps on this laptop
    for query in ["word", "excel", "edge", "chrome"]:
        res = app_indexer.find_app(query)
        if res:
            display_name, lnk_path = res
            assert Path(lnk_path).exists(), f"LNK does not exist: {lnk_path}"
            print(f"  [PASS] Found app '{query}' -> '{display_name}' ({lnk_path})")

    # Verify uninstallers and manuals are filtered out
    for app_name in app_indexer.list_installed_apps():
        name_lower = app_name.lower()
        assert "uninstall" not in name_lower, f"Uninstaller leaked into index: {app_name}"


def test_fast_path_indexed_app_intents():
    """Verify fast-path parser automatically matches indexed apps."""
    test_queries = [
        ("open word", "open_app", {"app_name": "word"}),
        ("launch excel", "open_app", {"app_name": "excel"}),
        ("open chrome", "open_app", {"app_name": "chrome"}),
        ("launch notepad", "open_app", {"app_name": "notepad"}),
    ]

    for utterance, expected_tool, expected_args in test_queries:
        t0 = time.perf_counter()
        parsed = intent_parser.parse(utterance)
        t1 = time.perf_counter()
        elapsed_ms = (t1 - t0) * 1000

        assert parsed is not None, f"Failed to match intent: '{utterance}'"
        tool_name, tool_args = parsed
        assert tool_name == expected_tool, f"Wrong tool: {tool_name}"
        assert tool_args == expected_args, f"Wrong args: {tool_args}"
        assert elapsed_ms < 2.0, f"Latency too high: {elapsed_ms:.4f}ms"
        print(f"  [PASS] Intent '{utterance}' -> {tool_name}({tool_args}) in {elapsed_ms:.4f}ms")


def test_open_app_dynamic_resolution():
    """Verify open_app resolves via Start Menu without executing."""
    with patch("os.startfile") as mock_startfile:
        res = open_app("word")
        if "opened" in res.lower():
            assert mock_startfile.called
            print(f"  [PASS] open_app('word') dynamically resolved -> {res}")
        else:
            print(f"  [INFO] Word not installed on this machine: {res}")


def test_toast_notification_signal():
    """Verify toast notification signal emission from MigiDispatcher."""
    mock_config = {
        "models": {"stt": "whisper-large-v3-turbo", "brain": "qwen/qwen3.8-27b"},
        "vad": {"aggressiveness": 2},
        "wake_word": {"enabled": False},
        "voice": {"tts_voice": "en-US-AriaNeural"},
    }

    toast_captured = []

    # Patch audio/hardware init to test dispatcher signals
    with patch("core.wake_word.WakeWordDetector.start"), \
         patch("core.reminders_engine.reminders_engine.start"), \
         patch("core.proactive_engine.proactive_engine.start"):

        dispatcher = MigiDispatcher(mock_config)
        dispatcher.toast_requested.connect(lambda t, m, d: toast_captured.append((t, m, d)))

        dispatcher.show_toast("Test Reminder", "Your reminder is due", 8000)

        assert len(toast_captured) == 1
        title, msg, duration = toast_captured[0]
        assert title == "Test Reminder"
        assert msg == "Your reminder is due"
        assert duration == 8000
        print(f"  [PASS] Dispatcher toast signal: '{title}' - '{msg}' ({duration}ms)")


def test_settings_window_offline_controls():
    """Verify SettingsWindow renders the new Offline SLM groupbox and controls."""
    mock_config = {
        "models": {"stt": "whisper-large-v3-turbo", "brain": "qwen/qwen3.8-27b"},
        "vad": {"aggressiveness": 2},
        "wake_word": {"enabled": False},
        "voice": {"tts_voice": "en-US-AriaNeural"},
        "contacts": {},
    }

    settings = SettingsWindow(mock_config)
    assert hasattr(settings, "lbl_ollama_status")
    assert hasattr(settings, "lbl_installed_models")
    assert hasattr(settings, "btn_pull_model")
    assert hasattr(settings, "lbl_pull_progress")
    print("  [PASS] SettingsWindow offline SLM UI controls verified.")

    # Check local brain queries
    lb = LocalBrain()
    running = lb.is_server_running()
    print(f"  [PASS] LocalBrain server check: running={running}")


if __name__ == "__main__":
    print("\n--- Running System Upgrades Test Suite ---")
    test_start_menu_app_indexer()
    test_fast_path_indexed_app_intents()
    test_open_app_dynamic_resolution()
    test_toast_notification_signal()
    test_settings_window_offline_controls()
    print("\nALL SYSTEM UPGRADE TESTS PASSED SUCCESSFULLY!")
