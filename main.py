"""
main.py — MIGI Personal Voice AI Assistant (Phase 7).

Integrates:
- Single-instance guard (Windows named mutex)
- Dynamic paths (%APPDATA%/Migi when packaged, repo root in dev)
- Rotating log handler (1 MB x 3 backups, never logs API keys)
- Startup pre-flight health checks (mic, API key, Vosk model) with voice + bubble alerts
- Floating icon UI with animated states (idle, listening, thinking, speaking, muted)
- Offline local wake-word detection ("Hey Migi") via Vosk
- WebRTC VAD auto-stop listening
- Push-to-talk via left-click or global hotkey (configurable, default Ctrl+Alt+M)
- Groq Whisper STT + Groq Chat LLM with streaming sentence generation
- Edge-TTS with pygame-ce playback
- SQLite tasks, schedule, reminders, notes, and conversation memory
- Settings window (voice, rate, hotkey, models, contacts, memory, API key, start with Windows)
"""

import sys
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading

import yaml
import keyboard
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer

from core.paths import get_config_path, get_log_path, ensure_data_dirs
from core.single_instance import SingleInstanceGuard
from core.startup import check_startup_health
from ui.floating_icon import FloatingIcon
from ui.tray import SystemTray
from ui.reminder_popup import ReminderPopup
from ui.lists_window import ListsWindow
from ui.settings_window import SettingsWindow
from core.dispatcher import MigiDispatcher


# ── Configuration & Logging ──────────────────────────────────────────────────

def load_config() -> dict:
    """Read active config.yaml (resolves to %APPDATA%/Migi when frozen)."""
    ensure_data_dirs()
    cfg_path = get_config_path()
    if not cfg_path.exists():
        # Fallback to local default config if available
        local_cfg = Path(__file__).resolve().parent / "config.yaml"
        if local_cfg.exists():
            cfg_path = local_cfg
    with open(cfg_path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def setup_logging() -> None:
    """Configure rotating file handler (1 MB x 3 files) + console logging."""
    ensure_data_dirs()
    log_file = get_log_path()

    root = logging.getLogger()
    root.setLevel(logging.INFO)

    for h in list(root.handlers):
        root.removeHandler(h)

    # Rotating file handler: 1 MB, max 3 backups
    rf_handler = RotatingFileHandler(
        str(log_file),
        maxBytes=1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    rf_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(rf_handler)

    # Console handler
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
    root.addHandler(console)


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    # 1. Single-Instance Check
    guard = SingleInstanceGuard()
    if guard.is_already_running():
        # Check if GUI is already available to show alert
        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.information(
            None,
            "Migi is Already Running",
            "Migi is already running! Check your desktop or the system tray.",
        )
        sys.exit(0)

    # 2. Config & Logging Initialization
    config = load_config()
    setup_logging()
    logger = logging.getLogger("migi")
    logger.info("Starting Migi Voice AI Assistant (Phase 7)...")

    # 3. Qt Application
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # 4. Create UI Widgets
    icon = FloatingIcon(config)

    # 5. Initialize Core Dispatcher
    dispatcher = MigiDispatcher(config)

    # 6. System Tray with dispatcher controls
    tray = SystemTray(icon, dispatcher, app)

    # ── Connect Core Signals ──────────────────────────────────────────────────
    dispatcher.state_changed.connect(icon.set_state)
    dispatcher.bubble_requested.connect(icon.show_bubble)
    dispatcher.confirmation_requested.connect(icon.show_confirmation)
    dispatcher.mute_state_changed.connect(icon.set_muted)
    dispatcher.audio_level_changed.connect(icon.set_audio_level)

    # ── Generative UI Cards Connection ────────────────────────────────────────
    def _on_show_card(card_type: str, data: dict, text: str, duration: int):
        from ui.cards import TaskCardWidget, ConflictCardWidget, NoteCardWidget
        card = None
        if card_type == "task":
            card = TaskCardWidget(
                task_id=data.get("task_id", 0),
                title=data.get("title", ""),
                priority=data.get("priority", "normal"),
                due_at=data.get("due_at"),
            )
            card.task_completed.connect(
                lambda tid: dispatcher.execute_quick_action("complete_task", {"task_id_or_title": str(tid)})
            )
        elif card_type == "conflict":
            card = ConflictCardWidget(
                new_event_title=data.get("title", ""),
                conflict_text=data.get("conflict", ""),
            )
        elif card_type == "note":
            card = NoteCardWidget(
                title=data.get("title", ""),
                content=data.get("content", ""),
            )
        if card:
            icon.show_card(card, text, duration)

    dispatcher.card_requested.connect(_on_show_card)

    # UI interactions -> Dispatcher actions
    icon.clicked.connect(dispatcher.trigger_listen)
    icon.mute_toggled.connect(dispatcher.toggle_wake_mute)
    icon.clear_history_requested.connect(dispatcher.clear_memory)

    # ── Reminders Popup Notifications ────────────────────────────────────────
    active_popups = []

    def _show_reminder_popup(rem: dict, is_missed: bool):
        def _on_action(action: str, rem_id: int):
            if action in ("done", "dismiss"):
                dispatcher.reminders_engine.dismiss_reminder(rem_id)
            elif action == "snooze":
                dispatcher.reminders_engine.snooze_reminder(rem_id, 10)

        popup = ReminderPopup(rem, is_missed=is_missed, on_action=_on_action)
        active_popups.append(popup)
        popup.show()

    dispatcher.reminder_alert_triggered.connect(_show_reminder_popup)

    # ── Tasks & Notes Workspace Window ───────────────────────────────────────
    lists_window = None

    def _open_lists_window(tab_index: int):
        nonlocal lists_window
        if lists_window is None or not lists_window.isVisible():
            lists_window = ListsWindow(initial_tab=tab_index)
            lists_window.show()
        else:
            lists_window.tabs.setCurrentIndex(tab_index)
            lists_window.refresh_data()
            lists_window.raise_()
            lists_window.activateWindow()

    icon.show_tasks_requested.connect(lambda: _open_lists_window(0))
    icon.show_notes_requested.connect(lambda: _open_lists_window(1))

    # ── Settings Window ──────────────────────────────────────────────────────
    settings_window = None

    def _open_settings_window():
        nonlocal settings_window
        if settings_window is None or not settings_window.isVisible():
            settings_window = SettingsWindow(config, dispatcher=dispatcher)
            settings_window.show()
        else:
            settings_window.raise_()
            settings_window.activateWindow()

    icon.settings_requested.connect(_open_settings_window)

    # ── Global Hotkey Registration ───────────────────────────────────────────
    hotkey_str = config.get("hotkey", {}).get("push_to_talk", "ctrl+alt+m")
    try:
        keyboard.add_hotkey(
            hotkey_str,
            lambda: QTimer.singleShot(0, dispatcher.trigger_listen),
        )
        logger.info("Registered global push-to-talk hotkey: %s", hotkey_str)
    except Exception as exc:
        logger.warning("Could not register hotkey '%s': %s", hotkey_str, exc)

    # ── Cleanup on exit ──────────────────────────────────────────────────────
    def _cleanup():
        logger.info("Shutting down Migi...")
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        guard.release()
        dispatcher.shutdown()

    app.aboutToQuit.connect(_cleanup)

    icon.bring_to_front()

    # ── Pre-flight Diagnostic Checks & Friendly Greeting ─────────────────────
    startup_issues = check_startup_health(config)
    if startup_issues:
        first_issue = startup_issues[0]
        logger.warning("Startup diagnostic warning: %s", first_issue)
        icon.show_bubble(first_issue, duration_ms=8000)
        # Speak the diagnostic message in background
        threading.Thread(
            target=dispatcher.tts.speak_sentence,
            args=(first_issue,),
            daemon=True,
        ).start()
    else:
        wake_phrase = config.get("wake_word", {}).get("phrase", "Hey Migi").title()
        icon.show_bubble(f"Hi! Say '{wake_phrase}' or press Ctrl+Alt+M to talk.", duration_ms=6000)

    logger.info("Migi is running. Say 'Hey Migi', click icon, or press %s to talk.", hotkey_str)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
