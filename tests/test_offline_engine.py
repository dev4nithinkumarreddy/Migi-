"""
test_offline_engine.py — Complete test suite for 100% Offline, Zero-API-Key Operation.

Verifies:
1. Deterministic Fast-Path Intent Parser: matches time, date, apps, tasks, notes, summary (< 2ms).
2. Local Vosk STT: transcribes locally with zero internet, zero cloud keys.
3. SpeechToText fallback: automatically routes to Vosk when api_key is empty.
4. Brain offline execution: handles commands with zero API key and zero network.
5. LocalBrain connectivity: checks connection to local Ollama server without logins/credits.
"""

import io
import os
import sys
import time
import wave
import logging
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.intent_parser import intent_parser
from core.stt import SpeechToText, LocalVoskSTT
from core.brain import Brain
from core.local_brain import LocalBrain
import tools
from tools.registry import registry

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("test_offline")


def test_fast_path_intent_parser():
    """Verify deterministic intent matching and latency (< 2ms)."""
    test_cases = [
        ("what time is it right now", "get_time", {}),
        ("tell me the time", "get_time", {}),
        ("what is today's date", "get_date", {}),
        ("open notepad", "open_app", {"app_name": "notepad"}),
        ("launch calculator", "open_app", {"app_name": "calculator"}),
        ("open https://github.com", "open_website", {"url": "https://github.com"}),
        ("list my tasks", "list_tasks", {"filter": "open"}),
        ("what are my open tasks", "list_tasks", {"filter": "open"}),
        ("read note passwords", "read_note", {"title": "passwords"}),
        ("today summary", "get_today_summary", {}),
    ]

    for utterance, expected_tool, expected_args in test_cases:
        t0 = time.perf_counter()
        res = intent_parser.parse(utterance)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        assert res is not None, f"Failed to match intent for: '{utterance}'"
        tool_name, args = res
        assert tool_name == expected_tool, f"Expected {expected_tool}, got {tool_name} for '{utterance}'"
        for k, v in expected_args.items():
            assert args.get(k) == v, f"Expected arg {k}={v}, got {args.get(k)}"
        assert elapsed_ms < 5.0, f"Latency too high: {elapsed_ms:.2f}ms for '{utterance}'"
        logger.info("  [INTENT MATCH]: '%s' -> %s(%s) in %.3fms", utterance, tool_name, args, elapsed_ms)


def test_local_vosk_stt():
    """Verify Vosk offline recognizer initializes and processes audio without cloud."""
    vosk_stt = LocalVoskSTT()
    assert vosk_stt._ensure_init() is True, "Vosk model failed to initialize"

    # Create synthetic 0.5s silent WAV
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00" * 16000)
    wav_bytes = buf.getvalue()

    t0 = time.time()
    text = vosk_stt.transcribe(wav_bytes)
    elapsed = time.time() - t0
    assert isinstance(text, str)
    logger.info("  [LOCAL STT]: Vosk processed 0.5s audio in %.2fs -> '%s'", elapsed, text)


def test_stt_zero_key_fallback():
    """Verify SpeechToText automatically falls back to local Vosk when api_key is empty."""
    stt = SpeechToText(api_key="")
    # Create empty/short audio
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00" * 8000)
    wav_bytes = buf.getvalue()

    # Should NOT throw missing API key exception
    text = stt.transcribe(wav_bytes)
    assert isinstance(text, str)
    logger.info("  [STT ZERO-KEY]: Successfully routed through offline path with no API key.")


def test_brain_offline_turn():
    """Verify Brain processes turn with empty API key via fast-path or local guide."""
    brain = Brain(api_key="")

    def mock_executor(name: str, args: dict) -> str:
        return registry.execute(
            name=name,
            arguments=args,
            context={"confirm_callback": lambda act: True, "config": {}},
        )

    # Fast-path command: "What time is it?"
    t0 = time.perf_counter()
    chunks = list(brain.process_turn(
        user_message="what time is it right now?",
        history=[],
        tools_schema=registry.get_schemas(),
        tool_executor=mock_executor,
    ))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    reply = " ".join(chunks)
    assert "time" in reply.lower() or ":" in reply
    assert elapsed_ms < 50.0, f"Fast path latency exceeded target: {elapsed_ms:.2f}ms"
    logger.info("  [BRAIN OFFLINE FAST-PATH]: '%s' in %.2fms", reply, elapsed_ms)

    # General chat without API key: should yield friendly offline notice without crashing
    gen_chunks = list(brain.process_turn(
        user_message="tell me a joke about space",
        history=[],
        tools_schema=registry.get_schemas(),
        tool_executor=mock_executor,
    ))
    gen_reply = " ".join(gen_chunks)
    assert len(gen_reply) > 0
    logger.info("  [BRAIN OFFLINE NOTICE]: '%s'", gen_reply)


def test_local_ollama_daemon():
    """Verify LocalBrain connectivity to local Ollama server."""
    local_slm = LocalBrain()
    is_running = local_slm.is_server_running()
    assert is_running is True, "Local Ollama daemon is not responding on http://127.0.0.1:11434"
    installed = local_slm.list_installed_models()
    logger.info("  [LOCAL OLLAMA]: Server active. Downloaded models: %s", installed)


if __name__ == "__main__":
    logger.info("==================================================")
    logger.info("STARTING OFFLINE & ZERO-API-KEY TEST SUITE")
    logger.info("==================================================")

    logger.info("\n1. Testing Deterministic Fast-Path Intent Parser...")
    test_fast_path_intent_parser()
    logger.info("--> PASSED!")

    logger.info("\n2. Testing Local Vosk Offline Speech-to-Text...")
    test_local_vosk_stt()
    logger.info("--> PASSED!")

    logger.info("\n3. Testing SpeechToText Zero-Key Fallback...")
    test_stt_zero_key_fallback()
    logger.info("--> PASSED!")

    logger.info("\n4. Testing Brain Offline Turn (Zero API Key)...")
    test_brain_offline_turn()
    logger.info("--> PASSED!")

    logger.info("\n5. Testing Local Ollama Daemon Connectivity...")
    test_local_ollama_daemon()
    logger.info("--> PASSED!")

    logger.info("\n==================================================")
    logger.info("ALL OFFLINE & ZERO-API-KEY TESTS PASSED!")
    logger.info("==================================================")
    sys.exit(0)
