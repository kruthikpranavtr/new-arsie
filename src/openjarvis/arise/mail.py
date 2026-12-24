"""Read-only check for unread Gmail messages (sender and subject only)."""

from __future__ import annotations

import email
import imaplib
import os
import ssl
from email.header import decode_header, make_header
from email.utils import parseaddr


def configured() -> bool:
    return bool(
        os.environ.get("ARISE_EMAIL") and os.environ.get("ARISE_EMAIL_APP_PASSWORD")
    )


def _text(raw: str | None) -> str:
    try:
        return str(make_header(decode_header(raw or "")))
    except (LookupError, ValueError):
        return raw or ""


def unread(limit: int = 5) -> list[tuple[str, str, str]]:
    """Return ``(uid, sender, subject)`` for the newest unread messages.

    The mailbox is opened read-only and headers are peeked, so nothing is marked
    as read, moved or sent.
    """
    with imaplib.IMAP4_SSL(
        "imap.gmail.com", ssl_context=ssl.create_default_context(), timeout=30
    ) as box:
        box.login(os.environ["ARISE_EMAIL"], os.environ["ARISE_EMAIL_APP_PASSWORD"])
        box.select("INBOX", readonly=True)
        _, data = box.uid("search", "UNSEEN")
        found = []
        for uid in reversed(data[0].split()[-limit:]):
            _, parts = box.uid(
                "fetch", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])"
            )
            header = email.message_from_bytes(parts[0][1])
            name, address = parseaddr(_text(header.get("From")))
            found.append((uid.decode(), name or address, _text(header.get("Subject"))))
        return found
