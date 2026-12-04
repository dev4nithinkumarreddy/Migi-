"""
intent_parser.py — Zero-cost, zero-latency deterministic offline intent parser for MIGI.

Bypasses LLMs entirely for common voice commands, executing in <2ms with:
- Zero API keys
- Zero tokens / Zero credits
- 100% offline operation
"""

import re
import logging
from typing import Optional, Tuple, Dict, Any

logger = logging.getLogger("migi.intent")


class IntentParser:
    """Fast-path regex and keyword matcher for core desktop actions."""

    def __init__(self):
        # Time & Date
        self._time_re = re.compile(
            r"\b(what('s| is) (the )?time|what time is it|tell me the time|current time)\b",
            re.IGNORECASE,
        )
        self._date_re = re.compile(
            r"\b(what('s| is) (today('s)? )?date|what is the date|today('s)? date|tell me the date)\b",
            re.IGNORECASE,
        )

        # App Launching
        self._app_open_re = re.compile(
            r"\b(open|launch|start)\s+([a-zA-Z0-9_\-\.\s]+?)(?:\s+(?:app|application|program))?$",
            re.IGNORECASE,
        )

        # Website Launching
        self._web_open_re = re.compile(
            r"\b(?:open|go to|browse|navigate to)\s+((?:https?://)?(?:[a-zA-Z0-9_\-]+\.)+[a-zA-Z]{2,}(?:/[^\s]*)?)\b",
            re.IGNORECASE,
        )

        # Tasks
        self._list_tasks_re = re.compile(
            r"\b(what are (?:my\s+)?(?:open\s+)?tasks|list (?:my\s+)?(?:open\s+)?tasks|show (?:my\s+)?(?:open\s+)?tasks|what (?:open\s+)?tasks do i have)\b",
            re.IGNORECASE,
        )
        self._complete_task_re = re.compile(
            r"\b(?:mark|complete|finish|done with)\s+(?:the\s+)?(?:task\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+as\s+completed|\s+as\s+done)?$",
            re.IGNORECASE,
        )

        # Notes
        self._list_notes_re = re.compile(
            r"\b(list (my )?notes|show (my )?notes|what notes do i have)\b",
            re.IGNORECASE,
        )
        self._read_note_re = re.compile(
            r"\b(?:read|open|show|check)\s+(?:the\s+)?note\s+([a-zA-Z0-9_\-\.\s]+)$",
            re.IGNORECASE,
        )

        # Daily summary
        self._summary_re = re.compile(
            r"\b(what does my day look like|what('s| is) my day like|today('s)? summary|daily summary|summary for today)\b",
            re.IGNORECASE,
        )

        # Media & Volume
        self._media_pause_re = re.compile(r"^(pause|pause (?:the )?(?:music|playback|song)|stop (?:the )?music)$", re.IGNORECASE)
        self._media_play_re = re.compile(r"^(play|resume|play (?:the )?(?:music|song)|resume (?:the )?(?:music|playback))$", re.IGNORECASE)
        self._media_next_re = re.compile(r"^(next|next song|next track|skip|skip (?:this |the )?(?:song|track))$", re.IGNORECASE)
        self._media_prev_re = re.compile(r"^(previous|prev|previous song|previous track|last song)$", re.IGNORECASE)

        self._vol_mute_re = re.compile(r"\b(mute(?: the)? (?:volume|sound)|unmute(?: the)? (?:volume|sound)|toggle mute)\b", re.IGNORECASE)
        self._vol_up_re = re.compile(r"\b(volume up|turn (?:it |the volume )?up|increase volume|louder)\b", re.IGNORECASE)
        self._vol_down_re = re.compile(r"\b(volume down|turn (?:it |the volume )?down|decrease volume|quieter)\b", re.IGNORECASE)

        # Hardware health
        self._battery_re = re.compile(r"\b(battery percentage|how('s| is) my battery|what('s| is) my battery|battery status|check battery|battery level|system health)\b", re.IGNORECASE)

        # Clipboard
        self._clip_read_re = re.compile(r"\b(what('s| is) on my clipboard|read my clipboard|what did i copy|show clipboard|get clipboard)\b", re.IGNORECASE)
        self._clip_task_re = re.compile(r"\b((?:create|add|make)(?: a)? task from clipboard|task from clipboard)\b", re.IGNORECASE)
        self._clip_note_re = re.compile(r"\b((?:save|create|make)(?: a)? note from clipboard|save clipboard to note|note from clipboard)\b", re.IGNORECASE)

        # Screen Snapshot
        self._screen_cap_re = re.compile(r"\b(take a screenshot|capture screen|screenshot|capture window|capture active window)\b", re.IGNORECASE)
        self._screen_inspect_re = re.compile(r"\b(inspect(?: the)? screen|screen resolution|display info)\b", re.IGNORECASE)

        # System controls
        self._mute_re = re.compile(r"\b(mute wake word|mute the wake word|mute migi)\b", re.IGNORECASE)
        self._unmute_re = re.compile(r"\b(unmute wake word|unmute the wake word|unmute migi)\b", re.IGNORECASE)
        self._clear_mem_re = re.compile(r"\b(clear (conversation )?history|forget everything|clear memory)\b", re.IGNORECASE)

    def parse(self, text: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        """
        Attempt to match text against known deterministic intents.
        Returns (tool_name, arguments_dict) or None if not a fast-path match.
        """
        clean = text.strip().rstrip(".?!")
        if not clean:
            return None

        # 1. Media Playback & Volume
        if self._media_pause_re.match(clean):
            return "media_control", {"action": "pause"}
        if self._media_play_re.match(clean):
            return "media_control", {"action": "play"}
        if self._media_next_re.match(clean):
            return "media_control", {"action": "next"}
        if self._media_prev_re.match(clean):
            return "media_control", {"action": "previous"}

        if self._vol_mute_re.search(clean):
            return "set_volume", {"action": "mute"}
        if self._vol_up_re.search(clean):
            return "set_volume", {"action": "up", "steps": 3}
        if self._vol_down_re.search(clean):
            return "set_volume", {"action": "down", "steps": 3}

        # 2. System Hardware / Battery
        if self._battery_re.search(clean):
            return "get_system_health", {}

        # 3. Clipboard Actions
        if self._clip_read_re.search(clean):
            return "get_clipboard", {}
        if self._clip_task_re.search(clean):
            return "task_from_clipboard", {}
        if self._clip_note_re.search(clean):
            return "note_from_clipboard", {}

        # 4. Screen Intelligence
        if self._screen_cap_re.search(clean):
            return "capture_active_window", {}
        if self._screen_inspect_re.search(clean):
            return "inspect_screen", {}

        # 5. Time & Date
        if self._time_re.search(clean):
            return "get_time", {}
        if self._date_re.search(clean):
            return "get_date", {}

        # 6. Daily Summary
        if self._summary_re.search(clean):
            return "get_today_summary", {}

        # 7. Tasks
        if self._list_tasks_re.search(clean):
            return "list_tasks", {"filter": "open"}
        m_comp = self._complete_task_re.search(clean)
        if m_comp and not any(kw in clean.lower() for kw in ["how", "why", "when", "can you"]):
            target = m_comp.group(1).strip()
            if target and target.lower() not in ("task", "item", "it", "this"):
                return "complete_task", {"task_id_or_title": target}

        # 8. Notes
        if self._list_notes_re.search(clean):
            return "list_notes", {}
        m_note = self._read_note_re.search(clean)
        if m_note:
            target = m_note.group(1).strip()
            if target and target.lower() not in ("about", "for", "please"):
                return "read_note", {"title": target}

        # 9. Websites
        m_web = self._web_open_re.search(clean)
        if m_web:
            raw_url = m_web.group(1).strip()
            url = raw_url if raw_url.startswith("http") else f"https://{raw_url}"
            return "open_website", {"url": url}

        # 10. Apps
        m_app = self._app_open_re.search(clean)
        if m_app:
            app_name = m_app.group(2).strip().lower()
            # Guard against false positives like "open the door" or "open my note"
            common_apps = {"notepad", "calculator", "calc", "chrome", "vscode", "code", "whatsapp", "telegram", "spotify", "slack", "teams", "outlook"}
            if app_name in common_apps or app_name.endswith(".exe"):
                return "open_app", {"app_name": app_name}
            try:
                from tools.app_indexer import app_indexer
                if app_indexer.find_app(app_name):
                    return "open_app", {"app_name": app_name}
            except Exception:
                pass

        return None


# Global singleton
intent_parser = IntentParser()
