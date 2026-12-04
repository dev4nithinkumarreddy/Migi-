"""
stt.py — Groq Whisper Speech-to-Text.

Transcribes audio using Groq's whisper-large-v3-turbo model.
Includes retry with exponential backoff for rate limits and connection errors.
Never logs the API key.
"""

import io
import time
import json
import wave
import logging
from typing import Optional

try:
    import vosk
except ImportError:
    vosk = None

from groq import Groq, RateLimitError, APIConnectionError, APIStatusError, GroqError

logger = logging.getLogger("migi.stt")


class LocalVoskSTT:
    """Offline local Speech-to-Text using the bundled Vosk model."""

    def __init__(self):
        self._model = None
        self._recognizer = None
        self._initialized = False

    def _ensure_init(self) -> bool:
        if self._initialized:
            return True
        try:
            import vosk
            from core.paths import get_vosk_model_path
            vosk.SetLogLevel(-1)
            model_path = get_vosk_model_path()
            if model_path.exists():
                self._model = vosk.Model(model_path=str(model_path))
            else:
                self._model = vosk.Model(model_name="vosk-model-small-en-us-0.15")
            self._recognizer = vosk.KaldiRecognizer(self._model, 16000)
            self._initialized = True
            logger.info("Local Vosk STT engine initialized successfully.")
            return True
        except Exception as exc:
            logger.error("Failed to initialize local Vosk STT: %s", exc)
            return False

    def transcribe(self, wav_bytes: bytes) -> str:
        """Transcribe WAV bytes locally using Vosk."""
        if not self._ensure_init() or not wav_bytes:
            return ""

        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                rec = vosk.KaldiRecognizer(self._model, wf.getframerate())
                frames = wf.readframes(wf.getnframes())
                rec.AcceptWaveform(frames)
                result = json.loads(rec.FinalResult())
                text = result.get("text", "").strip()
                logger.info("Vosk local STT transcription: '%s'", text)
                return text
        except Exception as exc:
            logger.error("Error in Vosk local transcription: %s", exc)
            return ""


class SpeechToText:
    """Handles speech-to-text with Groq Whisper and automatic local offline fallback."""

    def __init__(self, api_key: str, model: str = "whisper-large-v3-turbo"):
        self.api_key = api_key
        self.model = model
        self._client: Optional[Groq] = None
        self._local_stt = LocalVoskSTT()
        if api_key:
            self._client = Groq(api_key=api_key)

    def update_api_key(self, api_key: str) -> None:
        """Update client if API key changes."""
        self.api_key = api_key
        self._client = Groq(api_key=api_key) if api_key else None

    def transcribe_offline(self, wav_bytes: bytes) -> str:
        """Transcribe directly via local offline Vosk engine."""
        return self._local_stt.transcribe(wav_bytes)

    def transcribe(
        self,
        wav_bytes: bytes,
        max_retries: int = 2,
        backoff_base: float = 1.5,
    ) -> str:
        """
        Transcribe WAV bytes into text.
        Tries cloud Groq Whisper first if configured; automatically falls back
        to local offline Vosk engine on missing key, network loss, or rate limit.
        """
        if not wav_bytes:
            return ""

        # If no API key configured, use local offline STT directly
        if not self._client or not self.api_key:
            logger.info("No Groq API key available: using local offline STT.")
            return self.transcribe_offline(wav_bytes)

        for attempt in range(1, max_retries + 1):
            try:
                logger.info("Sending audio to Groq Whisper (%s, attempt %d/%d)...", self.model, attempt, max_retries)
                transcription = self._client.audio.transcriptions.create(
                    file=("speech.wav", wav_bytes, "audio/wav"),
                    model=self.model,
                    language="en",
                    response_format="text",
                    temperature=0.0,
                )
                text = str(transcription).strip() if transcription else ""
                logger.info("Transcription result: %s", text)
                return text

            except RateLimitError as rle:
                wait_sec = backoff_base ** attempt
                logger.warning("Groq STT rate limited. Retrying in %.1fs... (%s)", wait_sec, rle)
                time.sleep(wait_sec)
            except (APIConnectionError, APIStatusError) as net_err:
                logger.warning("Groq STT connection error (%s): falling back to local offline STT.", net_err)
                return self.transcribe_offline(wav_bytes)
            except Exception as exc:
                logger.warning("Groq STT encountered unexpected error (%s): falling back to local STT.", exc)
                return self.transcribe_offline(wav_bytes)

        logger.warning("Groq STT exhausted retries: falling back to local offline STT.")
        return self.transcribe_offline(wav_bytes)
