"""
ui_automation package — Optional UI automation module for Migi.
Provides automated interactions (such as sending messages via pywinauto).
This package is completely optional and isolated; deleting this folder
will not break any other part of Migi.
"""

from ui_automation.auto_sender import send_message, is_auto_send_enabled

__all__ = ["send_message", "is_auto_send_enabled"]
