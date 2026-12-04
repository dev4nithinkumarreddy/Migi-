"""
tts.py — Text-to-Speech engine and playback.

Primary: edge-tts (high-quality Microsoft neural voices, free, no API key).
Fallback: pyttsx3 (local SAPI offline voices on Windows).
Playback: pygame-ce wrapped in play_audio().
Includes a streaming sentence player so audio starts speaking as sentences arrive.
"""

import os
import sys
import time
import queue
import logging
import asyncio
import tempfile
import threading
from pathlib import Path
from typing import Optional, Callable

import pygame
import edge_tts

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

logger = logging.getLogger("migi.tts")


def play_audio(
    file_path: str,
    check_interrupted: Optional[Callable[[], bool]] = None,
    on_audio_level: Optional[Callable[[float], None]] = None,
) -> bool:
    """
    Play an audio file (MP3/WAV) using pygame-ce.
    Wrapped in a small standalone function so playback backend can be swapped.
    Returns True if completed, False if interrupted.
    """
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()

        pygame.mixer.music.load(file_path)
        pygame.mixer.music.play()

        clock = pygame.time.Clock()
        tick_count = 0
        import math
        while pygame.mixer.music.get_busy():
            if check_interrupted and check_interrupted():
                pygame.mixer.music.stop()
                if on_audio_level:
                    try:
                        on_audio_level(0.0)
                    except Exception:
                        pass
                logger.info("Audio playback interrupted.")
                return False

            if on_audio_level:
                tick_count += 1
                # Organic speech oscillation (frequencies simulating human speech cadence)
                wave = 0.45 + 0.35 * math.sin(tick_count * 0.4) * math.cos(tick_count * 0.15)
                try:
                    on_audio_level(max(0.1, min(1.0, wave)))
                except Exception:
                    pass

            clock.tick(30)  # check ~30 times per second

        if on_audio_level:
            try:
                on_audio_level(0.0)
            except Exception:
                pass
        return True
    except Exception as exc:
        logger.error("Error during audio playback: %s", exc)
        if on_audio_level:
            try:
                on_audio_level(0.0)
            except Exception:
                pass
        return False


class TextToSpeech:
    """Text-to-speech converter with edge-tts and offline pyttsx3 fallback."""

    def __init__(
        self,
        voice: str = "en-US-AriaNeural",
        rate: str = "+0%",
        fallback_enabled: bool = True,
    ):
        self.voice = voice
        self.rate = rate
        self.fallback_enabled = fallback_enabled
        self._temp_dir = Path(tempfile.gettempdir()) / "migi_tts"
        self._temp_dir.mkdir(parents=True, exist_ok=True)
        self._file_counter = 0
        self._pyttsx3_engine = None

    def synthesize_edge(self, text: str, output_path: str) -> bool:
        """Synthesize speech using edge-tts."""
        try:
            async def _run():
                communicate = edge_tts.Communicate(text, self.voice, rate=self.rate)
                await communicate.save(output_path)

            # Create or get an event loop for the current thread
            try:
                loop = asyncio.get_event_loop()
                if loop.is_closed():
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)

            loop.run_until_complete(_run())
            return os.path.exists(output_path) and os.path.getsize(output_path) > 0
        except Exception as exc:
            logger.warning("edge-tts failed: %s", exc)
            return False

    def speak_offline(self, text: str) -> bool:
        """Fallback offline speech using pyttsx3."""
        if not self.fallback_enabled or pyttsx3 is None:
            logger.warning("pyttsx3 fallback is disabled or unavailable.")
            return False

        try:
            logger.info("Using pyttsx3 offline fallback for: %s", text[:40])
            engine = pyttsx3.init()
            engine.setProperty("rate", 180)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
            return True
        except Exception as exc:
            logger.error("pyttsx3 offline TTS failed: %s", exc)
            return False

    def speak_sentence(
        self,
        text: str,
        check_interrupted: Optional[Callable[[], bool]] = None,
        on_started: Optional[Callable[[], None]] = None,
        on_audio_level: Optional[Callable[[float], None]] = None,
    ) -> bool:
        """
        Synthesize and immediately play a single sentence.
        Returns True if played, False if interrupted or failed.
        """
        text = text.strip()
        if not text:
            return True

        self._file_counter += 1
        mp3_path = str(self._temp_dir / f"tts_{os.getpid()}_{self._file_counter}.mp3")

        # Try edge-tts first
        success = self.synthesize_edge(text, mp3_path)

        if check_interrupted and check_interrupted():
            self._cleanup_file(mp3_path)
            return False

        if success:
            if on_started:
                on_started()
            played = play_audio(
                mp3_path,
                check_interrupted=check_interrupted,
                on_audio_level=on_audio_level,
            )
            self._cleanup_file(mp3_path)
            return played
        else:
            # Fallback to pyttsx3
            if on_started:
                on_started()
            return self.speak_offline(text)

    def _cleanup_file(self, path: str):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


class StreamingTTSPlayer:
    """
    Queue-based audio player for streaming sentences from LLM.
    Plays sentences sequentially on a background thread as they arrive.
    Supports interruption.
    """

    def __init__(self, tts: TextToSpeech):
        self.tts = tts
        self._queue: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._on_first_audio: Optional[Callable[[], None]] = None
        self._on_sentence_start: Optional[Callable[[str], None]] = None
        self._on_finished: Optional[Callable[[], None]] = None
        self._on_audio_level: Optional[Callable[[float], None]] = None
        self._first_audio_fired = False
        self._finished_event = threading.Event()
        self._finished_event.set()

    def start(
        self,
        on_first_audio: Optional[Callable[[], None]] = None,
        on_sentence_start: Optional[Callable[[str], None]] = None,
        on_finished: Optional[Callable[[], None]] = None,
        on_audio_level: Optional[Callable[[float], None]] = None,
    ) -> None:
        """Start a new playback session."""
        self.stop()
        self._stop_event.clear()
        self._finished_event.clear()
        self._first_audio_fired = False
        self._on_first_audio = on_first_audio
        self._on_sentence_start = on_sentence_start
        self._on_finished = on_finished
        self._on_audio_level = on_audio_level

        # Clear queue
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

        self._worker_thread = threading.Thread(target=self._run, daemon=True)
        self._worker_thread.start()

    def feed_sentence(self, sentence: str) -> None:
        """Add a sentence to the queue."""
        clean = sentence.strip()
        if clean and not self._stop_event.is_set():
            self._queue.put(clean)

    def finish_feeding(self) -> None:
        """Signal that all sentences have been fed."""
        self._queue.put(None)  # Sentinel to indicate end of stream

    def wait_until_finished(self, timeout: Optional[float] = None) -> bool:
        """Wait until all queued sentences have finished playing."""
        return self._finished_event.wait(timeout=timeout)

    def stop(self) -> None:
        """Immediately interrupt playback and clear queue."""
        self._stop_event.set()
        self._finished_event.set()
        if pygame.mixer.get_init():
            try:
                pygame.mixer.music.stop()
            except Exception:
                pass

        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=1.0)
        self._worker_thread = None

    def is_playing(self) -> bool:
        """Return True if worker is active."""
        return self._worker_thread is not None and self._worker_thread.is_alive()

    def _run(self) -> None:
        """Background worker loop consuming sentences."""
        try:
            while not self._stop_event.is_set():
                try:
                    item = self._queue.get(timeout=0.1)
                except queue.Empty:
                    continue

                if item is None:  # Sentinel reached
                    break

                sentence = item

                def _on_started():
                    if not self._first_audio_fired:
                        self._first_audio_fired = True
                        if self._on_first_audio:
                            self._on_first_audio()
                    if self._on_sentence_start:
                        self._on_sentence_start(sentence)

                success = self.tts.speak_sentence(
                    sentence,
                    check_interrupted=self._stop_event.is_set,
                    on_started=_on_started,
                    on_audio_level=self._on_audio_level,
                )

                if not success or self._stop_event.is_set():
                    break

        except Exception as exc:
            logger.error("Error in streaming TTS worker: %s", exc)
        finally:
            self._finished_event.set()
            if not self._stop_event.is_set() and self._on_finished:
                self._on_finished()
