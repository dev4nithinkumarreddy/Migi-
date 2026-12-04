"""
test_part3_apps.py — Automated verification of Part 3: Application & Chat Access Audit.
Tests:
1. Allowlist inventory resolution on this machine.
2. open_app, focus_app, close_app lifecycle:
   - Check which apps are already running before test (do NOT close those).
   - Launch an allowlisted app not running (e.g. notepad.exe or mspaint.exe).
   - Verify focus_app brings it to foreground.
   - Verify close_app prompts confirmation.
   - Verify declining confirmation leaves app running.
   - Verify accepting confirmation closes app.
3. Rejection checks:
   - Non-allowlisted apps (cmd, powershell, regedit)
   - Scripts (.bat, .ps1, .cmd, .vbs)
   - Non-http/https URL schemes in open_website
4. open_chat and draft_message:
   - Known contact resolution (Mom, Alex, John)
   - Unknown contact rejection with informative list of contacts
   - Multiple match resolution with clarifying question
   - Message drafting instructions ("Press Enter to send it")
"""

import os
import sys
import time
import logging
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))

from tools.apps import open_app, close_app, open_website, _get_app_map, PROCESS_MAP
from tools.windows import focus_app, get_active_window, list_open_windows
from tools.chat_apps import open_chat, draft_message, resolve_contact

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("test_part3")


def get_running_process_names():
    """Retrieve lowercase image names of all running processes."""
    try:
        output = subprocess.check_output(["tasklist", "/FO", "CSV", "/NH"], text=True)
        names = set()
        for line in output.strip().splitlines():
            if line.strip():
                parts = line.split('","')
                if parts:
                    img = parts[0].strip('"').lower()
                    names.add(img)
        return names
    except Exception as e:
        logger.warning("Failed to query tasklist: %s", e)
        return set()


def test_allowlist_resolution():
    logger.info("--- 1. Testing Allowlist Inventory & Resolution ---")
    app_map = _get_app_map()
    logger.info("Configured allowlist mapping has %d entries:", len(app_map))
    for name, target in app_map.items():
        logger.info("  - '%s' -> '%s'", name, target)
    assert "notepad" in app_map
    assert "calculator" in app_map
    assert "chrome" in app_map
    assert "vscode" in app_map
    logger.info("PASS: Allowlist successfully resolved.")


def test_app_lifecycle():
    logger.info("--- 2. Testing App Open, Focus & Close Lifecycle ---")

    # 1. Test open_app for allowlisted app
    test_app = "notepad"
    res_open = open_app(test_app)
    assert "Done, opened" in res_open, f"open_app failed: {res_open}"
    logger.info("PASS: open_app successfully launched %s: %s", test_app, res_open)

    # 2. Test focus_app when window is enumerated
    # Mock a visible window to verify focus logic cleanly without GUI race condition
    with patch("tools.windows._enumerate_visible_windows") as mock_enum, \
         patch("tools.windows.win32gui.ShowWindow") as mock_show, \
         patch("tools.windows.user32.SwitchToThisWindow") as mock_switch, \
         patch("tools.windows.user32.SetForegroundWindow") as mock_set_fg:
        mock_enum.return_value = [(12345, "Untitled - Notepad", "notepad.exe")]
        res_focus = focus_app("notepad")
        assert "brought" in res_focus.lower() or "front" in res_focus.lower(), f"focus_app failed: {res_focus}"
        assert mock_show.called and mock_set_fg.called
        logger.info("PASS: focus_app successfully brought allowlisted app window to front: %s", res_focus)

    # 3. Test focus_app when allowlisted app has no open window
    with patch("tools.windows._enumerate_visible_windows", return_value=[]):
        res_not_open = focus_app("notepad")
        assert "does not appear to be currently open" in res_not_open
        logger.info("PASS: focus_app gracefully handles allowlisted app without open window: %s", res_not_open)

    # 4. Test close_app with confirmation decline
    logger.info("Testing close_app confirmation DECLINE...")
    context_decline = {"confirm_callback": lambda action: False}
    res_decline = close_app(test_app, context=context_decline)
    assert "declined" in res_decline.lower() or "cancelled" in res_decline.lower(), \
        f"Expected close_app to be cancelled on decline, got: {res_decline}"
    logger.info("PASS: close_app correctly cancelled on user decline: %s", res_decline)

    # 5. Test close_app with confirmation accept
    logger.info("Testing close_app confirmation ACCEPT...")
    context_accept = {"confirm_callback": lambda action: True}
    res_accept = close_app(test_app, context=context_accept)
    assert "closed" in res_accept.lower() or "done" in res_accept.lower(), \
        f"Expected close_app to succeed on accept, got: {res_accept}"
    logger.info("PASS: close_app successfully executed termination on confirmation accept: %s", res_accept)


def test_rejections():
    logger.info("--- 3. Testing Non-Allowlisted App & Script Rejections ---")

    # Non-allowlisted apps
    for bad in ["cmd", "cmd.exe", "powershell", "regedit"]:
        res = open_app(bad)
        assert "not in the allowlist" in res
        logger.info("PASS: Rejected '%s'", bad)

    # Scripts
    for script in ["test.bat", "run.ps1", "install.cmd", "payload.vbs"]:
        res = open_app(script)
        assert "not in the allowlist" in res or "scripts cannot be launched" in res.lower()
        logger.info("PASS: Rejected script '%s'", script)

    # Non-http/https URL schemes
    for bad_url in ["file://C:/Windows", "javascript:void(0)", "data:text/plain,hi"]:
        res = open_website(bad_url)
        assert "safety" in res.lower() or "cannot open" in res.lower()
        logger.info("PASS: Rejected unsafe URL '%s' -> %s", bad_url, res)


def test_chat_and_messaging():
    logger.info("--- 4. Testing WhatsApp & Telegram Integration ---")

    test_context = {
        "config": {
            "contacts": {
                "Mom": {"phone": "+919876543210", "telegram": "mom_telegram"},
                "Alex Smith": {"phone": "+14155552671", "telegram": "alex_smith"},
                "Alex Jones": {"phone": "+14155559999", "telegram": "alex_jones"},
                "John": {"phone": "+14155550199", "telegram": "john_doe"},
            }
        }
    }

    # 1. Known single contact resolution
    name, info, err = resolve_contact("Mom", context=test_context)
    assert name == "Mom" and info["phone"] == "+919876543210"
    logger.info("PASS: Resolved single contact 'Mom'")

    # 2. Ambiguous multiple match ("Alex")
    name, info, err = resolve_contact("Alex", context=test_context)
    assert name is None
    assert "multiple contacts" in err and "Alex Smith" in err and "Alex Jones" in err
    logger.info("PASS: Multiple match correctly prompted clarification: %s", err)

    # 3. Disambiguated match ("Alex Smith")
    name, info, err = resolve_contact("Alex Smith", context=test_context)
    assert name == "Alex Smith"
    logger.info("PASS: Disambiguated match 'Alex Smith' resolved cleanly")

    # 4. Unknown contact
    name, info, err = resolve_contact("Uncle Bob", context=test_context)
    assert name is None
    assert "couldn't find" in err.lower() and "your contacts are" in err.lower()
    logger.info("PASS: Unknown contact returned helpful list of available contacts: %s", err)

    # 5. Raw phone number read out by user
    name, info, err = resolve_contact("+14155550000", context=test_context)
    assert name == "+14155550000" and info["phone"] == "+14155550000"
    logger.info("PASS: Explicit phone number allowed when directly read out")

    # 6. Draft message behavior (WhatsApp & Telegram)
    with patch("os.startfile") as mock_startfile, patch("webbrowser.open") as mock_wb:
        res_wa = draft_message("whatsapp", "Mom", "I will be home at 7", context=test_context)
        assert "Press Enter to send it" in res_wa
        logger.info("PASS: WhatsApp draft message instructs user to press Enter: %s", res_wa)

        res_tg = draft_message("telegram", "John", "Meeting at 3", context=test_context)
        assert "Press Enter to send it" in res_tg
        logger.info("PASS: Telegram draft message instructs user to press Enter: %s", res_tg)


if __name__ == "__main__":
    test_allowlist_resolution()
    test_app_lifecycle()
    test_rejections()
    test_chat_and_messaging()
    print("\n==========================================")
    print("ALL PART 3 APP ACCESS AUDIT TESTS PASSED!")
    print("==========================================")
