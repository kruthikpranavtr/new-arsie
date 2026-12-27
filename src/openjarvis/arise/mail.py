"""Mail check (sender and subject only): Gmail in Arise's Chrome window, or IMAP.

With Chrome (the default, see ``browser.py``) nothing needs setting up here.

Accounts live in ``~/.openjarvis/arise/mail.json`` (addresses only). Each app
password is kept in Windows Credential Manager through ``keyring``; ``arise
mail-add`` asks for it in the terminal, so it never goes into a file or chat.
"""

from __future__ import annotations

import email
import imaplib
import json
import os
import re
import ssl
from dataclasses import dataclass
from datetime import date, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr
from pathlib import Path

ACCOUNTS = Path.home() / ".openjarvis" / "arise" / "mail.json"
SEEN = Path.home() / ".openjarvis" / "arise" / "mail-seen.json"
_KEYRING_SERVICE = "arise-mail"

# Checked in order against the subject; the first match wins.
CATEGORIES: list[tuple[str, re.Pattern[str]]] = [
    (
        "win",
        re.compile(
            r"congratulation|you (have )?won\b|\bwinners?\b|\bselected\b|shortlisted|"
            r"you('| a)re in\b|offer letter|you('| ha)ve been (accepted|admitted)",
            re.I,
        ),
    ),
    ("internship", re.compile(r"\bintern(s|ship|ships)?\b", re.I)),
    ("hackathon", re.compile(r"hackathon|\bhacks?\b|ideathon|buildathon|hack ?fest|codesprint", re.I)),
    (
        "job",
        re.compile(
            r"\bjobs?\b|interview|hiring|recruit|career|opening|position|"
            r"application (status|update|received)|assessment",
            re.I,
        ),
    ),
]
# Words that mark a sales mail even when a category word is in it.
_PROMO = re.compile(r"₹|rs\.? ?\d|\bfee\b|discount|\boffer\b(?! letter)|% off|sale\b|lakhs? in prizes", re.I)
# Platforms whose mail is about hackathons when nothing else matched.
_HACK_SENDERS = re.compile(r"devfolio|unstop|devpost|hackerearth|mlh|major league hacking", re.I)

LABELS = {
    "win": "🎉 Win / selected",
    "hackathon": "Hackathon",
    "internship": "Internship",
    "job": "Job",
}


@dataclass(frozen=True)
class Mail:
    account: str
    uid: str
    sender: str
    subject: str
    category: str  # one of CATEGORIES keys, or "" for ordinary mail

    @property
    def key(self) -> str:
        return f"{self.account}:{self.uid}"


def classify(sender: str, subject: str) -> str:
    promo = bool(_PROMO.search(subject))
    for name, pattern in CATEGORIES:
        if pattern.search(subject):
            if name == "win" and promo:
                continue  # "final offer ₹399 for your accepted paper" is not a win
            return name
    if _HACK_SENDERS.search(sender) and not promo:
        return "hackathon"
    return ""


def accounts(path: Path = ACCOUNTS) -> list[dict]:
    """Saved accounts, plus the older ARISE_EMAIL variables if they are set."""
    found: list[dict] = []
    try:
        found = [a for a in json.loads(path.read_text(encoding="utf-8")) if a.get("email")]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    if os.environ.get("ARISE_EMAIL") and not any(
        a["email"] == os.environ["ARISE_EMAIL"] for a in found
    ):
        found.append({"email": os.environ["ARISE_EMAIL"], "env": True})
    return found


def configured() -> bool:
    return bool(accounts())


def save_account(address: str, password: str, host: str = "", path: Path = ACCOUNTS) -> None:
    import keyring

    keyring.set_password(_KEYRING_SERVICE, address, password)
    current = [a for a in accounts(path) if a["email"] != address and not a.get("env")]
    current.append({"email": address, "host": host or guess_host(address)})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2), encoding="utf-8")


def guess_host(address: str) -> str:
    domain = address.rsplit("@", 1)[-1].lower()
    return {
        "gmail.com": "imap.gmail.com",
        "googlemail.com": "imap.gmail.com",
        "outlook.com": "outlook.office365.com",
        "hotmail.com": "outlook.office365.com",
        "live.com": "outlook.office365.com",
        "yahoo.com": "imap.mail.yahoo.com",
    }.get(domain, "imap.gmail.com")


def _password(account: dict) -> str:
    if account.get("env"):
        return os.environ.get("ARISE_EMAIL_APP_PASSWORD", "")
    import keyring

    return keyring.get_password(_KEYRING_SERVICE, account["email"]) or ""


def _text(raw: str | None) -> str:
    try:
        return str(make_header(decode_header(raw or "")))
    except (LookupError, ValueError):
        return raw or ""


def fetch(account: dict, days: int = 2, limit: int = 40) -> list[Mail]:
    """Headers of mail from the last *days* days. Nothing is marked as read."""
    with imaplib.IMAP4_SSL(
        account.get("host") or guess_host(account["email"]),
        ssl_context=ssl.create_default_context(),
        timeout=30,
    ) as box:
        box.login(account["email"], _password(account))
        box.select("INBOX", readonly=True)
        since = (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")
        _, data = box.uid("search", None, "SINCE", since)
        found = []
        for uid in reversed(data[0].split()[-limit:]):
            _, parts = box.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
            header = email.message_from_bytes(parts[0][1])
            name, address = parseaddr(_text(header.get("From")))
            sender = name or address
            subject = _text(header.get("Subject")).replace("\r\n", " ").strip()
            found.append(
                Mail(account["email"], uid.decode(), sender, subject, classify(sender, subject))
            )
        return found


def unread(limit: int = 5) -> list[tuple[str, str, str]]:
    """Older interface: ``(uid, sender, subject)`` of recent mail, first account."""
    first = accounts()
    if not first:
        return []
    return [(m.uid, m.sender, m.subject) for m in fetch(first[0], days=1, limit=limit)]


def _load_seen(path: Path) -> set[str]:
    try:
        return set(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


def important_new(
    days: int = 2,
    seen_path: Path = SEEN,
    fetcher=fetch,
) -> tuple[list[Mail], list[str]]:
    """Important mail not announced before, and one error line per failed account."""
    found: list[Mail] = []
    errors: list[str] = []
    for account in accounts():
        try:
            found.extend(fetcher(account, days=days))
        except Exception as exc:  # one bad account must not stop the others
            errors.append(f"{account['email']}: {exc}")
    return pick_new(found, seen_path), errors


def pick_new(items: list[Mail], seen_path: Path = SEEN) -> list[Mail]:
    """Important mail from *items* not announced before, wins first."""
    seen = _load_seen(seen_path)
    new = [m for m in items if m.category and m.key not in seen]
    if new:
        seen.update(item.key for item in new)
        seen_path.parent.mkdir(parents=True, exist_ok=True)
        seen_path.write_text(json.dumps(sorted(seen)[-2000:]), encoding="utf-8")
    order = [name for name, _ in CATEGORIES]
    new.sort(key=lambda m: order.index(m.category))
    return new


def summary(items: list[Mail]) -> tuple[str, str]:
    """Screen text and a short spoken line (counts only, no names)."""
    lines = [f"[{LABELS[m.category]}] {m.sender}: {m.subject}  ({m.account})" for m in items]
    counts: dict[str, int] = {}
    for m in items:
        counts[m.category] = counts.get(m.category, 0) + 1
    say = ""
    if counts.get("win"):
        say = f"Congratulations! {counts['win']} win அல்லது selection mail வந்திருக்கு! "
    others = [
        f"{counts[name]} {name} mail"
        for name in ("job", "internship", "hackathon")
        if counts.get(name)
    ]
    if others:
        say += ", ".join(others) + " வந்திருக்கு."
    return "\n".join(lines), say.strip()
