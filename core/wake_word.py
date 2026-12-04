"""
wake_word.py — Offline local wake word detection with Vosk and openWakeWord backends.

Runs entirely locally and offline. No audio is sent to the cloud until
the wake phrase is detected.

Supported backends (selectable in config.yaml):
- 'vosk': small offline model with restricted grammar (default)
- 'openwakeword': openWakeWord ONNX inference
"""

import os
import time
import json
import wave
import logging
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QThread, Signal

logger = logging.getLogger("migi.wake_word")


def generate_chime_wav(output_path: Path) -> None:
    """Generate a clean, pleasant 2-tone ascending chime WAV if it doesn't exist."""
    if output_path.exists():
        return
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sr = 16000
        # Two ascending notes: D5 (587Hz) for 90ms, then A5 (880Hz) for 160ms
        t1 = np.linspace(0, 0.09, int(sr * 0.09), endpoint=False)
        t2 = np.linspace(0, 0.16, int(sr * 0.16), endpoint=False)

        env1 = np.exp(-12 * t1)
        env2 = np.exp(-8 * t2)

        tone1 = np.sin(2 * np.pi * 587.33 * t1) * env1
        tone2 = np.sin(2 * np.pi * 880.00 * t2) * env2

        audio = np.concatenate([tone1, tone2])
        # Normalize and convert to int16
        audio = (audio / np.max(np.abs(audio)) * 24000).astype(np.int16)

        with wave.open(str(output_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(audio.tobytes())
        logger.info("Generated notification chime at %s", output_path)
    except Exception as exc:
        logger.warning("Could not generate chime sound: %s", exc)


class BaseWakeWordBackend(ABC):
    """Abstract interface for local wake-word backends."""

    @abstractmethod
    def process_chunk(self, pcm_bytes: bytes) -> bool:
        """Process an audio chunk (16kHz, mono, int16). Return True if wake word detected."""
        pass

    @abstractmethod
    def reset(self) -> None:
        """Reset internal buffers / recognition state."""
        pass


class VoskWakeWordBackend(BaseWakeWordBackend):
    """Vosk small offline model with restricted grammar for 'Hey Migi'."""

    def __init__(self, phrase: str = "hey migi"):
        self.phrase = phrase.lower().strip()
        import vosk
        from core.paths import get_vosk_model_path
        vosk.SetLogLevel(-1)  # quiet C logs

        logger.info("Loading Vosk small model for wake word...")
        local_model = get_vosk_model_path()
        if local_model.exists():
            self.model = vosk.Model(model_path=str(local_model))
        else:
            self.model = vosk.Model(model_name="vosk-model-small-en-us-0.15")

        # Grammar includes target phrase and common phonetic spellings in vocab, plus [unk]
        grammar_list = [
            "hey migi",
            "hey miki",
            "hey mickey",
            "hey micki",
            "hey maggie",
            "stop",
            "quiet",
            "cancel",
            "shut up",
            "pause",
            "hey",
            "[unk]",
        ]
        self.rec = vosk.KaldiRecognizer(self.model, 16000, json.dumps(grammar_list))
        self.rec.SetWords(False)
        self._target_phrases = {"hey migi", "hey miki", "hey mickey", "hey micki", "hey maggie"}
        self._stop_phrases = {"stop", "quiet", "cancel", "shut up", "pause"}
        logger.info("Vosk wake word backend initialized with grammar: %s", grammar_list)

    def process_chunk(self, pcm_bytes: bytes) -> Optional[str]:
        if self.rec.AcceptWaveform(pcm_bytes):
            res = json.loads(self.rec.Result())
            text = res.get("text", "").lower().strip()
            if any(p in text for p in self._stop_phrases):
                logger.info("Vosk detected stop phrase in final text: '%s'", text)
                self.reset()
                return "barge_in"
            if any(p in text for p in self._target_phrases):
                logger.info("Vosk detected wake word in final text: '%s'", text)
                self.reset()
                return "wake"
        else:
            partial_res = json.loads(self.rec.PartialResult())
            partial = partial_res.get("partial", "").lower().strip()
            if any(p in partial for p in self._stop_phrases):
                logger.info("Vosk detected stop phrase in partial text: '%s'", partial)
                self.reset()
                return "barge_in"
            if any(p in partial for p in self._target_phrases):
                logger.info("Vosk detected wake word in partial text: '%s'", partial)
                self.reset()
                return "wake"
        return None

    def reset(self) -> None:
        self.rec.Reset()


class OpenWakeWordBackend(BaseWakeWordBackend):
    """openWakeWord local ONNX inference backend."""

    def __init__(self, model_name: str = "hey_jarvis", threshold: float = 0.5):
        self.model_name = model_name
        self.threshold = threshold
        from openwakeword.model import Model

        logger.info("Loading openWakeWord model '%s'...", model_name)
        self.oww = Model(wakeword_models=[model_name])
        logger.info("openWakeWord backend initialized (threshold: %.2f)", threshold)

    def process_chunk(self, pcm_bytes: bytes) -> bool:
        # Convert int16 bytes to numpy array
        audio = np.frombuffer(pcm_bytes, dtype=np.int16)
        predictions = self.oww.predict(audio)
        for name, score in predictions.items():
            if score >= self.threshold:
                logger.info("openWakeWord triggered: '%s' (score: %.2f)", name, score)
                self.reset()
                return True
        return False

    def reset(self) -> None:
        self.oww.reset()


class WakeWordDetector(QThread):
    """
    Background QThread running continuous microphone capture and offline wake-word spotting.
    Emits wake_detected signal when the wake phrase is heard.
    Emits barge_in_detected signal when 'stop' or wake-word is heard during speech playback.
    """

    wake_detected = Signal()
    barge_in_detected = Signal()

    def __init__(self, config: dict, parent=None):
        super().__init__(parent)
        self.config = config
        self._running = False
        self._paused = False
        self._muted = False
        self._barge_in_mode = False
        self._lock = threading.Lock()
        self._stream_closed = threading.Event()
        self._stream_closed.set()

        # Generate chime audio file
        from core.paths import get_chime_path
        self.chime_path = get_chime_path()
        generate_chime_wav(self.chime_path)

        # Backend selection
        try:
            self.backend = self._init_backend()
        except Exception as exc:
            logger.warning("Wake word backend could not be initialized (%s). Push-to-talk mode active.", exc)
            self.backend = None

    def _init_backend(self) -> BaseWakeWordBackend:
        engine = self.config.get("wake_word", {}).get("engine", "vosk").lower().strip()
        phrase = self.config.get("wake_word", {}).get("phrase", "hey migi")
        threshold = float(self.config.get("wake_word", {}).get("threshold", 0.5))

        if engine == "openwakeword":
            try:
                oww_model = self.config.get("wake_word", {}).get("model", "hey_jarvis")
                return OpenWakeWordBackend(model_name=oww_model, threshold=threshold)
            except Exception as exc:
                logger.warning("Failed to initialize openWakeWord (%s). Falling back to Vosk.", exc)
                return VoskWakeWordBackend(phrase=phrase)
        else:
            try:
                return VoskWakeWordBackend(phrase=phrase)
            except Exception as exc:
                logger.warning("Failed to initialize Vosk (%s). Falling back to openWakeWord.", exc)
                return OpenWakeWordBackend(threshold=threshold)

    def pause(self) -> None:
        """Pause detection while Migi is speaking or recording."""
        with self._lock:
            self._paused = True
            if self.backend:
                self.backend.reset()
        # Wait up to 200ms for active stream to release the mic
        self._stream_closed.wait(timeout=0.2)
        logger.info("WAKE DETECTOR: Paused and microphone stream released.")

    def resume(self) -> None:
        """Resume detection when Migi returns to idle."""
        with self._lock:
            self._barge_in_mode = False
            self._paused = False
            if self.backend:
                self.backend.reset()
        logger.info("WAKE DETECTOR: Resumed listening for wake word.")

    def enable_barge_in(self) -> None:
        """Enable hands-free barge-in detection while Migi is speaking."""
        with self._lock:
            self._barge_in_mode = True
            self._paused = False
            if self.backend:
                self.backend.reset()
        logger.info("WAKE DETECTOR: Hands-free barge-in enabled (listening for 'stop' / 'hey migi').")

    def disable_barge_in(self) -> None:
        """Disable barge-in mode."""
        with self._lock:
            self._barge_in_mode = False
            self._paused = True

    def mute(self) -> None:
        """Mute wake word detection (user toggled Mute)."""
        with self._lock:
            self._muted = True
            logger.info("WAKE DETECTOR: Muted by user.")

    def unmute(self) -> None:
        """Unmute wake word detection."""
        with self._lock:
            self._muted = False
            if self.backend:
                self.backend.reset()
            logger.info("WAKE DETECTOR: Unmuted by user.")

    @property
    def is_muted(self) -> bool:
        return self._muted

    def stop(self) -> None:
        """Stop detector thread completely."""
        self._running = False
        self.wait(1000)

    def run(self) -> None:
        """Main audio capture and keyword spotting loop."""
        self._running = True
        chunk_size = 1280  # 80ms chunks at 16kHz
        sample_rate = 16000

        logger.info("WAKE DETECTOR: Thread started.")

        if self.backend is None:
            logger.info("WAKE DETECTOR: Backend is inactive. Push-to-talk mode active.")
            while self._running:
                time.sleep(0.5)
            return

        try:
            while self._running:
                with self._lock:
                    is_inactive = self._paused or self._muted

                if is_inactive:
                    time.sleep(0.05)
                    continue

                # Open microphone stream while active
                try:
                    self._stream_closed.clear()
                    with sd.RawInputStream(
                        samplerate=sample_rate,
                        blocksize=chunk_size,
                        dtype="int16",
                        channels=1,
                    ) as stream:
                        while self._running:
                            with self._lock:
                                if self._paused or self._muted:
                                    break

                            # Read 80ms of audio
                            pcm_data, overflowed = stream.read(chunk_size)
                            if overflowed:
                                logger.debug("Wake word stream overflowed.")

                            # Feed chunk to backend
                            detected = self.backend.process_chunk(bytes(pcm_data))
                            if detected:
                                with self._lock:
                                    is_barge = self._barge_in_mode
                                    self._paused = True  # immediately pause so it doesn't re-trigger
                                    self._barge_in_mode = False

                                if is_barge or detected == "barge_in":
                                    logger.info("Voice barge-in interruption detected! Emitting barge_in_detected.")
                                    self.barge_in_detected.emit()
                                else:
                                    logger.info("Offline wake word detected! Emitting wake_detected signal.")
                                    self.wake_detected.emit()
                                break
                except Exception as stream_exc:
                    if self._running:
                        logger.debug("Wake word stream pause/reset: %s", stream_exc)
                        time.sleep(0.05)
                finally:
                    self._stream_closed.set()

        except Exception as exc:
            logger.error("Error in WakeWordDetector loop: %s", exc, exc_info=True)
        finally:
            logger.info("WakeWordDetector loop ended.")
