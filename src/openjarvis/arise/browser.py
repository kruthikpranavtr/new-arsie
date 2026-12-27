"""One Chrome window, driven from one thread: WhatsApp Web and Gmail.

Arise uses its own Chrome profile (``~/.openjarvis/arise/chrome-profile``).
Chrome does not let a program drive the profile you browse with, so you sign in
once in this window yourself: scan the WhatsApp QR code, and sign in to Gmail
(add up to three accounts with "Add another account"). Arise never types a
password. Gmail is only read (sender and subject in the inbox list); WhatsApp
is read from the chat list and sent to only when the user says OK.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from pathlib import Path

from openjarvis.arise.mail import Mail, classify
from openjarvis.arise.whatsapp import _UNREAD_JS, is_unread_new

PROFILE = Path.home() / ".openjarvis" / "arise" / "chrome-profile"
GMAIL_ACCOUNTS = 3

_GMAIL_JS = r"""
() => {
  const rows = [...document.querySelectorAll('tr.zA')].slice(0, 50);
  return rows.map(r => {
    const who = r.querySelector('span.yP, span.zF');
    const subj = r.querySelector('span.bog');
    const id = r.querySelector('[data-legacy-thread-id]');
    return {
      sender: who ? (who.getAttribute('name') || who.textContent) : '',
      email: who ? (who.getAttribute('email') || '') : '',
      subject: subj ? subj.textContent : '',
      id: id ? id.getAttribute('data-legacy-thread-id') : '',
    };
  });
}
"""
_ACCOUNT = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
DEBUG_PORT = 9333


def _port_open(port: int) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def launch_chrome(port: int = DEBUG_PORT) -> int:
    """Start Arise's Chrome (own profile) if it is not running; return its port.

    The debugging port listens on this laptop only. Chrome allows it only for a
    profile other than your everyday one, which is why Arise has its own.
    """
    import subprocess

    if _port_open(port):
        return port
    if not CHROME.exists():
        raise RuntimeError(f"Chrome kidaikkala: {CHROME}")
    PROFILE.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([
        str(CHROME), f"--user-data-dir={PROFILE}", f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1", "--no-first-run",
        "--no-default-browser-check", "https://web.whatsapp.com",
    ])
    for _ in range(30):
        if _port_open(port):
            return port
        time.sleep(1)
    raise RuntimeError("Chrome start aagala.")


def ask_chatgpt_page(page, prompt: str, new_chat: bool, wait: float = 400.0) -> str:
    """Type *prompt* into ChatGPT, wait until it stops writing, return the reply."""
    if new_chat or "chatgpt.com" not in page.url:
        page.goto("https://chatgpt.com/")
    box = page.locator("#prompt-textarea")
    try:
        box.wait_for(timeout=30000)
    except Exception:
        raise RuntimeError("ChatGPT sign in aagala. Arise Chrome-la chatgpt.com-la sign in pannunga.")
    answers = page.locator('[data-message-author-role="assistant"]')
    before = answers.count()
    box.click()
    page.keyboard.insert_text(prompt)
    page.wait_for_timeout(300)
    send = page.locator('button[data-testid="send-button"]')
    if send.count():
        send.first.click()
    else:
        page.keyboard.press("Enter")
    deadline = time.monotonic() + wait
    while answers.count() <= before:
        if time.monotonic() > deadline:
            raise RuntimeError("ChatGPT badhil sollala.")
        page.wait_for_timeout(1000)
    # Writing is over when the stop button is gone and the text stops changing.
    last, same = "", 0
    while same < 3:
        if time.monotonic() > deadline:
            break
        page.wait_for_timeout(1500)
        text = answers.last.inner_text()
        writing = page.locator('button[data-testid="stop-button"]').count() > 0
        same = same + 1 if (text == last and not writing and text) else 0
        last = text
    return last.strip()


def gmail_rows_to_mail(account: str, rows: list[dict]) -> list[Mail]:
    found = []
    for row in rows:
        sender = (row.get("sender") or row.get("email") or "").strip()
        subject = (row.get("subject") or "").strip()
        if not subject and not sender:
            continue
        uid = row.get("id") or f"{sender}|{subject}"
        found.append(Mail(account, uid, sender, subject, classify(sender, subject)))
    return found


class Browser:
    def __init__(self, on_whatsapp, on_mail, notify=print, *, whatsapp: bool = True,
                 gmail: bool = True, whatsapp_every: float = 20.0,
                 gmail_every: float = 3 * 3600) -> None:
        self._on_whatsapp = on_whatsapp
        self._on_mail = on_mail
        self._notify = notify
        self._use_whatsapp = whatsapp
        self._use_gmail = gmail
        self._wa_every = whatsapp_every
        self._gmail_every = gmail_every
        self._jobs: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="arise-chrome", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def send(self, name: str, text: str, timeout: float = 60.0) -> None:
        """Send a WhatsApp message; raises if it could not be sent."""
        done: queue.Queue = queue.Queue()
        self._jobs.put((name, text, done))
        error = done.get(timeout=timeout)
        if error:
            raise RuntimeError(error)

    def check_mail_now(self) -> None:
        self._jobs.put(("__gmail__", "", None))

    def ask_chatgpt(self, prompt: str, *, new_chat: bool = False,
                    timeout: float = 420.0) -> str:
        """Ask ChatGPT (chatgpt.com, signed in in Arise's Chrome) and return its reply."""
        done: queue.Queue = queue.Queue()
        self._jobs.put(("__chatgpt__", (prompt, new_chat), done))
        ok, answer = done.get(timeout=timeout)
        if not ok:
            raise RuntimeError(answer)
        return answer

    # --- worker thread --------------------------------------------------------

    def _run(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self._notify("Chrome: playwright illa (uv pip install playwright).")
            return
        while True:  # reopen Chrome if the window was closed
            try:
                with sync_playwright() as pw:
                    self._session(pw)
            except Exception as exc:
                self._notify(f"Chrome window moodiduchu ({exc.__class__.__name__}). "
                             "1 nimishathula thirumba open pannuren.")
                time.sleep(60)

    def _session(self, pw) -> None:
        # Chrome is started as an ordinary program, then Arise attaches to it.
        # A browser started *by* automation gets "This browser may not be
        # secure" from Google sign-in; this one does not.
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{launch_chrome()}")
        context = browser.contexts[0]
        pages = list(context.pages)
        wa = next((p for p in pages if "web.whatsapp.com" in p.url), None)
        if wa is None:
            wa = pages[0] if pages and pages[0].url in ("about:blank", "chrome://newtab/") \
                else context.new_page()
        mail_page = next((p for p in pages if "mail.google.com" in p.url), None)
        chat_page = next((p for p in pages if "chatgpt.com" in p.url), None)
        if self._use_gmail and mail_page is None:
            mail_page = context.new_page()
        if self._use_whatsapp and "web.whatsapp.com" not in wa.url:
            wa.goto("https://web.whatsapp.com")
        seen: set[tuple[str, str]] = set()
        asked = {"wa": False, "gmail": False}
        first = True
        next_mail = time.monotonic() + 20
        while True:
            if not browser.is_connected():
                raise RuntimeError("Chrome closed")
            if wa.is_closed():  # the user closed the WhatsApp tab: open it again
                wa = context.new_page()
                if self._use_whatsapp:
                    wa.goto("https://web.whatsapp.com")
            if mail_page is not None and mail_page.is_closed():
                mail_page = context.new_page()
            if self._use_whatsapp:
                self._read_whatsapp(wa, seen, first, asked)
                first = False
            if mail_page and time.monotonic() >= next_mail:
                self._read_gmail(mail_page, asked)
                next_mail = time.monotonic() + self._gmail_every
            deadline = time.monotonic() + self._wa_every
            while time.monotonic() < deadline:
                try:
                    name, text, done = self._jobs.get(timeout=1)
                except queue.Empty:
                    continue
                if name == "__chatgpt__":
                    prompt, new_chat = text
                    try:
                        if chat_page is None or chat_page.is_closed():
                            chat_page = context.new_page()
                            new_chat = True
                        done.put((True, ask_chatgpt_page(chat_page, prompt, new_chat)))
                    except Exception as exc:
                        done.put((False, str(exc)))
                    continue
                if name == "__gmail__":
                    if mail_page and not mail_page.is_closed():
                        self._read_gmail(mail_page, asked)
                        next_mail = time.monotonic() + self._gmail_every
                    continue
                try:
                    self._send(wa, name, text)
                    done.put("")
                except Exception as exc:
                    done.put(str(exc))

    def _read_whatsapp(self, page, seen, first, asked) -> None:
        try:
            chats = page.evaluate(_UNREAD_JS)
        except Exception as exc:
            if page.is_closed():
                raise
            self._notify(f"WhatsApp read error: {exc}")
            return
        if chats is None:
            if not asked["wa"] and page.locator("canvas").count():
                asked["wa"] = True
                self._notify("Arise Chrome window-la WhatsApp QR code scan pannunga.")
            return
        for chat in chats:
            # Chats already unread when Arise starts are only remembered.
            if is_unread_new(chat, seen) and not first:
                self._on_whatsapp(chat["name"], chat["preview"])

    def _read_gmail(self, page, asked) -> None:
        found: list[Mail] = []
        accounts: set[str] = set()
        for index in range(GMAIL_ACCOUNTS):
            try:
                page.goto(f"https://mail.google.com/mail/u/{index}/#inbox")
                page.wait_for_selector("tr.zA", timeout=30000)
            except Exception:
                if index == 0 and "accounts.google.com" in page.url and not asked["gmail"]:
                    asked["gmail"] = True
                    self._notify("Arise Chrome window-la Gmail sign in pannunga "
                                 "(3 account-um 'Add another account' vazhiya).")
                continue
            match = _ACCOUNT.search(page.title())
            account = match.group(0) if match else f"gmail-{index}"
            if account in accounts:  # Gmail falls back to account 0 when u/N is missing
                break
            accounts.add(account)
            try:
                found.extend(gmail_rows_to_mail(account, page.evaluate(_GMAIL_JS)))
            except Exception as exc:
                self._notify(f"Gmail read error ({account}): {exc}")
        if accounts:
            self._on_mail(found, sorted(accounts))

    @staticmethod
    def _send(page, name: str, text: str) -> None:
        safe = name.replace("\\", "\\\\").replace('"', '\\"')
        row = page.locator(f'#pane-side span[title="{safe}"]').first
        if not row.count():
            raise RuntimeError(f"'{name}' chat list-la kidaikkala.")
        row.click()
        page.wait_for_timeout(800)
        header = page.locator("#main header").inner_text(timeout=5000)
        if name not in header:
            raise RuntimeError(f"Thappaana chat open aachu; '{name}'-ku anuppala.")
        box = page.locator('#main footer div[contenteditable="true"]').last
        box.click()
        page.keyboard.insert_text(text)
        page.keyboard.press("Enter")
        page.wait_for_timeout(500)
