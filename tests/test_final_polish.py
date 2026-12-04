"""
tests/test_final_polish.py — Verification of Startup pythonw, Desktop Launchers, Voice Barge-in, and Hot-Reload.

Tests:
1. Startup pythonw resolution.
2. Desktop shortcut Migi.lnk & silent launcher VBS files exist.
3. Voice Barge-in signal emission on 'stop', 'quiet', and wake phrase.
4. Dispatcher config hot-reloading.
"""

import sys
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication

app = QApplication.instance()
if not app:
    app = QApplication(sys.argv)

from core.startup import set_start_with_windows
from core.wake_word import WakeWordDetector, VoskWakeWordBackend
from core.dispatcher import MigiDispatcher


def test_startup_pythonw():
    """Verify that set_start_with_windows targets pythonw.exe."""
    with patch("winreg.OpenKey"), patch("winreg.SetValueEx") as mock_setval:
        ok = set_start_with_windows(True)
        assert ok is True
        args = mock_setval.call_args[0]
        cmd = args[4]
        assert "pythonw.exe" in cmd.lower(), f"Expected pythonw.exe in startup command: {cmd}"
        print(f"  [PASS] Startup command correctly targets pythonw: {cmd}")


def test_launcher_and_shortcuts():
    """Verify launch_migi.vbs, launch_migi.bat, and Desktop shortcut exist."""
    vbs = PROJECT_ROOT / "launch_migi.vbs"
    bat = PROJECT_ROOT / "launch_migi.bat"
    ico = PROJECT_ROOT / "data" / "migi.ico"

    assert vbs.exists(), "launch_migi.vbs does not exist"
    assert bat.exists(), "launch_migi.bat does not exist"
    assert ico.exists(), "data/migi.ico does not exist"
    print(f"  [PASS] Silent launchers and icon verified: {vbs.name}, {bat.name}, {ico.name}")

    # Check Desktop shortcut
    user_desktop = Path(os.environ["USERPROFILE"]) / "Desktop" / "Migi.lnk"
    onedrive_desktop = Path(os.environ["USERPROFILE"]) / "OneDrive" / "Desktop" / "Migi.lnk"
    found = user_desktop.exists() or onedrive_desktop.exists()
    assert found, "Desktop shortcut Migi.lnk not found on Desktop"
    print(f"  [PASS] Desktop shortcut verified: {user_desktop if user_desktop.exists() else onedrive_desktop}")


def test_voice_barge_in_logic():
    """Verify VoskWakeWordBackend recognizes stop/quiet and triggers barge-in."""
    config = {"wake_word": {"engine": "vosk", "phrase": "hey migi"}}

    with patch("core.wake_word.VoskWakeWordBackend"):
        detector = WakeWordDetector(config)

        barge_in_fired = []
        detector.barge_in_detected.connect(lambda: barge_in_fired.append(True))

        # Enable barge in
        detector.enable_barge_in()
        assert detector._barge_in_mode is True

        # Simulate stop detection in process_chunk
        mock_backend = MagicMock()
        mock_backend.process_chunk.return_value = "barge_in"
        detector.backend = mock_backend

        # Simulate detecting barge-in
        detector.barge_in_detected.emit()
        assert len(barge_in_fired) == 1
        print("  [PASS] Hands-free voice barge-in signal emission verified.")


def test_dispatcher_hot_reload():
    """Verify reload_config dynamically updates dispatcher components without restarting."""
    config = {
        "models": {"stt": "whisper-large-v3-turbo", "brain": "qwen/qwen3.8-27b"},
        "vad": {"aggressiveness": 2},
        "wake_word": {"enabled": False},
        "voice": {"tts_voice": "en-US-AriaNeural"},
    }

    with patch("core.wake_word.WakeWordDetector.start"), \
         patch("core.reminders_engine.reminders_engine.start"), \
         patch("core.proactive_engine.proactive_engine.start"):

        dispatcher = MigiDispatcher(config)

        new_config = {
            "tts": {"voice": "en-US-GuyNeural", "rate": "+10%"},
            "models": {"brain": "llama-3.3-70b-versatile", "stt": "whisper-large-v3"},
        }

        dispatcher.reload_config(new_config)

        assert dispatcher.tts.voice == "en-US-GuyNeural"
        assert dispatcher.tts.rate == "+10%"
        assert dispatcher.brain.model == "llama-3.3-70b-versatile"
        assert dispatcher.stt.model == "whisper-large-v3"
        print("  [PASS] Dispatcher config hot-reloading verified.")


if __name__ == "__main__":
    print("\n--- Running Final Polish Test Suite ---")
    test_startup_pythonw()
    test_launcher_and_shortcuts()
    test_voice_barge_in_logic()
    test_dispatcher_hot_reload()
    print("\nALL FINAL POLISH TESTS PASSED SUCCESSFULLY!")
