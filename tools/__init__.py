"""
tools package — Imports all tool modules to populate the central registry.
"""

from tools.registry import registry
import tools.time_tools
import tools.files
import tools.apps
import tools.notes
import tools.tasks
import tools.schedule
import tools.reminders
import tools.summary
import tools.chat_apps
import tools.windows
import tools.system_control
import tools.clipboard_tools
import tools.screen_intelligence

# Optional UI automation package (safe if deleted)
try:
    import ui_automation
except ImportError:
    pass

__all__ = ["registry"]
