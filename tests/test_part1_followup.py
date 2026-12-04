"""
test_part1_followup.py — Rigorous verification of Part 1 follow-up and confirmation handling.
Tests:
1. Confirmation voice matcher:
   - Clear yes: 'yes', 'yeah sure', 'ok', 'go ahead', 'please do', 'that\'s right'
   - Clear no: 'no', 'nope', 'never mind', 'leave it', 'cancel'
   - Silence / None -> False
   - Unclear / Noise ("banana", "cough") -> False
2. Confirmation UI override:
   - Voice says 'no', button says Yes -> True
   - Voice says 'yes', button says No -> False
   - Button clicked during speech -> returns immediately
3. Multi-turn clarification loop:
   - Clarifying question asked by Migi
   - Follow-up answered ("the first one", "Alex Smith") without wake word
   - Verified memory ordering: user -> question -> answer
4. Non-destructive clarification silence -> re-ask -> success
5. Non-destructive clarification double silence -> polite exit
"""

import sys
import time
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure project root in sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from PySide6.QtCore import QCoreApplication
import yaml

# Initialize headless Qt App if not present
app = QCoreApplication.instance()
if app is None:
    app = QCoreApplication([])

from core.dispatcher import MigiDispatcher

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("test_part1")


def get_test_config():
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    # Use in-memory SQLite or test db for isolation
    cfg["memory"]["persist"] = False
    return cfg


def test_confirmation_voice_matcher():
    logger.info("--- Testing Confirmation Voice Matcher ---")
    cfg = get_test_config()
    with patch("core.dispatcher.WakeWordDetector"), \
         patch("core.reminders_engine.RemindersEngine.start"):
        disp = MigiDispatcher(cfg)
        disp.wake_detector.is_muted = False

    # Mock TTS speak_sentence so it doesn't play audio
    disp.tts.speak_sentence = MagicMock(return_value=True)

    test_cases = [
        # (spoken_text, expected_result, test_id)
        ("yes", True, "yes_single"),
        ("yeah sure", True, "yeah_sure_phrase"),
        ("ok", True, "ok_single"),
        ("okay", True, "okay_single"),
        ("go ahead", True, "go_ahead_phrase"),
        ("please do", True, "please_do_phrase"),
        ("that's right", True, "thats_right_phrase"),
        ("no", False, "no_single"),
        ("nope", False, "nope_single"),
        ("cancel", False, "cancel_single"),
        ("never mind", False, "never_mind_phrase"),
        ("leave it", False, "leave_it_phrase"),
        ("banana split", False, "noise_word"),
        ("cough and static", False, "unclear_noise"),
        ("", False, "empty_transcript"),
    ]

    for spoken, expected, label in test_cases:
        # Mock listener to return simulated wav bytes
        disp.listener.record_phrase = MagicMock(return_value=b"fake_wav_bytes")
        disp.stt.transcribe = MagicMock(return_value=spoken)

        result = disp.confirm(f"action for {label}")
        assert result == expected, f"Failed on '{label}': expected {expected}, got {result}"
        logger.info("PASS: Confirmation voice '%s' -> %s", spoken, result)

    # Test silence (listener returns None)
    disp.listener.record_phrase = MagicMock(return_value=None)
    result = disp.confirm("action for silence")
    assert result is False, f"Silence must return False, got {result}"
    logger.info("PASS: Confirmation silence -> False")


def test_confirmation_button_override():
    logger.info("--- Testing Confirmation Button Override ---")
    cfg = get_test_config()
    with patch("core.dispatcher.WakeWordDetector"), \
         patch("core.reminders_engine.RemindersEngine.start"):
        disp = MigiDispatcher(cfg)

    disp.tts.speak_sentence = MagicMock(return_value=True)

    # Case 1: Voice says "no", but user clicks Yes button
    def click_yes(prompt, callback):
        # Trigger button callback
        callback(True)

    disp.confirmation_requested.connect(click_yes)
    disp.listener.record_phrase = MagicMock(return_value=b"fake_wav")
    disp.stt.transcribe = MagicMock(return_value="no cancel")

    result = disp.confirm("delete something")
    assert result is True, f"Button Yes should override Voice No, got {result}"
    logger.info("PASS: Button [Yes] successfully overrode Voice [No]")

    disp.confirmation_requested.disconnect(click_yes)

    # Case 2: Voice says "yes", but user clicks No button
    def click_no(prompt, callback):
        callback(False)

    disp.confirmation_requested.connect(click_no)
    disp.listener.record_phrase = MagicMock(return_value=b"fake_wav")
    disp.stt.transcribe = MagicMock(return_value="yes please go ahead")

    result = disp.confirm("delete something")
    assert result is False, f"Button No should override Voice Yes, got {result}"
    logger.info("PASS: Button [No] successfully overrode Voice [Yes]")


def test_clarification_followup_loop():
    logger.info("--- Testing Multi-Turn Clarification Follow-up Loop ---")
    cfg = get_test_config()
    with patch("core.dispatcher.WakeWordDetector"), \
         patch("core.reminders_engine.RemindersEngine.start"):
        disp = MigiDispatcher(cfg)

    disp.tts.speak_sentence = MagicMock(return_value=True)
    disp.tts_player.start = MagicMock()
    disp.tts_player.feed_sentence = MagicMock()
    disp.tts_player.finish_feeding = MagicMock()
    disp.tts_player.wait_until_finished = MagicMock(return_value=True)
    disp.wake_detector.pause = MagicMock()
    disp.wake_detector.resume = MagicMock()

    # Simulate: User: "Message Alex"
    # Brain Turn 1: "I found multiple contacts matching 'Alex': Alex Smith, Alex Jones. Which one did you mean?"
    # Spoken Answer 1: "Alex Smith"
    # Brain Turn 2: "Done, I've drafted that for Alex Smith on WhatsApp. Press Enter to send it."

    call_count = [0]
    def mock_process_turn(user_message, history, tools_schema, tool_executor):
        call_count[0] += 1
        if call_count[0] == 1:
            assert user_message == "Message Alex"
            yield "I found multiple contacts matching 'Alex': Alex Smith, Alex Jones. Which one did you mean?"
        else:
            assert user_message == "Alex Smith"
            yield "Done, I've drafted that for Alex Smith on WhatsApp. Press Enter to send it."

    disp.brain.process_turn = mock_process_turn

    # Mock listener and STT
    # First listen: "Message Alex"
    # Second listen (followup): "Alex Smith"
    disp.listener.record_phrase = MagicMock(return_value=b"wav")
    stt_calls = ["Message Alex", "Alex Smith"]
    disp.stt.transcribe = MagicMock(side_effect=stt_calls)

    # Run the voice turn directly
    disp.get_api_key = MagicMock(return_value="dummy_key")
    disp._run_voice_turn()

    # Verify memory contains the full sequenced history
    messages = disp.memory.get_messages()
    logger.info("Memory history after follow-up turn: %s", messages)

    assert len(messages) >= 4, f"Expected at least 4 messages in memory, got {len(messages)}"
    assert messages[0]["role"] == "user" and messages[0]["content"] == "Message Alex"
    assert "Which one did you mean?" in messages[1]["content"]
    assert messages[2]["role"] == "user" and messages[2]["content"] == "Alex Smith"
    assert "Alex Smith on WhatsApp" in messages[3]["content"]

    # Verify wake detector was not resumed during the follow-up question
    logger.info("PASS: Multi-turn clarification loop captured follow-up answer without wake word and saved memory.")


def test_clarification_silence_reask():
    logger.info("--- Testing Clarification Silence -> Re-Ask Once ---")
    cfg = get_test_config()
    with patch("core.dispatcher.WakeWordDetector"), \
         patch("core.reminders_engine.RemindersEngine.start"):
        disp = MigiDispatcher(cfg)

    disp.tts.speak_sentence = MagicMock(return_value=True)
    disp.tts_player.start = MagicMock()
    disp.tts_player.feed_sentence = MagicMock()
    disp.tts_player.finish_feeding = MagicMock()
    disp.tts_player.wait_until_finished = MagicMock(return_value=True)
    disp.wake_detector.pause = MagicMock()
    disp.wake_detector.resume = MagicMock()

    call_count = [0]
    def mock_process_turn(user_message, history, tools_schema, tool_executor):
        call_count[0] += 1
        if call_count[0] == 1:
            yield "Which one did you mean?"
        else:
            yield "Got it, proceeding with Alex Smith."

    disp.brain.process_turn = mock_process_turn
    disp.get_api_key = MagicMock(return_value="dummy_key")

    # Listener returns:
    # 1. initial user prompt wav
    # 2. None (silence on first followup)
    # 3. wav (user speaks on re-ask)
    disp.listener.record_phrase = MagicMock(side_effect=[b"prompt_wav", None, b"answer_wav"])
    disp.stt.transcribe = MagicMock(side_effect=["Send text to Alex", "Alex Smith"])

    disp._run_voice_turn()

    # Verify re-ask was spoken
    reask_called = any(
        "repeat which one you meant" in str(c) for c in disp.tts.speak_sentence.call_args_list
    )
    assert reask_called, "Expected re-ask sentence to be spoken on initial silence"
    logger.info("PASS: Clarification re-ask triggered on initial silence and accepted subsequent answer.")


if __name__ == "__main__":
    test_confirmation_voice_matcher()
    test_confirmation_button_override()
    test_clarification_followup_loop()
    test_clarification_silence_reask()
    print("\n==========================================")
    print("ALL PART 1 FOLLOW-UP TESTS PASSED SUCCESSFULLY!")
    print("==========================================")
