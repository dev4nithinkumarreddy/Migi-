"""
test_phase4.py — Unit and integration tests for Phase 4 tools, registry, sandboxing, and confirmation logic.
"""

import os
import sys
import json
import sqlite3
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from tools.registry import registry
import tools  # registers all tools
from core.brain import Brain
from dotenv import load_dotenv

load_dotenv()

def test_registry_schemas():
    schemas = registry.get_schemas()
    assert len(schemas) >= 10, f"Expected at least 10 tools, found {len(schemas)}"
    tool_names = [s["function"]["name"] for s in schemas]
    print(f"[PASS] Registered tools ({len(schemas)}):", tool_names)
    expected = ["get_time", "get_date", "create_folder", "create_file", "read_file", "append_to_file", "list_folder", "open_app", "open_website", "close_app", "add_note", "list_notes", "search_notes", "read_note", "delete_note"]
    for exp in expected:
        assert exp in tool_names, f"Missing tool: {exp}"
    print("[PASS] All expected tools present in registry.")


def test_time_tools():
    time_res = registry.execute("get_time", {})
    assert "The current time is" in time_res, f"Unexpected get_time: {time_res}"
    print("[PASS] get_time:", time_res)

    date_res = registry.execute("get_date", {})
    assert "Today is" in date_res, f"Unexpected get_date: {date_res}"
    print("[PASS] get_date:", date_res)


def test_files_sandboxing():
    allowed_root = Path("C:/Users/chitt/Documents/Migi").resolve()
    allowed_root.mkdir(parents=True, exist_ok=True)

    # 1. Traversal attempt
    res = registry.execute("create_file", {"file_name": "../../escape.txt", "content": "bad"})
    assert "Access denied" in res or "outside allowed folder" in res, f"Failed to block traversal: {res}"
    print("[PASS] Path traversal blocked:", res)

    # 2. Create file inside sandbox
    test_file = "test_phase4_file.txt"
    full_path = allowed_root / test_file
    if full_path.exists():
        full_path.unlink()

    res = registry.execute("create_file", {"file_name": test_file, "content": "Hello Migi Phase 4!"})
    assert "Done, created file" in res, f"Failed create_file: {res}"
    assert full_path.exists()
    print("[PASS] create_file:", res)

    # 3. Read file
    res = registry.execute("read_file", {"file_name": test_file})
    assert "Hello Migi Phase 4!" in res, f"Failed read_file: {res}"
    print("[PASS] read_file:", res)

    # 4. Append to file
    res = registry.execute("append_to_file", {"file_name": test_file, "content": "Line 2 appended."})
    assert "Done, appended" in res, f"Failed append: {res}"
    content = full_path.read_text(encoding="utf-8")
    assert "Line 2 appended." in content
    print("[PASS] append_to_file:", res)

    # 5. Overwrite file with decline confirmation
    res = registry.execute("create_file", {"file_name": test_file, "content": "New content"}, context={"confirm_callback": lambda q: False})
    assert "Cancelled" in res or "declined" in res, f"Failed overwrite cancellation: {res}"
    print("[PASS] Overwrite file declined:", res)

    # 6. Overwrite file with accept confirmation
    res = registry.execute("create_file", {"file_name": test_file, "content": "New confirmed content"}, context={"confirm_callback": lambda q: True})
    assert "Done, created file" in res, f"Failed overwrite accept: {res}"
    assert full_path.read_text(encoding="utf-8") == "New confirmed content"
    print("[PASS] Overwrite file accepted:", res)

    # 7. List folder
    res = registry.execute("list_folder", {"folder_name": ""})
    assert test_file in res, f"test_file not in folder list: {res}"
    print("[PASS] list_folder:", res)

    # Clean up
    if full_path.exists():
        full_path.unlink()


def test_notes_crud_and_confirmation():
    # 1. Add note
    res = registry.execute("add_note", {"title": "Test Milk Note", "content": "Buy 2 liters of almond milk"})
    assert "Done, saved note" in res, f"Failed add_note: {res}"
    print("[PASS] add_note:", res)

    # 2. Search notes
    res = registry.execute("search_notes", {"query": "almond"})
    assert "Test Milk Note" in res, f"Failed search_notes: {res}"
    print("[PASS] search_notes:", res)

    # 3. Read note
    res = registry.execute("read_note", {"title_or_id": "Test Milk Note"})
    assert "Buy 2 liters of almond milk" in res, f"Failed read_note: {res}"
    print("[PASS] read_note:", res)

    # 4. Delete note with decline confirmation
    res = registry.execute("delete_note", {"title_or_id": "Test Milk Note"}, context={"confirm_callback": lambda q: False})
    assert "Cancelled" in res, f"Failed delete decline: {res}"
    print("[PASS] delete_note declined:", res)

    # 5. Delete note with accept confirmation
    res = registry.execute("delete_note", {"title_or_id": "Test Milk Note"}, context={"confirm_callback": lambda q: True})
    assert "Done, deleted note" in res, f"Failed delete accept: {res}"
    print("[PASS] delete_note accepted:", res)


def test_apps_allowlist():
    # Unknown app rejection
    res = registry.execute("open_app", {"app_name": "malicious_virus_tool"})
    assert "not in the allowlist" in res, f"Failed allowlist check: {res}"
    print("[PASS] open_app disallowed rejection:", res)

    # Close app confirmation decline
    res = registry.execute("close_app", {"app_name": "notepad"}, context={"confirm_callback": lambda q: False})
    assert "Cancelled" in res, f"Failed close_app decline: {res}"
    print("[PASS] close_app confirmation declined:", res)


def test_groq_llm_tool_calling():
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        print("[SKIP] GROQ_API_KEY not set. Skipping live Groq test.")
        return

    brain = Brain(api_key=api_key, model="qwen/qwen3.8-27b")

    executed_tools = []
    def mock_executor(name, args):
        executed_tools.append((name, args))
        return registry.execute(name, args, context={"confirm_callback": lambda q: True})

    # Test 1: Ask for time
    prompt = "What time is it right now on my PC?"
    print(f"\n[TEST] Testing LLM tool call for prompt: '{prompt}'")
    sentences = list(brain.process_turn(
        user_message=prompt,
        history=[],
        tools_schema=registry.get_schemas(),
        tool_executor=mock_executor,
    ))
    reply = " ".join(sentences)
    print(f"[REPLY] LLM Spoken Reply: {reply}")
    print(f"[TOOLS] Executed: {executed_tools}")
    assert any(t[0] == "get_time" for t in executed_tools), f"Expected get_time tool call! Got {executed_tools}"
    print("[PASS] Live Groq successfully called get_time tool!")

    # Test 2: Ask to add a note
    executed_tools.clear()
    prompt = "Add a note titled Groceries with content eggs and butter"
    print(f"\n[TEST] Testing LLM tool call for prompt: '{prompt}'")
    sentences = list(brain.process_turn(
        user_message=prompt,
        history=[],
        tools_schema=registry.get_schemas(),
        tool_executor=mock_executor,
    ))
    reply = " ".join(sentences)
    print(f"[REPLY] LLM Spoken Reply: {reply}")
    print(f"[TOOLS] Executed: {executed_tools}")
    assert any(t[0] == "add_note" for t in executed_tools), f"Expected add_note tool call! Got {executed_tools}"
    print("[PASS] Live Groq successfully called add_note tool!")


if __name__ == "__main__":
    print("=== Running Phase 4 Verification Tests ===")
    test_registry_schemas()
    test_time_tools()
    test_files_sandboxing()
    test_notes_crud_and_confirmation()
    test_apps_allowlist()
    test_groq_llm_tool_calling()
    print("\n=== ALL PHASE 4 UNIT & INTEGRATION TESTS PASSED! ===")
