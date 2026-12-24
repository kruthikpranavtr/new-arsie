"""Draft a WhatsApp message. The user presses send; nothing is sent by itself."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

CONTACTS = Path.home() / ".openjarvis" / "arise" / "contacts.json"


def number_for(name: str, contacts: Path = CONTACTS) -> str:
    """Return the saved number for *name*, or '' so the user picks the chat."""
    try:
        book = json.loads(contacts.read_text(encoding="utf-8"))
        wanted = name.strip(" .!?").lower()
        for key, value in book.items():
            if key.lower() == wanted:
                return "".join(ch for ch in str(value) if ch.isdigit())
    except (OSError, ValueError, AttributeError):
        pass
    return ""


def draft_link(message: str, number: str = "") -> str:
    """Official click-to-chat link with the message filled in."""
    return f"https://wa.me/{number}?text={quote(message)}"
