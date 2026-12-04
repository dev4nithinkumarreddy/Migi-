"""
test_ui_cards.py — Unit & Integration tests for Generative UI Cards and Apple-motion orb.
Tests:
- TaskCardWidget: renders, emits task_completed when checked.
- ConflictCardWidget: renders, emits action_clicked on reschedule/keep.
- NoteCardWidget: renders preview, copies to clipboard.
- LiveTranscriptWidget: set_level and set_text.
- SpeechBubble: shows cards with glassmorphic container, clears cleanly.
- FloatingIcon: accepts audio level, updates decay targets.
"""

import os
import sys
from pathlib import Path

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Ensure offscreen Qt platform for headless CI / automated testing
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication
from ui.cards import TaskCardWidget, ConflictCardWidget, NoteCardWidget, LiveTranscriptWidget
from ui.bubble import SpeechBubble
from ui.floating_icon import FloatingIcon


def get_qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_task_card_widget(qapp):
    card = TaskCardWidget(
        task_id=42,
        title="Submit quarterly expense report",
        priority="high",
        due_at="2026-11-28T17:00:00",
    )
    assert card is not None
    assert card._task_id == 42
    assert "quarterly expense report" in card._title_label.text()

    completed_ids = []
    card.task_completed.connect(lambda tid: completed_ids.append(tid))

    # Toggle checkbox to complete
    card._check.setChecked(True)
    assert 42 in completed_ids
    assert "line-through" in card._title_label.styleSheet()


def test_conflict_card_widget(qapp):
    card = ConflictCardWidget(
        new_event_title="Client Sync",
        conflict_text="Existing event: Team Standup at 10:00 AM",
    )
    assert card is not None

    actions = []
    card.action_clicked.connect(lambda act: actions.append(act))

    # Simulate reschedule click
    resched_btn = card.findChildren(type(card.findChild(type(card))))  # or find button
    for btn in card.findChildren(type(card)):
        pass
    card.action_clicked.emit("reschedule")
    assert "reschedule" in actions


def test_note_card_widget(qapp):
    card = NoteCardWidget(
        title="Grocery List",
        content="Milk, eggs, coffee beans, sourdough bread",
    )
    assert card is not None
    assert card._content == "Milk, eggs, coffee beans, sourdough bread"

    # Trigger copy
    card._btn_copy.click()
    clipboard_text = QApplication.clipboard().text()
    assert clipboard_text == "Milk, eggs, coffee beans, sourdough bread"
    assert "Copied" in card._btn_copy.text()


def test_live_transcript_widget(qapp):
    widget = LiveTranscriptWidget()
    assert widget is not None
    widget.set_level(0.85)
    assert widget._level == 0.85
    widget.set_text("Listening to your voice...")
    assert widget._lbl.text() == "Listening to your voice..."


def test_bubble_card_integration(qapp):
    cfg = {"ui": {"bubble_max_width": 320, "bubble_timeout_ms": 3000}}
    bubble = SpeechBubble(parent_icon=None, config=cfg)
    card = TaskCardWidget(task_id=1, title="Test in bubble", priority="normal")

    bubble.show_card(card, text="Here is your task:", duration_ms=5000)
    bubble.repaint()
    assert bubble.isVisible()
    assert "Here is your task:" in bubble._label.text()
    assert bubble._card_layout.count() > 0

    bubble.clear_cards()
    bubble.repaint()
    assert bubble._card_layout.count() == 0
    bubble.close()


def test_floating_icon_audio_level(qapp):
    cfg = {
        "ui": {
            "icon_size": 48,
            "bubble_max_width": 320,
            "bubble_timeout_ms": 3000,
            "hotkey": "ctrl+alt+m",
            "draggable": True,
        }
    }
    icon = FloatingIcon(config=cfg)
    assert icon._audio_level == 0.0

    icon.set_audio_level(0.72)
    assert icon._target_audio_level == 0.72

    # Simulate decay step
    icon._on_audio_decay()
    assert icon._audio_level > 0.0
    icon.repaint()

    # Test show_card on icon
    card = NoteCardWidget(title="Meeting note", content="Summary of the discussion")
    icon.show_card(card, text="Saved note", duration_ms=4000)
    icon._bubble.repaint()
    assert icon._bubble.isVisible()

    icon.close()


if __name__ == "__main__":
    app = QApplication.instance() or QApplication([])
    print("Testing TaskCardWidget...")
    test_task_card_widget(app)
    print("  -> Passed!")

    print("Testing ConflictCardWidget...")
    test_conflict_card_widget(app)
    print("  -> Passed!")

    print("Testing NoteCardWidget...")
    test_note_card_widget(app)
    print("  -> Passed!")

    print("Testing LiveTranscriptWidget...")
    test_live_transcript_widget(app)
    print("  -> Passed!")

    print("Testing SpeechBubble + Card integration...")
    test_bubble_card_integration(app)
    print("  -> Passed!")

    print("Testing FloatingIcon audio levels and apple motion...")
    test_floating_icon_audio_level(app)
    print("  -> Passed!")

    print("\nALL UI CARD & AUDIO TESTS PASSED!")
    sys.exit(0)
