"""
dispatcher.py — Core orchestrator connecting UI, Audio, STT, Brain, TTS, and Wake Word.

Runs processing on background worker threads so the PySide6 UI never freezes.
Manages:
- Offline wake-word detection (Vosk/openWakeWord) with automatic pause/resume
- WebRTC VAD microphone capture
- Groq Whisper STT & Chat Llama/Qwen with streaming sentence generation
- edge-tts / pyttsx3 playback with chime on wake detection
- SQLite conversation memory persistence and voice command clearing
- Mute/unmute wake word state
"""

import os
import re
import json
import time
import logging
import threading
from pathlib import Path
from typing import Optional, Dict, Any

from dotenv import load_dotenv
from PySide6.QtCore import QObject, Signal, Slot

from core.memory import ConversationMemory, is_clear_history_command
from core.listener import AudioListener
from core.stt import SpeechToText
from core.brain import Brain
from core.tts import TextToSpeech, StreamingTTSPlayer, play_audio
from core.wake_word import WakeWordDetector
import tools
from tools.registry import registry

logger = logging.getLogger("migi.dispatcher")


class MigiDispatcher(QObject):
    """Orchestrates voice interaction pipeline and communicates with UI via signals."""

    # ── Signals emitted to UI thread ──────────────────────────────────────────
    state_changed = Signal(str)            # 'idle', 'listening', 'thinking', 'speaking'
    bubble_requested = Signal(str, int)    # text, duration_ms
    mute_state_changed = Signal(bool)      # True if wake word is muted
    interaction_completed = Signal()       # fired when full turn finishes
    confirmation_requested = Signal(str, object)  # prompt_text, on_response_callback
    reminder_alert_triggered = Signal(dict, bool) # reminder_dict, is_missed
    audio_level_changed = Signal(float)    # real-time audio level (0.0 to 1.0)
    card_requested = Signal(str, dict, str, int)  # card_type, data, text, duration_ms
    toast_requested = Signal(str, str, int)       # title, message, duration_ms

    def __init__(self, config: dict, parent=None):
        super().__init__(parent)
        self.config = config

        # Load environment variables
        self._project_root = Path(__file__).parent.parent
        self._load_env()

        # 1. Conversation Memory (SQLite backed)
        from core.paths import get_database_path
        db_path = get_database_path()
        max_turns = int(config.get("memory", {}).get("max_turns", 10))
        persist = bool(config.get("memory", {}).get("persist", True))
        self.memory = ConversationMemory(db_path=db_path, max_turns=max_turns, persist=persist)

        # 2. WebRTC VAD Audio Listener
        vad_aggr = int(config.get("vad", {}).get("aggressiveness", 2))
        self.listener = AudioListener(
            sample_rate=16000,
            channels=1,
            vad_aggressiveness=vad_aggr,
            silence_duration=0.8,
            min_speech_duration=0.3,
            pre_roll_duration=0.3,
            max_duration=15.0,
            initial_timeout=6.0,
        )

        # 3. AI Cloud Backends (Groq)
        api_key = self.get_api_key()
        self.stt = SpeechToText(api_key=api_key, model=config["models"]["stt"])
        self.brain = Brain(api_key=api_key, model=config["models"]["brain"])

        # 4. Text-To-Speech
        voice = config.get("voice", {}).get("tts_voice", "en-US-AriaNeural")
        rate = config.get("voice", {}).get("rate", "+0%")
        fallback = config.get("voice", {}).get("tts_fallback", True)
        self.tts = TextToSpeech(voice=voice, rate=rate, fallback_enabled=fallback)
        self.tts_player = StreamingTTSPlayer(self.tts)

        # 5. Offline Local Wake Word Detector
        self.wake_detector = WakeWordDetector(config)
        self.wake_detector.wake_detected.connect(self._on_wake_detected)
        self.wake_detector.barge_in_detected.connect(self._on_barge_in)

        # 6. Reminders Engine (APScheduler with SQLite)
        from core.reminders_engine import reminders_engine
        self.reminders_engine = reminders_engine
        self.reminders_engine.set_busy_check(lambda: self._current_state != "idle")
        self.reminders_engine.on_reminder_alert = self._on_reminder_alert

        # 7. Proactive Engine (Morning Briefing & Ambient Awareness)
        from core.proactive_engine import proactive_engine
        self.proactive_engine = proactive_engine
        self.proactive_engine.config = config
        self.proactive_engine.briefing_triggered.connect(self._on_proactive_briefing)
        self.proactive_engine.battery_low_warning.connect(self._on_battery_low_warning)

        # Internal state
        self._current_state = "idle"
        self._pipeline_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._cancel_requested = False

        # Start wake word detector & background engines
        self.wake_detector.start()
        self.reminders_engine.start()
        self.proactive_engine.start()

    def _load_env(self) -> None:
        """Load .env file from project root."""
        env_path = self._project_root / ".env"
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=True)

    def get_api_key(self) -> str:
        """Fetch GROQ_API_KEY from keyring or environment. Never log the value."""
        from core.credentials import get_groq_api_key
        key = get_groq_api_key()
        if key == "your_groq_api_key_here":
            return ""
        return key

    @property
    def current_state(self) -> str:
        return self._current_state

    @property
    def is_wake_muted(self) -> bool:
        return self.wake_detector.is_muted

    def _set_state(self, state: str) -> None:
        if self._current_state != state:
            logger.info("STATE CHANGE: %s -> %s", self._current_state, state)
            old_state = self._current_state
            self._current_state = state
            self.state_changed.emit(state)

            # Manage hands-free voice barge-in during speech playback
            if state == "speaking" and not self.wake_detector.is_muted:
                self.wake_detector.enable_barge_in()
            elif old_state == "speaking":
                self.wake_detector.disable_barge_in()

    def reload_config(self, new_config: dict) -> None:
        """Dynamically reload configuration in-memory without restarting."""
        self.config = new_config
        tts_cfg = new_config.get("tts", {})
        if tts_cfg.get("voice"):
            self.tts.voice = tts_cfg["voice"]
        if tts_cfg.get("rate"):
            self.tts.rate = tts_cfg["rate"]
        models_cfg = new_config.get("models", {})
        if models_cfg.get("brain"):
            self.brain.model = models_cfg["brain"]
        if models_cfg.get("stt"):
            self.stt.model = models_cfg["stt"]
        if hasattr(self, "proactive_engine"):
            self.proactive_engine.config = new_config
        logger.info("Dispatcher configuration dynamically hot-reloaded.")

    def show_bubble(self, text: str, duration_ms: int = 8000) -> None:
        self.bubble_requested.emit(text, duration_ms)

    def show_toast(self, title: str, message: str, duration_ms: int = 8000) -> None:
        """Emit a native Windows Action Center toast notification."""
        self.toast_requested.emit(title, message, duration_ms)

    def toggle_wake_mute(self) -> bool:
        """Toggle mute state of the offline wake word detector."""
        if self.wake_detector.is_muted:
            self.wake_detector.unmute()
            muted = False
            self.show_bubble("Wake word unmuted (listening for 'Hey Migi')", duration_ms=3000)
        else:
            self.wake_detector.mute()
            muted = True
            self.show_bubble("Wake word muted (press Ctrl+Alt+M or click to talk)", duration_ms=4000)
        self.mute_state_changed.emit(muted)
        return muted

    def clear_memory(self) -> None:
        """Manually clear conversation history."""
        self.memory.clear()
        self.show_bubble("Conversation history cleared.", duration_ms=3000)

    def execute_quick_action(self, tool_name: str, args: dict) -> str:
        """Execute a tool directly from a UI card interaction (e.g., checking off a task)."""
        logger.info("QUICK ACTION: '%s' %s", tool_name, args)
        return registry.execute(
            name=tool_name,
            arguments=args,
            context={"confirm_callback": self.confirm, "config": self.config},
        )

    def confirm(self, action_description: str) -> bool:
        """
        Spoken + UI confirmation step.
        Asks out loud: "Do you want me to {action_description}?"
        Shows [✅ Yes] and [❌ No] in the speech bubble.
        Listens for yes/no by voice with 8s timeout.
        Rules:
        - When Migi asks, wait until TTS finishes + ~300 ms post-speech buffer.
        - Automatically open mic without wake word.
        - Any answer that is not clearly yes (unclear speech, noise, silence) counts as No.
        - A button click ALWAYS overrides the voice result at any point.
        """
        logger.info("Confirmation requested for action: '%s'", action_description)
        prompt_text = f"Do you want me to {action_description}?"

        resolved_event = threading.Event()
        button_clicked = threading.Event()
        button_choice = [False]
        voice_choice = [False]
        start_time = time.time()
        timeout_sec = 8.0

        def on_ui_response(accepted: bool):
            logger.info("DISPATCHER: Confirmation button clicked: %s (overrides voice)", accepted)
            button_choice[0] = bool(accepted)
            button_clicked.set()
            resolved_event.set()

        # 1. Show UI bubble with Yes/No buttons
        self.confirmation_requested.emit(prompt_text, on_ui_response)

        # 2. Ask out loud
        self._set_state("speaking")
        self.tts.speak_sentence(prompt_text)

        # If user clicked button while TTS was speaking
        if button_clicked.is_set():
            self._set_state("idle")
            return button_choice[0]

        # 3. Post-speech buffer (~300 ms) before opening listener
        time.sleep(0.3)
        if button_clicked.is_set():
            self._set_state("idle")
            return button_choice[0]

        # 4. Listen for spoken confirmation
        self._set_state("listening")
        try:
            listen_timeout = 8.0
            wav_bytes = self.listener.record_phrase(
                check_cancelled=lambda: button_clicked.is_set(),
                initial_timeout=listen_timeout,
                max_duration=listen_timeout,
                on_audio_level=self.audio_level_changed.emit,
            )

            if button_clicked.is_set():
                self._set_state("idle")
                return button_choice[0]

            if wav_bytes:
                spoken = self.stt.transcribe(wav_bytes).strip().lower()
                logger.info("STT: Confirmation raw transcript: '%s'", spoken)
                words = set(re.findall(r'\b\w+\b', spoken))
                
                clear_yes_words = {
                    "yes", "yeah", "yep", "sure", "ok", "okay",
                    "confirm", "proceed", "please", "definitely", "correct", "yup", "aye"
                }
                clear_yes_phrases = [
                    "go ahead", "do it", "please do", "that's right", "of course",
                    "all right", "alright", "yeah sure", "yes please", "sure thing", "i do"
                ]

                clear_no_words = {
                    "no", "nope", "cancel", "don't", "stop", "never", "negative", "nah"
                }
                clear_no_phrases = [
                    "don't do it", "never mind", "do not", "leave it", "abort",
                    "no thanks", "no way"
                ]

                is_yes = any(w in words for w in clear_yes_words) or any(p in spoken for p in clear_yes_phrases)
                is_no = any(w in words for w in clear_no_words) or any(p in spoken for p in clear_no_phrases)

                if is_yes and not is_no:
                    logger.info("DISPATCHER: Confirmation voice result -> CLEAR YES")
                    voice_choice[0] = True
                else:
                    logger.info("DISPATCHER: Confirmation voice result -> NO or UNCLEAR/NOISE (counts as NO)")
                    voice_choice[0] = False
            else:
                logger.info("DISPATCHER: Confirmation voice result -> SILENCE (counts as NO)")
                voice_choice[0] = False

        except Exception as exc:
            logger.warning("Error listening for voice confirmation: %s -> Counting as NO", exc)
            voice_choice[0] = False

        self._set_state("idle")

        # Button click ALWAYS overrides voice
        if button_clicked.is_set():
            final_choice = button_choice[0]
            logger.info("DISPATCHER: Final confirmation resolved by BUTTON: %s", final_choice)
        else:
            final_choice = voice_choice[0]
            logger.info("DISPATCHER: Final confirmation resolved by VOICE: %s", final_choice)

        return final_choice

    @Slot()
    def _on_wake_detected(self) -> None:
        """Called when local offline wake word is spotted."""
        logger.info("Wake word heard! Playing chime and triggering listening turn.")
        # Play short chime sound in background
        if self.wake_detector.chime_path.exists():
            threading.Thread(
                target=play_audio,
                args=(str(self.wake_detector.chime_path),),
                daemon=True,
            ).start()

        # Start listening turn
        self.trigger_listen()

    @Slot()
    def _on_barge_in(self) -> None:
        """Called when user says 'stop', 'quiet', or 'hey migi' while Migi is speaking."""
        logger.info("DISPATCHER: Hands-free voice barge-in triggered! Aborting speech playback.")
        with self._lock:
            self.tts_player.stop()
            self._cancel_requested = True
            self.show_bubble("Stopped.", duration_ms=2500)
            self._set_state("idle")
            self.wake_detector.resume()

    @Slot()
    def trigger_listen(self) -> None:
        """Triggered by wake word, push-to-talk hotkey, or left-click on icon."""
        with self._lock:
            # If speaking, interrupt speech immediately and start listening
            if self._current_state == "speaking":
                logger.info("Interrupting speech for new voice command.")
                self.tts_player.stop()
                self._cancel_requested = True
                self._set_state("idle")

            # If already listening, stop recording early to process what was heard
            elif self._current_state == "listening":
                logger.info("Already listening: triggering early stop.")
                self.listener.stop()
                return

            # If thinking, do not restart
            elif self._current_state == "thinking":
                logger.info("Currently thinking, ignoring listen trigger.")
                return

            # Pause wake word so it doesn't trigger on user speech or Migi's voice
            self.wake_detector.pause()

            # Start pipeline thread
            self._cancel_requested = False
            self._pipeline_thread = threading.Thread(target=self._run_voice_turn, daemon=True)
            self._pipeline_thread.start()

    def _run_voice_turn(self) -> None:
        """Full interaction pipeline running on background thread."""
        try:
            # 1. Check API Key & Mode
            api_key = self.get_api_key()
            if not api_key:
                logger.info("No GROQ_API_KEY detected: Voice pipeline running in local offline mode.")

            # Update keys in components (enables local offline fallback if empty)
            self.stt.update_api_key(api_key)
            self.brain.update_api_key(api_key)

            # 2. Record audio (Listening with WebRTC VAD)
            self._set_state("listening")
            self.show_bubble("Listening... Speak your command.", duration_ms=15000)

            wav_bytes = self.listener.record_phrase(
                check_cancelled=lambda: self._cancel_requested,
                on_audio_level=self.audio_level_changed.emit,
            )
            end_of_speech_time = time.time()

            if self._cancel_requested:
                logger.info("Voice turn was cancelled.")
                self._set_state("idle")
                self.wake_detector.resume()
                return

            if not wav_bytes:
                logger.info("No speech captured.")
                self._set_state("speaking")
                self.show_bubble("Didn't catch that. Say 'Hey Migi' or click to speak.", duration_ms=4000)
                self.tts.speak_sentence("I didn't catch that.")
                self._set_state("idle")
                self.wake_detector.resume()
                return

            # 3. Transcribe audio (Thinking)
            self._set_state("thinking")
            self.show_bubble("Thinking...", duration_ms=10000)

            try:
                user_text = self.stt.transcribe(wav_bytes)
            except Exception as exc:
                logger.error("STT failed: %s", exc)
                self._set_state("speaking")
                msg = "I had trouble hearing that. Please check your connection."
                self.show_bubble(msg, duration_ms=6000)
                self.tts.speak_sentence("I had trouble hearing that. Please check your internet connection.")
                self._set_state("idle")
                self.wake_detector.resume()
                return

            if not user_text:
                logger.info("Empty transcription.")
                self._set_state("speaking")
                self.show_bubble("Didn't catch that. Speak again?", duration_ms=4000)
                self.tts.speak_sentence("I didn't catch anything.")
                self._set_state("idle")
                self.wake_detector.resume()
                return

            logger.info("User prompt: '%s'", user_text)
            self.show_bubble(f'"{user_text}"', duration_ms=5000)

            # Check for voice command to clear history
            if is_clear_history_command(user_text):
                logger.info("Voice command to clear conversation history received.")
                self.memory.clear()
                self._set_state("speaking")
                clear_reply = "Done, I've cleared our conversation history."
                self.show_bubble(clear_reply, duration_ms=5000)
                self.tts.speak_sentence(clear_reply)
                self._set_state("idle")
                self.wake_detector.resume()
                return

            # 4. Stream response and play TTS in a multi-turn clarification loop
            current_user_text = user_text
            max_followups = 3
            followup_count = 0

            while current_user_text and followup_count <= max_followups:
                history = self.memory.get_messages()
                first_spoken_logged = False
                response_chunks = []

                def _on_first_audio():
                    nonlocal first_spoken_logged
                    if not first_spoken_logged:
                        first_spoken_logged = True
                        first_word_time = time.time()
                        latency = first_word_time - end_of_speech_time
                        logger.info(">>> LATENCY: End of speech to first spoken word: %.2fs (Target: < 2.0s) <<<", latency)
                        self._set_state("speaking")

                spoken_so_far = []

                def _on_sentence_start(sentence: str):
                    spoken_so_far.append(sentence)
                    self.show_bubble(" ".join(spoken_so_far), duration_ms=10000)

                def _on_tts_finished():
                    logger.info("TTS: Speech playback finished for sentence stream.")

                self.tts_player.start(
                    on_first_audio=_on_first_audio,
                    on_sentence_start=_on_sentence_start,
                    on_finished=_on_tts_finished,
                    on_audio_level=self.audio_level_changed.emit,
                )

                def _execute_tool(name: str, args: dict) -> str:
                    safe_args = {k: v for k, v in args.items() if "key" not in k.lower()}
                    logger.info("TOOL CALL: '%s' | arguments: %s", name, json.dumps(safe_args, ensure_ascii=False))
                    result = registry.execute(
                        name=name,
                        arguments=args,
                        context={
                            "confirm_callback": self.confirm,
                            "config": self.config,
                        },
                    )

                    # Trigger Generative UI Cards
                    try:
                        if name == "add_task":
                            tid = 0
                            m = re.search(r"Task (\d+)", result)
                            if m:
                                tid = int(m.group(1))
                            self.card_requested.emit(
                                "task",
                                {
                                    "task_id": tid,
                                    "title": args.get("title", "New Task"),
                                    "priority": args.get("priority", "normal"),
                                    "due_at": args.get("due_at"),
                                },
                                f"Task added: {args.get('title')}",
                                8000,
                            )
                        elif name == "complete_task":
                            self.card_requested.emit(
                                "task",
                                {
                                    "task_id": 0,
                                    "title": args.get("task_id_or_title", "Task"),
                                    "priority": "normal",
                                    "due_at": None,
                                },
                                result,
                                6000,
                            )
                        elif name == "add_event" and ("conflict" in result.lower() or "overlap" in result.lower()):
                            self.card_requested.emit(
                                "conflict",
                                {
                                    "title": args.get("title", "New Event"),
                                    "conflict": result,
                                },
                                "Schedule Conflict Detected",
                                10000,
                            )
                        elif name in ("add_note", "read_note"):
                            self.card_requested.emit(
                                "note",
                                {
                                    "title": args.get("title", "Note"),
                                    "content": result if name == "read_note" else args.get("content", ""),
                                },
                                "Note details",
                                8000,
                            )
                    except Exception as card_err:
                        logger.debug("Generative card trigger skipped: %s", card_err)

                    return result

                try:
                    for sentence in self.brain.process_turn(
                        user_message=current_user_text,
                        history=history,
                        tools_schema=registry.get_schemas(),
                        tool_executor=_execute_tool,
                    ):
                        if self._cancel_requested:
                            self.tts_player.stop()
                            break
                        response_chunks.append(sentence)
                        self.tts_player.feed_sentence(sentence)

                    self.tts_player.finish_feeding()

                except Exception as exc:
                    logger.error("Brain LLM error: %s", exc)
                    self.tts_player.stop()
                    self._set_state("speaking")
                    err_msg = "Sorry, I ran into an error connecting to Groq."
                    self.show_bubble(err_msg, duration_ms=6000)
                    self.tts.speak_sentence("Sorry, I ran into an error connecting to Groq.")
                    self._set_state("idle")
                    self.wake_detector.resume()
                    self.reminders_engine.on_interaction_completed()
                    return

                # Wait for TTS audio to fully finish playing out loud
                self.tts_player.wait_until_finished()

                full_reply = " ".join(response_chunks).strip()
                # Save to persistent conversation memory before handling follow-up
                self.memory.add_user(current_user_text)
                if full_reply:
                    self.memory.add_assistant(full_reply)

                # Determine if Migi asked a question requiring a follow-up answer
                clean_reply = full_reply.rstrip('"\'')
                is_question = clean_reply.endswith("?") or any(
                    qs in clean_reply.lower() for qs in [
                        "which one did you mean",
                        "which contact",
                        "did you mean",
                        "could you clarify",
                        "what time",
                        "which date",
                        "who would you like"
                    ]
                )

                if not is_question or self._cancel_requested or followup_count >= max_followups:
                    self._set_state("idle")
                    self.interaction_completed.emit()
                    self.wake_detector.resume()
                    self.reminders_engine.on_interaction_completed()
                    break

                # Follow-up question active! Keep wake word paused and listen for answer
                followup_count += 1
                logger.info("DISPATCHER: Clarification question detected. Waiting 300ms post-speech buffer before opening mic.")
                time.sleep(0.3)

                self._set_state("listening")
                self.show_bubble("Listening for your answer...", duration_ms=8000)

                wav_bytes = self.listener.record_phrase(
                    check_cancelled=lambda: self._cancel_requested,
                    initial_timeout=8.0,
                    max_duration=8.0,
                    on_audio_level=self.audio_level_changed.emit,
                )
                end_of_speech_time = time.time()

                spoken_answer = ""
                if wav_bytes:
                    spoken_answer = self.stt.transcribe(wav_bytes).strip()
                    logger.info("STT: Raw follow-up transcript: '%s'", spoken_answer)

                if not spoken_answer:
                    # Silence or unclear: re-ask once for non-destructive clarifications
                    logger.info("DISPATCHER: Follow-up answer was silent or unclear. Re-asking once...")
                    reask_text = "Sorry, I didn't catch that. Could you repeat which one you meant?"
                    self._set_state("speaking")
                    self.show_bubble(reask_text, duration_ms=5000)
                    self.tts.speak_sentence(reask_text)
                    time.sleep(0.3)

                    self._set_state("listening")
                    self.show_bubble("Listening for your answer...", duration_ms=8000)
                    wav_bytes = self.listener.record_phrase(
                        check_cancelled=lambda: self._cancel_requested,
                        initial_timeout=8.0,
                        max_duration=8.0,
                        on_audio_level=self.audio_level_changed.emit,
                    )
                    end_of_speech_time = time.time()
                    if wav_bytes:
                        spoken_answer = self.stt.transcribe(wav_bytes).strip()
                        logger.info("STT: Raw follow-up transcript (after re-ask): '%s'", spoken_answer)

                if not spoken_answer:
                    logger.info("DISPATCHER: No follow-up answer received after re-ask. Concluding turn.")
                    self._set_state("speaking")
                    giveup = "Alright, let me know whenever you're ready."
                    self.show_bubble(giveup, duration_ms=4000)
                    self.tts.speak_sentence(giveup)
                    self._set_state("idle")
                    self.interaction_completed.emit()
                    self.wake_detector.resume()
                    self.reminders_engine.on_interaction_completed()
                    break

                logger.info("DISPATCHER: Routing follow-up answer directly to brain: '%s'", spoken_answer)
                current_user_text = spoken_answer

        except Exception as exc:
            logger.error("Unexpected error in voice pipeline: %s", exc, exc_info=True)
            self._set_state("idle")
            self.wake_detector.resume()
            self.reminders_engine.on_interaction_completed()

    def _on_reminder_alert(self, rem: dict, is_missed: bool):
        """Called when a reminder triggers."""
        logger.info("Reminder alert triggered: '%s' (missed=%s)", rem.get("text"), is_missed)
        alert_phrase = f"You missed this one: {rem['text']}." if is_missed else f"Reminder: {rem['text']}."
        self.show_bubble(alert_phrase, duration_ms=8000)
        self.show_toast("Migi Reminder", alert_phrase, duration_ms=10000)

        # Emit signal to show interactive popup
        self.reminder_alert_triggered.emit(rem, is_missed)

        # Speak reminder out loud in background thread
        def _speak_reminder():
            with self._lock:
                self._set_state("speaking")
            self.tts.speak_sentence(alert_phrase)
            with self._lock:
                self._set_state("idle")
                self.wake_detector.resume()

        threading.Thread(target=_speak_reminder, daemon=True).start()

    def _on_proactive_briefing(self, text: str, data: dict) -> None:
        """Called when scheduled morning briefing triggers."""
        logger.info("Proactive briefing triggered: %s", text)
        self.show_bubble(text, duration_ms=10000)

        def _speak_briefing():
            with self._lock:
                if self._current_state != "idle":
                    return
                self._set_state("speaking")
            self.tts.speak_sentence(text)
            with self._lock:
                self._set_state("idle")
                self.wake_detector.resume()

        threading.Thread(target=_speak_briefing, daemon=True).start()

    def _on_battery_low_warning(self, pct: int) -> None:
        """Called when battery drops below 15% and is discharging."""
        logger.info("Low battery warning triggered: %d%%", pct)
        warning_text = f"Battery is low ({pct}%). Please plug in your charger."
        self.show_bubble(warning_text, duration_ms=8000)
        self.show_toast("Low Battery Warning", warning_text, duration_ms=10000)

        def _speak_warning():
            with self._lock:
                if self._current_state != "idle":
                    return
                self._set_state("speaking")
            self.tts.speak_sentence(warning_text)
            with self._lock:
                self._set_state("idle")
                self.wake_detector.resume()

        threading.Thread(target=_speak_warning, daemon=True).start()

    def shutdown(self) -> None:
        """Clean shutdown of background threads."""
        logger.info("Shutting down MigiDispatcher...")
        self.wake_detector.stop()
        self.tts_player.stop()
        self.reminders_engine.shutdown()
        self.proactive_engine.stop()
