"""
listener.py — Microphone recording with WebRTC Voice Activity Detection (VAD).

Records audio at 16kHz mono 16-bit PCM using sounddevice.
Uses webrtcvad to detect human speech:
- 30ms frames (480 samples / 960 bytes)
- ~300ms pre-roll buffer to preserve word beginnings
- ~800ms silence auto-stop after speech starts
- Ignores audio clips with less than ~300ms of speech (coughs, clicks)
- Enforces max duration (15s) and initial silence timeout (6s)
"""

import io
import time
import wave
import logging
from collections import deque
from typing import Optional, Callable

import sounddevice as sd
import webrtcvad

logger = logging.getLogger("migi.listener")


class AudioListener:
    """Records microphone audio using WebRTC VAD auto-stop."""

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        vad_aggressiveness: int = 2,
        silence_duration: float = 0.8,
        min_speech_duration: float = 0.3,
        pre_roll_duration: float = 0.3,
        max_duration: float = 15.0,
        initial_timeout: float = 6.0,
    ):
        self.sample_rate = sample_rate
        self.channels = channels
        self.vad_aggressiveness = vad_aggressiveness
        self.silence_duration = silence_duration
        self.min_speech_duration = min_speech_duration
        self.pre_roll_duration = pre_roll_duration
        self.max_duration = max_duration
        self.initial_timeout = initial_timeout
        self._is_recording = False
        self._stop_requested = False

        # WebRTC VAD requires 10, 20, or 30ms frames at 8/16/32/48kHz
        # For 16kHz: 30ms = 480 samples = 960 bytes
        self.frame_duration_ms = 30
        self.samples_per_frame = int(self.sample_rate * (self.frame_duration_ms / 1000.0))
        self.bytes_per_frame = self.samples_per_frame * 2  # 16-bit = 2 bytes/sample

        # Pre-roll queue length (e.g. 300ms / 30ms = 10 frames)
        self.pre_roll_frames = max(1, int(self.pre_roll_duration / (self.frame_duration_ms / 1000.0)))
        # Silence frames needed to trigger stop (e.g. 800ms / 30ms = ~27 frames)
        self.silence_frames_needed = max(1, int(self.silence_duration / (self.frame_duration_ms / 1000.0)))
        # Minimum speech frames required (e.g. 300ms / 30ms = 10 frames)
        self.min_speech_frames_needed = max(1, int(self.min_speech_duration / (self.frame_duration_ms / 1000.0)))

        self.vad = webrtcvad.Vad(self.vad_aggressiveness)

    def record_phrase(
        self,
        on_speech_start: Optional[Callable[[], None]] = None,
        on_audio_level: Optional[Callable[[float], None]] = None,
        check_cancelled: Optional[Callable[[], bool]] = None,
        initial_timeout: Optional[float] = None,
        max_duration: Optional[float] = None,
    ) -> Optional[bytes]:
        """
        Record audio from microphone using WebRTC VAD.
        Returns WAV bytes if speech was captured, or None if cancelled/silent.
        """
        self._is_recording = True
        self._stop_requested = False

        effective_initial_timeout = initial_timeout if initial_timeout is not None else self.initial_timeout
        effective_max_duration = max_duration if max_duration is not None else self.max_duration

        pre_roll_buffer = deque(maxlen=self.pre_roll_frames)
        speech_chunks = []
        speech_started = False
        consecutive_silence_count = 0
        total_speech_frames = 0
        start_time = time.time()

        logger.info(
            "LISTENER: Opening microphone stream (aggressiveness: %d, frame: %dms, initial_timeout: %.1fs, max_duration: %.1fs)",
            self.vad_aggressiveness,
            self.frame_duration_ms,
            effective_initial_timeout,
            effective_max_duration,
        )

        try:
            with sd.RawInputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
                blocksize=self.samples_per_frame,
            ) as stream:
                logger.info("LISTENER: Microphone stream opened successfully.")
                while not self._stop_requested:
                    if check_cancelled and check_cancelled():
                        logger.info("LISTENER: Recording cancelled externally.")
                        return None

                    pcm_data, overflowed = stream.read(self.samples_per_frame)
                    if overflowed:
                        logger.debug("Microphone buffer overflowed.")

                    raw_frame = bytes(pcm_data)
                    if len(raw_frame) != self.bytes_per_frame:
                        continue

                    if on_audio_level:
                        import numpy as np
                        samples = np.frombuffer(raw_frame, dtype=np.int16)
                        rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))
                        lvl = min(1.0, max(0.0, rms / 6000.0))
                        try:
                            on_audio_level(lvl)
                        except Exception:
                            pass

                    # Check voice activity using WebRTC VAD
                    is_speech = self.vad.is_speech(raw_frame, self.sample_rate)
                    now = time.time()
                    elapsed = now - start_time

                    if not speech_started:
                        pre_roll_buffer.append(raw_frame)
                        if is_speech:
                            total_speech_frames += 1
                            # Require at least 2 consecutive speech frames to avoid micro-clicks
                            if total_speech_frames >= 2:
                                speech_started = True
                                logger.info("VAD EVENT: Speech onset detected (pre-roll: %d frames)!", len(pre_roll_buffer))
                                # Prepend pre-roll buffer so starting syllables are not clipped
                                speech_chunks.extend(pre_roll_buffer)
                                if on_speech_start:
                                    on_speech_start()
                        else:
                            total_speech_frames = 0
                            if elapsed >= effective_initial_timeout:
                                logger.info("VAD EVENT: Initial timeout reached (%.1fs) with no speech.", effective_initial_timeout)
                                return None
                    else:
                        # Speech has started — append frame
                        speech_chunks.append(raw_frame)

                        if is_speech:
                            total_speech_frames += 1
                            consecutive_silence_count = 0
                        else:
                            consecutive_silence_count += 1
                            # Stop when silence exceeds ~800ms
                            if consecutive_silence_count >= self.silence_frames_needed:
                                logger.info(
                                    "WebRTC VAD: Silence detected (%d silent frames, ~%.2fs). Auto-stopping.",
                                    consecutive_silence_count,
                                    consecutive_silence_count * (self.frame_duration_ms / 1000.0),
                                )
                                break

                    # Enforce max duration limit
                    if elapsed >= effective_max_duration:
                        logger.info("VAD: Max recording duration reached (%.1fs).", effective_max_duration)
                        break

        except Exception as exc:
            logger.error("Error during VAD audio recording: %s", exc, exc_info=True)
            return None
        finally:
            self._is_recording = False
            logger.info("LISTENER: Closed microphone stream.")

        if not speech_started or total_speech_frames < self.min_speech_frames_needed:
            logger.info("Recording discarded: insufficient speech frames (%d < %d).", total_speech_frames, self.min_speech_frames_needed)
            return None

        # Build WAV bytes in memory
        raw_pcm = b"".join(speech_chunks)
        wav_buffer = io.BytesIO()
        with wave.open(wav_buffer, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(raw_pcm)

        wav_bytes = wav_buffer.getvalue()
        logger.info(
            "Captured %d bytes of speech WAV (~%.2fs total, %d speech frames).",
            len(wav_bytes),
            len(raw_pcm) / (self.sample_rate * 2),
            total_speech_frames,
        )
        return wav_bytes

    def stop(self) -> None:
        """Signal recording loop to stop."""
        self._stop_requested = True
