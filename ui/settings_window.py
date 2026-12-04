"""
settings_window.py — Modern Settings UI window for Migi.

Configures:
- General & Startup: Start with Windows toggle, Hotkey, Sandbox folder, Memory persistence & Clear History.
- Voice & Wake Word: Wake word toggle, sensitivity slider, edge-tts voice dropdown, speaking rate, Test Voice button.
- AI Models & API Key: Groq API key field (masked, test connection button), STT and Brain model selection.
- Contacts: Allowlisted contacts management (Add, Edit, Remove).

Applies changes dynamically without restarting where possible.
"""

import os
import yaml
import logging
import threading
from pathlib import Path
from typing import Optional, Dict, Any

from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QLineEdit, QComboBox, QCheckBox, QSlider, QTableWidget,
    QTableWidgetItem, QHeaderView, QFormLayout, QGroupBox, QMessageBox,
    QFileDialog
)
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QFont

from core.paths import get_config_path
from core.credentials import get_groq_api_key, set_groq_api_key, test_groq_connection
from core.startup import is_start_with_windows_enabled, set_start_with_windows
from core.tts import TextToSpeech, play_audio

logger = logging.getLogger("migi.settings_window")

AVAILABLE_VOICES = [
    ("en-US-AriaNeural (US Female - Warm)", "en-US-AriaNeural"),
    ("en-US-GuyNeural (US Male - Friendly)", "en-US-GuyNeural"),
    ("en-US-JennyNeural (US Female - Natural)", "en-US-JennyNeural"),
    ("en-GB-SoniaNeural (UK Female - Clear)", "en-GB-SoniaNeural"),
    ("en-GB-RyanNeural (UK Male - Natural)", "en-GB-RyanNeural"),
    ("en-AU-NatashaNeural (AU Female - Warm)", "en-AU-NatashaNeural"),
    ("en-IN-NeerjaNeural (India Female - Warm)", "en-IN-NeerjaNeural"),
]

STT_MODELS = [
    "whisper-large-v3-turbo",
    "whisper-large-v3",
]

BRAIN_MODELS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]


class ContactEditDialog(QDialog):
    """Sub-dialog to add or edit a contact."""

    def __init__(self, name: str = "", phone: str = "", telegram: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Contact Details")
        self.resize(340, 200)
        self.setStyleSheet("""
            QDialog { background-color: #1e1e2e; color: #cdd6f4; }
            QLabel { color: #cdd6f4; font-size: 12px; }
            QLineEdit {
                background: #313244; color: #cdd6f4; border: 1px solid #45475a;
                border-radius: 6px; padding: 6px 10px; font-size: 12px;
            }
            QPushButton {
                background: #89b4fa; color: #11111b; font-weight: bold;
                border-radius: 6px; padding: 7px 14px;
            }
            QPushButton:hover { background: #b4befe; }
        """)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_input = QLineEdit(name)
        self.phone_input = QLineEdit(phone)
        self.phone_input.setPlaceholderText("+1234567890")
        self.tg_input = QLineEdit(telegram)
        self.tg_input.setPlaceholderText("username (without @)")

        form.addRow("Name:", self.name_input)
        form.addRow("Phone:", self.phone_input)
        form.addRow("Telegram:", self.tg_input)
        layout.addLayout(form)

        btn_box = QHBoxLayout()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.setStyleSheet("background: #45475a; color: #cdd6f4;")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Save")
        btn_save.clicked.connect(self.validate_and_accept)
        btn_box.addWidget(btn_cancel)
        btn_box.addWidget(btn_save)
        layout.addLayout(btn_box)

    def validate_and_accept(self):
        name = self.name_input.text().strip()
        phone = self.phone_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Invalid Name", "Please enter a contact name.")
            return
        if not phone:
            QMessageBox.warning(self, "Invalid Phone", "Please enter a phone number with country code (e.g. +1234567890).")
            return
        self.accept()

    def get_data(self):
        return {
            "name": self.name_input.text().strip(),
            "phone": self.phone_input.text().strip(),
            "telegram": self.tg_input.text().strip().lstrip("@"),
        }


class SettingsWindow(QDialog):
    """Central configuration window for Migi."""

    settings_applied = Signal(dict)

    def __init__(self, config: dict, dispatcher=None, parent=None):
        super().__init__(parent)
        self.config = dict(config)
        self.dispatcher = dispatcher
        self.setWindowTitle("Migi — Settings")
        self.resize(580, 620)
        self.setStyleSheet("""
            QDialog {
                background-color: #1e1e2e;
                color: #cdd6f4;
            }
            QTabWidget::pane {
                border: 1px solid #313244;
                border-radius: 8px;
                background-color: #181825;
            }
            QTabBar::tab {
                background: #181825;
                color: #a6adc8;
                padding: 8px 18px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-weight: bold;
            }
            QTabBar::tab:selected {
                background: #313244;
                color: #89b4fa;
            }
            QLineEdit, QComboBox {
                background: #313244;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 12px;
            }
            QGroupBox {
                border: 1px solid #313244;
                border-radius: 6px;
                margin-top: 14px;
                font-weight: bold;
                color: #89b4fa;
                padding-top: 12px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
            QCheckBox {
                color: #cdd6f4;
                font-size: 12px;
                spacing: 8px;
            }
            QPushButton {
                background: #313244;
                color: #cdd6f4;
                border: 1px solid #45475a;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #45475a;
                color: #89b4fa;
            }
            QPushButton#primaryBtn {
                background: #89b4fa;
                color: #11111b;
                font-weight: bold;
                border: none;
            }
            QPushButton#primaryBtn:hover {
                background: #b4befe;
            }
            QTableWidget {
                background-color: #181825;
                color: #cdd6f4;
                gridline-color: #313244;
                border: 1px solid #313244;
                border-radius: 6px;
            }
            QHeaderView::section {
                background-color: #313244;
                color: #a6adc8;
                font-weight: bold;
                padding: 4px;
                border: none;
            }
        """)

        self._init_ui()
        self._load_values()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        # Header
        title = QLabel("Migi Settings")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))
        title.setStyleSheet("color: #89b4fa;")
        main_layout.addWidget(title)

        # Tabs
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        self._build_general_tab()
        self._build_voice_tab()
        self._build_models_tab()
        self._build_contacts_tab()

        # Bottom Action Bar
        bottom_box = QHBoxLayout()
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #a6e3a1; font-weight: bold; font-size: 12px;")
        bottom_box.addWidget(self.status_lbl)
        bottom_box.addStretch()

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        btn_save = QPushButton("Save Changes")
        btn_save.setObjectName("primaryBtn")
        btn_save.clicked.connect(self._save_changes)

        bottom_box.addWidget(btn_close)
        bottom_box.addWidget(btn_save)
        main_layout.addLayout(bottom_box)

    # ── TAB 1: General & Startup ─────────────────────────────────────────────
    def _build_general_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        # Startup Box
        startup_box = QGroupBox("System & Startup")
        s_layout = QVBoxLayout(startup_box)
        self.chk_startup = QCheckBox("Start Migi automatically when Windows starts")
        s_layout.addWidget(self.chk_startup)
        layout.addWidget(startup_box)

        # Hotkey Box
        hotkey_box = QGroupBox("Push-to-Talk Hotkey")
        h_layout = QHBoxLayout(hotkey_box)
        h_layout.addWidget(QLabel("Global Hotkey:"))
        self.hotkey_input = QLineEdit()
        self.hotkey_input.setPlaceholderText("e.g. ctrl+alt+m")
        h_layout.addWidget(self.hotkey_input)
        layout.addWidget(hotkey_box)

        # Sandbox Folder Box
        folder_box = QGroupBox("Allowed Files Sandbox Folder")
        f_layout = QHBoxLayout(folder_box)
        self.folder_input = QLineEdit()
        self.folder_input.setReadOnly(True)
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_sandbox_folder)
        f_layout.addWidget(self.folder_input)
        f_layout.addWidget(btn_browse)
        layout.addWidget(folder_box)

        # Memory Box
        mem_box = QGroupBox("Conversation Memory")
        m_layout = QVBoxLayout(mem_box)
        self.chk_memory = QCheckBox("Persist conversation history in SQLite database")
        btn_clear_history = QPushButton("🗑 Clear Conversation History")
        btn_clear_history.setStyleSheet("background: #f38ba8; color: #11111b; font-weight: bold;")
        btn_clear_history.clicked.connect(self._clear_history)
        m_layout.addWidget(self.chk_memory)
        m_layout.addWidget(btn_clear_history)
        layout.addWidget(mem_box)

        layout.addStretch()
        self.tabs.addTab(tab, "General")

    # ── TAB 2: Voice & Wake Word ─────────────────────────────────────────────
    def _build_voice_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        # Wake Word Box
        ww_box = QGroupBox("Offline Wake Word ('Hey Migi')")
        ww_layout = QVBoxLayout(ww_box)
        self.chk_wake_word = QCheckBox("Enable offline wake-word detection")
        ww_layout.addWidget(self.chk_wake_word)

        sens_box = QHBoxLayout()
        sens_box.addWidget(QLabel("Sensitivity:"))
        self.slider_sens = QSlider(Qt.Horizontal)
        self.slider_sens.setRange(1, 10)
        self.slider_sens.setValue(5)
        self.lbl_sens_val = QLabel("0.5")
        self.slider_sens.valueChanged.connect(lambda v: self.lbl_sens_val.setText(f"{v/10.0:.1f}"))
        sens_box.addWidget(self.slider_sens)
        sens_box.addWidget(self.lbl_sens_val)
        ww_layout.addLayout(sens_box)
        layout.addWidget(ww_box)

        # Voice Box
        voice_box = QGroupBox("Text-to-Speech (Edge-TTS)")
        v_layout = QVBoxLayout(voice_box)

        v_row = QHBoxLayout()
        v_row.addWidget(QLabel("Voice:"))
        self.combo_voice = QComboBox()
        for label, val in AVAILABLE_VOICES:
            self.combo_voice.addItem(label, val)
        v_row.addWidget(self.combo_voice)
        v_layout.addLayout(v_row)

        rate_row = QHBoxLayout()
        rate_row.addWidget(QLabel("Speaking Rate:"))
        self.slider_rate = QSlider(Qt.Horizontal)
        self.slider_rate.setRange(-20, 50)
        self.slider_rate.setValue(0)
        self.lbl_rate_val = QLabel("+0%")
        self.slider_rate.valueChanged.connect(lambda v: self.lbl_rate_val.setText(f"{v:+d}%"))
        rate_row.addWidget(self.slider_rate)
        rate_row.addWidget(self.lbl_rate_val)
        v_layout.addLayout(rate_row)

        btn_test_voice = QPushButton("🔊 Test Voice")
        btn_test_voice.clicked.connect(self._test_voice)
        v_layout.addWidget(btn_test_voice)
        layout.addWidget(voice_box)

        layout.addStretch()
        self.tabs.addTab(tab, "Voice")

    # ── TAB 3: AI Models & API Key ───────────────────────────────────────────
    def _build_models_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        # API Key Box
        api_box = QGroupBox("Groq API Key")
        a_layout = QVBoxLayout(api_box)
        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.Password)
        self.api_key_input.setPlaceholderText("Paste your GROQ_API_KEY (gsk_...)")
        a_layout.addWidget(self.api_key_input)

        test_row = QHBoxLayout()
        btn_test_key = QPushButton("⚡ Test Connection")
        btn_test_key.clicked.connect(self._test_api_key)
        self.lbl_key_status = QLabel("")
        self.lbl_key_status.setStyleSheet("font-size: 11px;")
        test_row.addWidget(btn_test_key)
        test_row.addWidget(self.lbl_key_status)
        test_row.addStretch()
        a_layout.addLayout(test_row)
        layout.addWidget(api_box)

        # Models Box
        models_box = QGroupBox("Model Configuration")
        m_layout = QFormLayout(models_box)

        self.combo_stt = QComboBox()
        for m in STT_MODELS:
            self.combo_stt.addItem(m, m)
        m_layout.addRow("Speech-to-Text Model:", self.combo_stt)

        self.combo_brain = QComboBox()
        for m in BRAIN_MODELS:
            self.combo_brain.addItem(m, m)
        m_layout.addRow("Brain LLM Model:", self.combo_brain)
        layout.addWidget(models_box)

        # Offline Local SLM Box (Ollama)
        ollama_box = QGroupBox("Offline Local SLM (100% Free - Ollama)")
        o_layout = QVBoxLayout(ollama_box)

        status_row = QHBoxLayout()
        self.lbl_ollama_status = QLabel("Checking local Ollama service...")
        self.lbl_ollama_status.setStyleSheet("font-size: 11px;")
        btn_refresh_ollama = QPushButton("🔄 Refresh")
        btn_refresh_ollama.setFixedWidth(80)
        btn_refresh_ollama.setStyleSheet("background: #45475a; color: #cdd6f4; font-size: 11px;")
        btn_refresh_ollama.clicked.connect(self._check_ollama_status)
        status_row.addWidget(self.lbl_ollama_status)
        status_row.addStretch()
        status_row.addWidget(btn_refresh_ollama)
        o_layout.addLayout(status_row)

        self.lbl_installed_models = QLabel("Installed Offline Models: None")
        self.lbl_installed_models.setStyleSheet("color: #a6adc8; font-size: 11px;")
        o_layout.addWidget(self.lbl_installed_models)

        pull_row = QHBoxLayout()
        self.btn_pull_model = QPushButton("⬇ Download Recommended Offline Brain (Qwen 1.5B - ~1 GB)")
        self.btn_pull_model.setStyleSheet("background: #a6e3a1; color: #11111b; font-weight: bold; padding: 7px;")
        self.btn_pull_model.clicked.connect(self._pull_offline_model)
        pull_row.addWidget(self.btn_pull_model)
        o_layout.addLayout(pull_row)

        self.lbl_pull_progress = QLabel("")
        self.lbl_pull_progress.setStyleSheet("font-size: 11px; color: #89b4fa;")
        o_layout.addWidget(self.lbl_pull_progress)

        layout.addWidget(ollama_box)

        layout.addStretch()
        self.tabs.addTab(tab, "AI Models")

    # ── TAB 4: Contacts ──────────────────────────────────────────────────────
    def _build_contacts_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        c_info = QLabel("Contacts allowlisted for WhatsApp and Telegram:")
        c_info.setStyleSheet("color: #a6adc8; font-size: 12px;")
        layout.addWidget(c_info)

        self.table_contacts = QTableWidget(0, 3)
        self.table_contacts.setHorizontalHeaderLabels(["Name", "Phone", "Telegram"])
        self.table_contacts.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table_contacts.setSelectionBehavior(QTableWidget.SelectRows)
        self.table_contacts.setSelectionMode(QTableWidget.SingleSelection)
        layout.addWidget(self.table_contacts)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("➕ Add Contact")
        btn_add.clicked.connect(self._add_contact)
        btn_edit = QPushButton("✏ Edit Contact")
        btn_edit.clicked.connect(self._edit_contact)
        btn_delete = QPushButton("🗑 Delete Contact")
        btn_delete.clicked.connect(self._delete_contact)

        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_delete)
        layout.addLayout(btn_row)

        self.tabs.addTab(tab, "Contacts")

    # ── Data Loading & Saving ────────────────────────────────────────────────
    def _load_values(self):
        # 1. Startup
        self.chk_startup.setChecked(is_start_with_windows_enabled())

        # 2. Hotkey
        hotkey = self.config.get("hotkey", {}).get("push_to_talk", "ctrl+alt+m")
        self.hotkey_input.setText(hotkey)

        # 3. Sandbox
        allowed_folder = self.config.get("files", {}).get("allowed_folder", "C:/Users/chitt/Documents/Migi")
        self.folder_input.setText(str(allowed_folder))

        # 4. Memory
        self.chk_memory.setChecked(bool(self.config.get("memory", {}).get("persist", True)))

        # 5. Wake word
        backend = self.config.get("wake_word", {}).get("backend", "vosk").lower()
        self.chk_wake_word.setChecked(backend != "none")
        sens = float(self.config.get("wake_word", {}).get("sensitivity", 0.5))
        self.slider_sens.setValue(int(sens * 10))
        self.lbl_sens_val.setText(f"{sens:.1f}")

        # 6. Voice
        curr_voice = self.config.get("tts", {}).get("voice", "en-US-AriaNeural")
        idx = self.combo_voice.findData(curr_voice)
        if idx >= 0:
            self.combo_voice.setCurrentIndex(idx)

        # Rate
        rate_str = str(self.config.get("tts", {}).get("rate", "+0%")).replace("%", "")
        try:
            rate_val = int(rate_str)
        except ValueError:
            rate_val = 0
        self.slider_rate.setValue(rate_val)
        self.lbl_rate_val.setText(f"{rate_val:+d}%")

        # 7. API Key
        stored_key = get_groq_api_key()
        if stored_key:
            masked_prefix = stored_key[:6] if len(stored_key) >= 6 else "gsk_"
            self.api_key_input.setPlaceholderText(f"{masked_prefix}•••••••••••••••••••••••••••• (Saved)")
        else:
            self.api_key_input.setPlaceholderText("Paste your GROQ_API_KEY (gsk_...)")

        # 8. Models
        curr_stt = self.config.get("models", {}).get("stt", "whisper-large-v3-turbo")
        idx_stt = self.combo_stt.findData(curr_stt)
        if idx_stt >= 0:
            self.combo_stt.setCurrentIndex(idx_stt)

        curr_brain = self.config.get("models", {}).get("brain", "openai/gpt-oss-120b")
        idx_brain = self.combo_brain.findData(curr_brain)
        if idx_brain >= 0:
            self.combo_brain.setCurrentIndex(idx_brain)

        # 9. Contacts
        contacts = self.config.get("contacts", {})
        self.table_contacts.setRowCount(0)
        for name, info in contacts.items():
            row = self.table_contacts.rowCount()
            self.table_contacts.insertRow(row)
            self.table_contacts.setItem(row, 0, QTableWidgetItem(name))
            self.table_contacts.setItem(row, 1, QTableWidgetItem(info.get("phone", "")))
            self.table_contacts.setItem(row, 2, QTableWidgetItem(info.get("telegram", "")))

        # 10. Check Ollama Status
        self._check_ollama_status()

    def _browse_sandbox_folder(self):
        curr = self.folder_input.text()
        chosen = QFileDialog.getExistingDirectory(self, "Select Allowed Sandbox Folder", curr)
        if chosen:
            self.folder_input.setText(chosen)

    def _clear_history(self):
        confirm = QMessageBox.question(
            self,
            "Clear History",
            "Are you sure you want to clear your conversation history?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm == QMessageBox.Yes:
            if self.dispatcher:
                self.dispatcher.clear_memory()
            QMessageBox.information(self, "History Cleared", "Conversation memory cleared.")

    def _test_voice(self):
        voice = self.combo_voice.currentData()
        rate = f"{self.slider_rate.value():+d}%"
        self.status_lbl.setText("Generating test voice sample...")

        def _run_test():
            try:
                tts = TextToSpeech(voice=voice, rate=rate)
                wav_bytes = tts.synthesize("Hi, I'm Migi. How do I sound?")
                play_audio(wav_bytes)
                self.status_lbl.setText("Voice playback complete.")
            except Exception as exc:
                self.status_lbl.setText(f"Voice test error: {str(exc)[:40]}")

        threading.Thread(target=_run_test, daemon=True).start()

    def _test_api_key(self):
        raw_key = self.api_key_input.text().strip()
        test_key = raw_key if raw_key else get_groq_api_key()
        if not test_key:
            self.lbl_key_status.setText("❌ No API key entered.")
            self.lbl_key_status.setStyleSheet("color: #f38ba8;")
            return

        self.lbl_key_status.setText("Testing connection...")
        self.lbl_key_status.setStyleSheet("color: #89b4fa;")

        def _run_test():
            ok, msg = test_groq_connection(test_key)
            if ok:
                self.lbl_key_status.setText("✅ " + msg)
                self.lbl_key_status.setStyleSheet("color: #a6e3a1;")
            else:
                self.lbl_key_status.setText("❌ " + msg)
                self.lbl_key_status.setStyleSheet("color: #f38ba8;")

        threading.Thread(target=_run_test, daemon=True).start()

    def _check_ollama_status(self):
        """Check if local Ollama daemon is active and query installed models."""
        self.lbl_ollama_status.setText("Checking Ollama service...")
        self.lbl_ollama_status.setStyleSheet("color: #89b4fa; font-size: 11px;")

        def _worker():
            try:
                from core.local_brain import LocalBrain
                lb = LocalBrain()
                running = lb.is_server_running()
                if running:
                    models = lb.list_installed_models()
                    self.lbl_ollama_status.setText("🟢 Local Ollama daemon running (http://127.0.0.1:11434)")
                    self.lbl_ollama_status.setStyleSheet("color: #a6e3a1; font-size: 11px; font-weight: bold;")
                    if models:
                        self.lbl_installed_models.setText(f"Installed Offline Models: {', '.join(models)}")
                        self.lbl_installed_models.setStyleSheet("color: #cdd6f4; font-size: 11px;")
                        self.btn_pull_model.setText("✅ Offline Brain Installed (Qwen)")
                        self.btn_pull_model.setEnabled(True)
                    else:
                        self.lbl_installed_models.setText("Installed Offline Models: None (canned offline notice active)")
                        self.lbl_installed_models.setStyleSheet("color: #fab387; font-size: 11px;")
                        self.btn_pull_model.setText("⬇ Download Recommended Offline Brain (Qwen 1.5B - ~1 GB)")
                        self.btn_pull_model.setEnabled(True)
                else:
                    self.lbl_ollama_status.setText("🔴 Ollama daemon not running (Start Ollama from Start Menu)")
                    self.lbl_ollama_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
                    self.lbl_installed_models.setText("Installed Offline Models: Unavailable (daemon stopped)")
                    self.btn_pull_model.setEnabled(False)
            except Exception as exc:
                self.lbl_ollama_status.setText(f"Error checking Ollama: {str(exc)[:40]}")
                self.lbl_ollama_status.setStyleSheet("color: #f38ba8; font-size: 11px;")

        threading.Thread(target=_worker, daemon=True).start()

    def _pull_offline_model(self):
        """Download recommended Qwen 1.5B model in background thread with live progress."""
        self.btn_pull_model.setEnabled(False)
        self.lbl_pull_progress.setText("Connecting to Ollama model library...")

        def _progress(msg: str):
            self.lbl_pull_progress.setText(f"Download: {msg}")

        def _worker():
            try:
                from core.local_brain import LocalBrain
                lb = LocalBrain()
                success = lb.pull_model("qwen2.5:1.5b", progress_callback=_progress)
                if success:
                    self.lbl_pull_progress.setText("✅ Download completed successfully! Qwen 1.5B is ready for 100% offline AI.")
                    self._check_ollama_status()
                else:
                    self.lbl_pull_progress.setText("❌ Download failed. Check internet connection and retry.")
                    self.btn_pull_model.setEnabled(True)
            except Exception as exc:
                self.lbl_pull_progress.setText(f"❌ Error during download: {str(exc)[:50]}")
                self.btn_pull_model.setEnabled(True)

        threading.Thread(target=_worker, daemon=True).start()

    def _add_contact(self):
        dlg = ContactEditDialog(parent=self)
        if dlg.exec():
            data = dlg.get_data()
            row = self.table_contacts.rowCount()
            self.table_contacts.insertRow(row)
            self.table_contacts.setItem(row, 0, QTableWidgetItem(data["name"]))
            self.table_contacts.setItem(row, 1, QTableWidgetItem(data["phone"]))
            self.table_contacts.setItem(row, 2, QTableWidgetItem(data["telegram"]))

    def _edit_contact(self):
        selected = self.table_contacts.currentRow()
        if selected < 0:
            QMessageBox.information(self, "Edit Contact", "Please select a contact to edit.")
            return
        curr_name = self.table_contacts.item(selected, 0).text()
        curr_phone = self.table_contacts.item(selected, 1).text()
        curr_tg = self.table_contacts.item(selected, 2).text()

        dlg = ContactEditDialog(curr_name, curr_phone, curr_tg, parent=self)
        if dlg.exec():
            data = dlg.get_data()
            self.table_contacts.setItem(selected, 0, QTableWidgetItem(data["name"]))
            self.table_contacts.setItem(selected, 1, QTableWidgetItem(data["phone"]))
            self.table_contacts.setItem(selected, 2, QTableWidgetItem(data["telegram"]))

    def _delete_contact(self):
        selected = self.table_contacts.currentRow()
        if selected < 0:
            QMessageBox.information(self, "Delete Contact", "Please select a contact to delete.")
            return
        self.table_contacts.removeRow(selected)

    def _save_changes(self):
        # 1. Update Windows Startup registry
        set_start_with_windows(self.chk_startup.isChecked())

        # 2. Update API Key if a new one was provided
        raw_key = self.api_key_input.text().strip()
        if raw_key:
            set_groq_api_key(raw_key)
            if self.dispatcher:
                self.dispatcher.brain.update_api_key(raw_key)

        # 3. Update in-memory config dict
        self.config["hotkey"] = self.config.get("hotkey", {})
        self.config["hotkey"]["push_to_talk"] = self.hotkey_input.text().strip() or "ctrl+alt+m"

        self.config["files"] = self.config.get("files", {})
        self.config["files"]["allowed_folder"] = self.folder_input.text().strip()

        self.config["memory"] = self.config.get("memory", {})
        self.config["memory"]["persist"] = self.chk_memory.isChecked()

        self.config["wake_word"] = self.config.get("wake_word", {})
        self.config["wake_word"]["backend"] = "vosk" if self.chk_wake_word.isChecked() else "none"
        self.config["wake_word"]["sensitivity"] = self.slider_sens.value() / 10.0

        self.config["tts"] = self.config.get("tts", {})
        self.config["tts"]["voice"] = self.combo_voice.currentData()
        self.config["tts"]["rate"] = f"{self.slider_rate.value():+d}%"

        self.config["models"] = self.config.get("models", {})
        self.config["models"]["stt"] = self.combo_stt.currentData()
        self.config["models"]["brain"] = self.combo_brain.currentData()

        # Contacts map
        new_contacts = {}
        for r in range(self.table_contacts.rowCount()):
            name = self.table_contacts.item(r, 0).text().strip()
            phone = self.table_contacts.item(r, 1).text().strip()
            tg = self.table_contacts.item(r, 2).text().strip()
            if name:
                info = {"phone": phone}
                if tg:
                    info["telegram"] = tg
                new_contacts[name] = info
        self.config["contacts"] = new_contacts

        # 4. Write back to config.yaml
        cfg_path = get_config_path()
        try:
            with open(cfg_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(self.config, f, default_flow_style=False, sort_keys=False)
            logger.info("Saved configuration to %s", cfg_path)
        except Exception as exc:
            logger.error("Failed to write config.yaml: %s", exc)
            QMessageBox.warning(self, "Save Error", f"Could not save config.yaml: {exc}")
            return

        # 5. Live apply to dispatcher
        if self.dispatcher:
            self.dispatcher.reload_config(self.config)
            if not self.chk_wake_word.isChecked():
                self.dispatcher.wake_detector.pause()
            else:
                self.dispatcher.wake_detector.resume()

        # 6. Refresh Start Menu App Indexer
        try:
            from tools.app_indexer import app_indexer
            app_indexer.refresh_index()
        except Exception:
            pass

        self.settings_applied.emit(self.config)
        self.status_lbl.setText("✅ Settings saved successfully!")
        self.status_lbl.setStyleSheet("color: #a6e3a1;")
        QMessageBox.information(
            self,
            "Settings Saved",
            "Your settings have been saved and applied!\n\n"
            "Note: Changing hotkeys or wake word models takes full effect on next launch."
        )
