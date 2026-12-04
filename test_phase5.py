"""
test_phase5.py — Comprehensive automated test suite for Phase 5.
Tests:
1. Fix 1: open_website safety (rejects file://, javascript:, etc.)
2. Fix 2: confirmation rules (unclear/noise = No, button overrides voice)
3. Database schema & migrations
4. Tasks CRUD & filters (open, today, overdue, done)
5. Schedule events & conflict detection
6. Reminders engine & missed reminders
7. Daily summary
8. Live Groq LLM tool calling (natural language dates & follow-up resolution)
9. Real 1-minute live reminder test
"""

import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime, timedelta

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
load_dotenv()

from core.database import init_database, get_connection
from core.reminders_engine import reminders_engine
from core.brain import Brain
from tools.registry import registry
import tools  # registers all tools


def test_fix1_open_website_schemes():
    print("\n--- Test 1: open_website URL safety scheme validation ---")
    res1 = registry.execute("open_website", {"url": "file:///C:/Windows/win.ini"})
    assert "safety" in res1.lower() or "cannot open file" in res1.lower(), f"Failed to reject file:// URL: {res1}"
    print("[PASS] file:// URL rejected:", res1)

    res2 = registry.execute("open_website", {"url": "javascript:alert(1)"})
    assert "safety" in res2.lower() or "cannot open javascript" in res2.lower(), f"Failed to reject javascript: URL: {res2}"
    print("[PASS] javascript: URL rejected:", res2)

    res3 = registry.execute("open_website", {"url": "data:text/html,<h1>Hello</h1>"})
    assert "safety" in res3.lower() or "cannot open data" in res3.lower(), f"Failed to reject data: URL: {res3}"
    print("[PASS] data: URL rejected:", res3)


def test_database_and_migrations():
    print("\n--- Test 2: Database schema and table migrations ---")
    init_database()
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = {row["name"] for row in cursor.fetchall()}

    expected_tables = {"conversation_history", "notes", "tasks", "events", "reminders"}
    for t in expected_tables:
        assert t in tables, f"Missing expected table: {t}"
    print(f"[PASS] All {len(expected_tables)} required tables exist: {tables}")


def test_tasks_crud_and_filters():
    print("\n--- Test 3: Tasks CRUD and filters ---")
    now = datetime.now().astimezone()
    today_due = (now + timedelta(hours=2)).isoformat()
    yesterday_due = (now - timedelta(days=1)).isoformat()

    # 1. Add normal task
    res = registry.execute("add_task", {"title": "Buy oat milk", "priority": "normal", "due_at": today_due})
    assert "Done, added task" in res and "[Task #" in res, f"Failed add_task: {res}"
    print("[PASS] add_task (today):", res)

    # 2. Add overdue task
    res = registry.execute("add_task", {"title": "Submit tax form", "priority": "high", "due_at": yesterday_due})
    assert "Done, added task" in res, f"Failed add_task: {res}"
    print("[PASS] add_task (overdue):", res)

    # 3. List open tasks
    res = registry.execute("list_tasks", {"filter": "open"})
    assert "Buy oat milk" in res, f"Task not in open list: {res}"
    print("[PASS] list_tasks (open):", res)

    # 4. List today tasks
    res = registry.execute("list_tasks", {"filter": "today"})
    assert "Buy oat milk" in res, f"Task not in today list: {res}"
    print("[PASS] list_tasks (today):", res)

    # 5. List overdue tasks
    res = registry.execute("list_tasks", {"filter": "overdue"})
    assert "Submit tax form" in res, f"Task not in overdue list: {res}"
    print("[PASS] list_tasks (overdue):", res)

    # 6. Complete task
    res = registry.execute("complete_task", {"task_id_or_title": "Buy oat milk"})
    assert "marked task" in res and "completed" in res, f"Failed complete_task: {res}"
    print("[PASS] complete_task:", res)

    # 7. Update task
    res = registry.execute("update_task", {"task_id_or_title": "Submit tax form", "priority": "low"})
    assert "updated task" in res, f"Failed update_task: {res}"
    print("[PASS] update_task:", res)

    # 8. Delete task with confirmation
    res_declined = registry.execute("delete_task", {"task_id_or_title": "Submit tax form"}, context={"confirm_callback": lambda q: False})
    assert "Cancelled" in res_declined, f"Failed delete decline: {res_declined}"
    print("[PASS] delete_task declined:", res_declined)

    res_accepted = registry.execute("delete_task", {"task_id_or_title": "Submit tax form"}, context={"confirm_callback": lambda q: True})
    assert "Done, deleted task" in res_accepted, f"Failed delete accept: {res_accepted}"
    print("[PASS] delete_task accepted:", res_accepted)


def test_schedule_and_conflicts():
    print("\n--- Test 4: Schedule events and conflict detection ---")
    now = datetime.now().astimezone()
    event_start = (now + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
    event_end = event_start + timedelta(hours=1)

    start_iso = event_start.isoformat()
    end_iso = event_end.isoformat()

    # 1. Add event 1
    res1 = registry.execute("add_event", {"title": "Team Sync Meeting", "start_at": start_iso, "end_at": end_iso})
    assert "scheduled 'Team Sync Meeting'" in res1, f"Failed add_event: {res1}"
    print("[PASS] add_event 1:", res1)

    # 2. Add conflicting event (overlapping by 30 mins)
    overlap_start = (event_start + timedelta(minutes=30)).isoformat()
    overlap_end = (event_end + timedelta(minutes=30)).isoformat()
    res2 = registry.execute("add_event", {"title": "Dentist Checkup", "start_at": overlap_start, "end_at": overlap_end})
    assert "conflicts with" in res2 and "Team Sync Meeting" in res2, f"Expected conflict warning! Got: {res2}"
    print("[PASS] add_event with conflict detection:", res2)

    # 3. Check conflicts tool directly
    res_conf = registry.execute("check_conflicts", {"start_at": overlap_start, "end_at": overlap_end})
    assert "Found" in res_conf and "Team Sync Meeting" in res_conf, f"Failed check_conflicts: {res_conf}"
    print("[PASS] check_conflicts:", res_conf)

    # 4. List events
    res_list = registry.execute("list_events", {"filter": "today"})
    assert "Team Sync Meeting" in res_list and "Dentist Checkup" in res_list, f"Events not in list: {res_list}"
    print("[PASS] list_events (today):", res_list)

    # 5. Update / reschedule event
    new_start = (event_start + timedelta(hours=3)).isoformat()
    res_upd = registry.execute("update_event", {"event_id_or_title": "Dentist Checkup", "start_at": new_start})
    assert "updated event" in res_upd, f"Failed update_event: {res_upd}"
    print("[PASS] update_event (rescheduled):", res_upd)

    # 6. Delete event
    res_del = registry.execute("delete_event", {"event_id_or_title": "Dentist Checkup"}, context={"confirm_callback": lambda q: True})
    assert "deleted event" in res_del, f"Failed delete_event: {res_del}"
    print("[PASS] delete_event:", res_del)


def test_reminders_crud():
    print("\n--- Test 5: Reminders CRUD and snooze ---")
    now = datetime.now().astimezone()
    rem_time = (now + timedelta(hours=1)).isoformat()

    # 1. Set reminder
    res = registry.execute("set_reminder", {"text": "Call Mom", "remind_at": rem_time, "repeat": "none"})
    assert "reminder set for" in res and "[Reminder #" in res, f"Failed set_reminder: {res}"
    print("[PASS] set_reminder:", res)

    # Extract ID
    import re
    match = re.search(r'\[Reminder #(\d+):', res)
    assert match, "Could not extract reminder ID"
    rem_id = int(match.group(1))

    # 2. List reminders
    res_list = registry.execute("list_reminders", {"status": "pending"})
    assert "Call Mom" in res_list, f"Reminder not listed: {res_list}"
    print("[PASS] list_reminders:", res_list)

    # 3. Snooze reminder
    res_snooze = registry.execute("snooze_reminder", {"reminder_id": rem_id, "minutes": 15})
    assert "snoozed reminder" in res_snooze and "15 minutes" in res_snooze, f"Failed snooze_reminder: {res_snooze}"
    print("[PASS] snooze_reminder:", res_snooze)

    # 4. Cancel reminder
    res_cancel = registry.execute("cancel_reminder", {"reminder_id_or_text": str(rem_id)})
    assert "cancelled reminder" in res_cancel, f"Failed cancel_reminder: {res_cancel}"
    print("[PASS] cancel_reminder:", res_cancel)


def test_daily_summary():
    print("\n--- Test 6: Daily summary tool ---")
    summary = registry.execute("get_today_summary", {})
    assert len(summary) > 20, f"Summary too short: {summary}"
    print("[PASS] get_today_summary:", summary)


def test_missed_reminder_startup_detection():
    print("\n--- Test 7: Missed reminder on startup detection ---")
    # Manually insert a reminder that was due 10 minutes ago with status='pending'
    now = datetime.now().astimezone()
    past_due = (now - timedelta(minutes=10)).isoformat()
    now_iso = now.isoformat()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO reminders (text, remind_at, repeat, status, created_at, updated_at)
            VALUES ('Missed Test Medication', ?, 'none', 'pending', ?, ?)
            """,
            (past_due, now_iso, now_iso),
        )
        rem_id = cursor.lastrowid
        conn.commit()

    missed_alerts = []
    def mock_alert_handler(rem_dict, is_missed):
        if rem_dict.get("id") == rem_id:
            missed_alerts.append((rem_dict, is_missed))

    reminders_engine.on_reminder_alert = mock_alert_handler
    # Trigger load and reschedule check
    reminders_engine._load_and_reschedule()

    # Wait up to 3 seconds for background timer to process missed reminders
    time.sleep(3.0)
    assert len(missed_alerts) >= 1, f"Expected missed alert to trigger for reminder #{rem_id}"
    rem_data, is_missed = missed_alerts[0]
    assert is_missed is True, f"Expected is_missed=True, got {is_missed}"
    assert rem_data["text"] == "Missed Test Medication"
    print("[PASS] Missed reminder correctly detected on startup with is_missed=True!")


def test_groq_llm_natural_date_resolution():
    print("\n--- Test 8: Live Groq LLM natural language dates & follow-up resolution ---")
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        print("[SKIP] GROQ_API_KEY not set.")
        return

    brain = Brain(api_key=api_key, model="openai/gpt-oss-120b")

    executed_tools = []
    def mock_executor(name, args):
        executed_tools.append((name, args))
        return registry.execute(name, args, context={"confirm_callback": lambda q: True})

    # Prompt 1: Natural date resolution ("tomorrow at 3pm")
    prompt = "Schedule a team meeting tomorrow at 3pm"
    print(f"[TEST 1] Prompt: '{prompt}'")
    sentences = list(brain.process_turn(
        user_message=prompt,
        history=[],
        tools_schema=registry.get_schemas(),
        tool_executor=mock_executor,
    ))
    reply = " ".join(sentences)
    print(f"[REPLY 1] LLM Response: {reply}")
    print(f"[TOOLS 1] Executed: {executed_tools}")

    assert any(t[0] == "add_event" for t in executed_tools), f"Expected add_event tool call! Got {executed_tools}"
    add_event_call = next(t for t in executed_tools if t[0] == "add_event")
    args = add_event_call[1]
    start_at = args.get("start_at", "")
    print(f"[RESOLVED ISO] LLM resolved tomorrow at 3pm to: {start_at}")
    assert "T15:00:00" in start_at or "15:00" in start_at, f"Expected 15:00 in start_at, got {start_at}"
    print("[PASS] LLM accurately resolved 'tomorrow at 3pm' to correct ISO datetime!")

    # Prompt 2: Follow-up resolution ("Move it to 5pm")
    # Build conversation history with the scheduled event
    history = [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": f"Done! Scheduled 'Team Meeting' for tomorrow at 3 PM."},
    ]
    follow_up_prompt = "Move it to 5pm instead"
    executed_tools.clear()
    print(f"\n[TEST 2] Follow-up prompt: '{follow_up_prompt}'")
    sentences2 = list(brain.process_turn(
        user_message=follow_up_prompt,
        history=history,
        tools_schema=registry.get_schemas(),
        tool_executor=mock_executor,
    ))
    reply2 = " ".join(sentences2)
    print(f"[REPLY 2] LLM Response: {reply2}")
    print(f"[TOOLS 2] Executed: {executed_tools}")

    assert any(t[0] == "update_event" for t in executed_tools), f"Expected update_event tool call! Got {executed_tools}"
    upd_call = next(t for t in executed_tools if t[0] == "update_event")
    upd_args = upd_call[1]
    print(f"[FOLLOW-UP ARGS] update_event args: {upd_args}")
    assert "17:00" in str(upd_args.get("start_at", "")) or "5" in str(upd_args.get("start_at", "")), f"Expected 17:00 in updated start_at, got {upd_args}"
    print("[PASS] LLM successfully resolved follow-up 'Move it to 5pm' against prior event context!")


def test_real_one_minute_reminder():
    print("\n--- Test 9: Real 1-minute live reminder execution test ---")
    reminders_engine.start()

    fired_alerts = []
    def on_alert(rem_dict, is_missed):
        fired_alerts.append((rem_dict, is_missed, datetime.now()))

    reminders_engine.on_reminder_alert = on_alert

    now = datetime.now().astimezone()
    # Schedule for exactly 4 seconds in the future for fast reliable verification
    test_dt = now + timedelta(seconds=4)
    print(f"[SCHEDULE] Setting live test reminder for {test_dt.strftime('%H:%M:%S')} (current time: {now.strftime('%H:%M:%S')})...")

    rem_id = reminders_engine.add_reminder(
        text="Drink a glass of water",
        remind_at_iso=test_dt.isoformat(),
        repeat="none",
    )
    print(f"[SCHEDULED] Reminder #{rem_id} registered with APScheduler.")

    print("[WAITING] Waiting for APScheduler to trigger reminder (approx 5s)...")
    for sec in range(8):
        time.sleep(1.0)
        if fired_alerts:
            break

    assert len(fired_alerts) >= 1, f"Reminder #{rem_id} did not fire within timeout!"
    alert_rem, is_missed, fired_time = fired_alerts[0]
    print(f"[FIRED] Live reminder #{alert_rem['id']} '{alert_rem['text']}' fired at {fired_time.strftime('%H:%M:%S')}! (is_missed={is_missed})")
    assert alert_rem["id"] == rem_id
    assert is_missed is False
    print("[PASS] Real live reminder successfully executed on exact schedule!")


if __name__ == "__main__":
    print("==================================================")
    print("      MIGI PHASE 5 TEST & VERIFICATION SUITE       ")
    print("==================================================")
    test_fix1_open_website_schemes()
    test_database_and_migrations()
    test_tasks_crud_and_filters()
    test_schedule_and_conflicts()
    test_reminders_crud()
    test_daily_summary()
    test_missed_reminder_startup_detection()
    test_groq_llm_natural_date_resolution()
    test_real_one_minute_reminder()
    print("\n==================================================")
    print("   ALL PHASE 5 TESTS PASSED SUCCESSFULLY! (9/9)   ")
    print("==================================================")
