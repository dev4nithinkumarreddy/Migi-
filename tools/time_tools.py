"""
time_tools.py — Time and date tools for Migi.
"""

from datetime import datetime
from tools.registry import registry


def get_time() -> str:
    """Get the current local time."""
    now = datetime.now()
    return now.strftime("The current time is %I:%M %p.")


def get_date() -> str:
    """Get the current date and day of the week."""
    now = datetime.now()
    return now.strftime("Today is %A, %B %d, %Y.")


# ── Register Tools ────────────────────────────────────────────────────────────

registry.register(
    name="get_time",
    description="Get the current local time on the user's PC.",
    parameters={
        "type": "object",
        "properties": {},
        "required": [],
    },
    func=get_time,
)

registry.register(
    name="get_date",
    description="Get the current date and day of the week.",
    parameters={
        "type": "object",
        "properties": {},
        "required": [],
    },
    func=get_date,
)
