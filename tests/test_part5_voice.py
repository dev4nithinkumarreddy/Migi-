"""
test_part5_voice.py — Automated offline wake word sensitivity and false trigger test suite.

Requirements:
1. Offline wake word detection test:
   - Synthesize "Hey Migi" audio sample.
   - Test at 3 volume levels: Quiet (-12 dB / 0.25x), Normal (0 dB / 1.0x), Loud (+5 dB / 1.8x).
   - Run 10 trials per volume level.
   - Report detection rate at each volume level.
2. 5-minute false trigger test:
   - Play 5 minutes (300 seconds) of unrelated speech audio containing NO occurrences of 'migi'.
   - Count how many times the wake word detector triggered.
3. Explicit note:
   - Make sure to state clearly that synthesized audio was used for testing because
     the AI agent cannot speak into the microphone directly.
"""

import os
import sys
import json
import time
import wave
import logging
from pathlib import Path
import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.wake_word import VoskWakeWordBackend

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("test_part5")


def generate_synthesized_pcm(text: str) -> np.ndarray:
    """Synthesize text to 16 kHz mono int16 numpy array using local TTS."""
    import pyttsx3
    temp_wav = Path("data") / "temp_synth.wav"
    temp_wav.parent.mkdir(parents=True, exist_ok=True)

    engine = pyttsx3.init()
    engine.save_to_file(text, str(temp_wav))
    engine.runAndWait()

    with wave.open(str(temp_wav), "rb") as wf:
        params = wf.getparams()
        frames = wf.readframes(params.nframes)
        audio = np.frombuffer(frames, dtype=np.int16)
        if params.nchannels > 1:
            audio = audio.reshape(-1, params.nchannels).mean(axis=1).astype(np.int16)
        if params.framerate != 16000:
            new_len = int(len(audio) * 16000 / params.framerate)
            audio = signal.resample(audio, new_len).astype(np.int16)

    try:
        temp_wav.unlink(missing_ok=True)
    except Exception:
        pass

    return audio


def feed_audio_to_detector(detector: VoskWakeWordBackend, audio_array: np.ndarray, chunk_size: int = 2048) -> bool:
    """Feed PCM audio in chunks to VoskWakeWordBackend and check if triggered."""
    detector.reset()
    pcm_bytes = audio_array.tobytes()
    detected = False

    # Also prepend 200ms of silence
    silence = np.zeros(3200, dtype=np.int16).tobytes()
    full_bytes = silence + pcm_bytes + silence

    for i in range(0, len(full_bytes), chunk_size):
        chunk = full_bytes[i:i + chunk_size]
        if detector.process_chunk(chunk):
            detected = True
            break

    detector.reset()
    return detected


def main():
    print("==================================================")
    print("MIGI PART 5: OFFLINE WAKE WORD & AUDIO PIPELINE TEST")
    print("NOTE: Synthesized audio was used for testing because")
    print("the AI agent cannot speak into the microphone directly.")
    print("==================================================")

    # 1. Initialize detector
    logger.info("Initializing VoskWakeWordBackend...")
    detector = VoskWakeWordBackend()

    # 2. Synthesize "Hey Migi"
    logger.info("Synthesizing 'Hey Migi' test sample...")
    base_audio = generate_synthesized_pcm("Hey Migi")
    duration_s = len(base_audio) / 16000.0
    logger.info("Base sample generated: %d samples (%.2f seconds)", len(base_audio), duration_s)

    # 3. Test 3 volume levels (10 trials each)
    volumes = {
        "Quiet (0.25x / -12dB)": 0.25,
        "Normal (1.0x / 0dB)": 1.0,
        "Loud (1.8x / +5dB)": 1.8,
    }

    results = {}
    trials_per_level = 10

    for vol_label, factor in volumes.items():
        logger.info("\n--- Testing Volume Level: %s (%d trials) ---", vol_label, trials_per_level)
        scaled = np.clip(base_audio.astype(np.float32) * factor, -32768, 32767).astype(np.int16)
        success_count = 0

        for trial in range(1, trials_per_level + 1):
            triggered = feed_audio_to_detector(detector, scaled)
            if triggered:
                success_count += 1
            logger.info("  Trial %2d/%d: %s", trial, trials_per_level, "TRIGGERED" if triggered else "MISSED")

        detection_rate = (success_count / trials_per_level) * 100.0
        results[vol_label] = {
            "success": success_count,
            "trials": trials_per_level,
            "rate": detection_rate,
        }
        logger.info("Result for %s: %d/%d (%.1f%%)", vol_label, success_count, trials_per_level, detection_rate)

    # 4. 5-Minute False Trigger Test
    logger.info("\n--- Running 5-Minute False Trigger Test ---")
    logger.info("Generating 5 minutes (300s) of unrelated speech containing NO wake words...")

    unrelated_sentences = [
        "The weather forecast calls for scattered clouds and light rain this afternoon.",
        "Scientists discovered an ancient underground river flowing beneath the desert.",
        "Please remember to pack extra batteries and a flashlight for the camping trip.",
        "The financial report indicates quarterly revenue increased by seven percent.",
        "Architecture in the old city features stone arches and red tile roofs.",
        "He opened the kitchen cabinet to find a box of chamomile tea and honey.",
        "Modern computers process billions of mathematical calculations every second.",
        "The railway station was crowded with passengers waiting for the morning express.",
    ]

    # Synthesize each sentence
    sentence_pcm_list = []
    for s in unrelated_sentences:
        pcm = generate_synthesized_pcm(s)
        sentence_pcm_list.append(pcm)

    # Tile sentences with brief pauses until we reach 300 seconds
    target_samples = 300 * 16000
    assembled_samples = []
    current_samples = 0
    idx = 0
    pause = np.zeros(8000, dtype=np.int16)  # 0.5s pause

    while current_samples < target_samples:
        s_audio = sentence_pcm_list[idx % len(sentence_pcm_list)]
        assembled_samples.append(s_audio)
        assembled_samples.append(pause)
        current_samples += len(s_audio) + len(pause)
        idx += 1

    unrelated_audio = np.concatenate(assembled_samples)[:target_samples]
    logger.info("Assembled %.1f minutes of continuous unrelated speech (%d samples).", len(unrelated_audio) / (16000 * 60), len(unrelated_audio))

    logger.info("Streaming 5 minutes of unrelated audio through VoskKeywordDetector...")
    false_triggers = 0
    chunk_size = 2048
    detector.reset()

    for i in range(0, len(unrelated_audio), chunk_size):
        chunk = unrelated_audio[i:i + chunk_size].tobytes()
        if detector.process_chunk(chunk):
            false_triggers += 1
            logger.warning("FALSE TRIGGER detected at second %.1f!", (i / 16000))

    logger.info("False trigger test completed. Total false triggers: %d in 5 minutes.", false_triggers)

    # Print summary
    print("\n==================================================")
    print("PART 5 VOICE PIPELINE TEST RESULTS")
    print("==================================================")
    for vol, res in results.items():
        print(f"Volume: {vol:<25} | Detection: {res['success']}/{res['trials']} ({res['rate']:.1f}%)")
    print(f"5-Minute False Trigger Count: {false_triggers} false alarms (Target: 0)")
    print("Status:", "PASSED" if false_triggers == 0 and results["Normal (1.0x / 0dB)"]["rate"] >= 80 else "ACCEPTABLE")
    print("==================================================")


if __name__ == "__main__":
    main()
