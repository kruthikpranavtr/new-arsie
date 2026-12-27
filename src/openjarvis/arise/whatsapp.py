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


# --- WhatsApp Web (unofficial: drives a browser window the user signed in to) ---


# Reads unread chats from the chat list without opening them (so they stay unread).
_UNREAD_JS = r"""
() => {
  const pane = document.querySelector('#pane-side');
  if (!pane) return null;
  const rows = pane.querySelectorAll('[role="listitem"], [role="row"]');
  const out = [];
  for (const row of rows) {
    const badge = row.querySelector('span[aria-label*="unread" i]');
    if (!badge) continue;
    const titled = [...row.querySelectorAll('span[title]')].map(s => s.getAttribute('title'));
    if (!titled.length) continue;
    out.push({name: titled[0], preview: titled.length > 1 ? titled[titled.length - 1] : ''});
  }
  return out;
}
"""


def is_unread_new(chat: dict, seen: set[tuple[str, str]]) -> bool:
    key = (chat.get("name", ""), chat.get("preview", ""))
    if not key[0] or key in seen:
        return False
    seen.add(key)
    return True
