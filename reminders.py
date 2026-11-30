# Reminders of tasks and checkpoints: a date and time set on each of them

import re
from datetime import datetime

import settings
from ui_helpers import parse_date

DEFAULT_TIME = "09:00"

REMINDER_HINT = ("YYYY-MM-DD HH:MM, \"today 14:00\", \"+1 9:00\" or just \"16:30\" (today);\n"
                 "a date without a time uses the default time from Settings; "
                 "empty = no reminder")


def parse_time(text: str) -> tuple[int, int]:
    """'9:00' or '09:00' -> (9, 0). Raises ValueError for anything else."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"Unknown time: {text}")
    return int(m.group(1)), int(m.group(2))


def format_time(text: str) -> str:
    """Normalised 'HH:MM' (raises ValueError like parse_time)."""
    hour, minute = parse_time(text)
    return f"{hour:02d}:{minute:02d}"


def parse_reminder(text: str, default_time: str = DEFAULT_TIME) -> str | None:
    """What the user typed -> 'YYYY-MM-DDTHH:MM' (None = no reminder).
    Accepts a date in the format of parse_date ("2026-12-01", "today", "+2") with an
    optional time after a space, or only a time (= today). Raises ValueError."""
    text = " ".join((text or "").split())
    if not text:
        return None
    parts = text.split(" ")
    if len(parts) == 1 and ":" in parts[0]:
        day, time = "today", parts[0]
    elif len(parts) == 1:
        day, time = parts[0], default_time
    elif len(parts) == 2:
        day, time = parts
    else:
        raise ValueError(f"Unknown reminder: {text}")
    return f"{parse_date(day)}T{format_time(time)}"


def read_reminder_field(text: str) -> str | None:
    """parse_reminder with the default time from Settings, for dialogs.
    Raises ValueError with a message for the user."""
    try:
        return parse_reminder(text, settings.get("reminder_time"))
    except ValueError:
        raise ValueError("Reminder: use YYYY-MM-DD HH:MM, \"today 14:00\", "
                         "\"+1 9:00\" or HH:MM.") from None


def reminder_text(remind_at: str | None) -> str:
    """'YYYY-MM-DDTHH:MM' -> 'YYYY-MM-DD HH:MM' (for fields and labels), '' for None."""
    return remind_at.replace("T", " ") if remind_at else ""


def now_minute() -> str:
    """Current time in the format of remind_at."""
    return datetime.now().strftime("%Y-%m-%dT%H:%M")
