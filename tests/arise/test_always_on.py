import json
from pathlib import Path

import pytest

from openjarvis.arise import claude_bridge, mail
from openjarvis.arise.claude_hook import last_reply, record
from openjarvis.arise.daemon import Daemon, Event, Log, answer_kind
from openjarvis.arise.whatsapp import is_unread_new


@pytest.mark.parametrize(
    "subject,expected",
    [
        ("Congratulations! You are selected for round 2", "win"),
        ("Final offer: publish at ₹399 for your accepted paper", ""),
        ("AdShift is hiring interns!", "internship"),
        ("Invitation: Smart India Hackathon 2026", "hackathon"),
        ("Summer Internship opportunity at Zoho", "internship"),
        ("Interview schedule for Software Engineer", "job"),
        ("Your Swiggy order", ""),
    ],
)
def test_classify(subject, expected):
    assert mail.classify("someone", subject) == expected


def test_important_new_announces_once(tmp_path: Path, monkeypatch):
    accounts = tmp_path / "mail.json"
    accounts.write_text(json.dumps([{"email": "a@gmail.com"}, {"email": "b@gmail.com"}]))
    monkeypatch.setattr(mail, "ACCOUNTS", accounts)
    monkeypatch.delenv("ARISE_EMAIL", raising=False)
    monkeypatch.setattr(mail.accounts, "__defaults__", (accounts,))

    def fetcher(account, days):
        if account["email"] == "b@gmail.com":
            raise OSError("login failed")
        return [
            mail.Mail("a@gmail.com", "1", "HR", "Interview call", "job"),
            mail.Mail("a@gmail.com", "2", "Shop", "Sale", ""),
            mail.Mail("a@gmail.com", "3", "Devfolio", "You won!", "win"),
        ]

    seen = tmp_path / "seen.json"
    items, errors = mail.important_new(seen_path=seen, fetcher=fetcher)
    assert [m.uid for m in items] == ["3", "1"]  # wins first, ordinary mail left out
    assert errors and "b@gmail.com" in errors[0]
    again, _ = mail.important_new(seen_path=seen, fetcher=fetcher)
    assert again == []
    _, say = mail.summary(items)
    assert say.startswith("Congratulations") and "1 job mail" in say
    assert "HR" not in say  # names stay on screen only


@pytest.mark.parametrize(
    "text,kind",
    [("Ok", "yes"), ("சரி அனுப்பு", "yes"), ("venaam", "no"), ("", ""),
     ("naalaiku pesalaam nu sollu", "other")],
)
def test_answer_kind(text, kind):
    assert answer_kind(text) == kind


def test_hook_records_last_reply(tmp_path: Path):
    transcript = tmp_path / "t.jsonl"
    lines = [
        {"type": "user", "message": {"content": "do it"}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "first"}]}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "x"}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "All done."}]}},
    ]
    transcript.write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")
    assert last_reply(transcript) == "All done."
    events = tmp_path / "events.jsonl"
    tail = claude_bridge.EventTail(events)
    record({"transcript_path": str(transcript), "cwd": "D:/proj", "session_id": "s"}, events)
    got = tail.read()
    assert got[0]["kind"] == "claude_done" and got[0]["project"] == "proj"
    assert tail.read() == []


def test_hook_install_is_idempotent(tmp_path: Path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"model": "x", "hooks": {"Stop": [{"hooks": []}]}}))
    assert claude_bridge.install_hook(settings) is True
    assert claude_bridge.install_hook(settings) is False
    data = json.loads(settings.read_text())
    assert data["model"] == "x" and len(data["hooks"]["Stop"]) == 2
    assert claude_bridge.remove_hook(settings) is True
    assert json.loads(settings.read_text())["hooks"]["Stop"] == [{"hooks": []}]


def test_whatsapp_unread_dedupe():
    seen: set = set()
    chat = {"name": "Kumar", "preview": "vandhutiya?"}
    assert is_unread_new(chat, seen) and not is_unread_new(chat, seen)


class FakeVoice:
    def __init__(self, answers):
        self.answers = list(answers)
        self.said = []

    def say(self, text, console):
        self.said.append(text)

    def stop_mic(self):
        pass

    def listen(self, wake=False, keep_mic=False):
        return self.answers.pop(0) if self.answers else ""


class FakeBrain:
    def __init__(self, reply):
        self.reply = reply

    def complete(self, messages, max_tokens=0):
        return self.reply


class FakeWhatsApp:
    def __init__(self):
        self.sent = []

    def send(self, name, text):
        self.sent.append((name, text))


def _daemon(answers, reply):
    d = Daemon(FakeVoice(answers), FakeBrain(reply), Log(lambda _: None), whatsapp=False)
    d._whatsapp = FakeWhatsApp()
    return d


def test_whatsapp_sends_draft_only_after_ok():
    d = _daemon(["ok"], "Vandhutten da!")
    d.handle(Event("whatsapp", "", data={"name": "Kumar", "preview": "enga irukka?"}))
    assert d._whatsapp.sent == [("Kumar", "Vandhutten da!")]

    d = _daemon(["venaam"], "Vandhutten da!")
    d.handle(Event("whatsapp", "", data={"name": "Kumar", "preview": "enga irukka?"}))
    assert d._whatsapp.sent == []


def test_whatsapp_own_words_need_confirm():
    d = _daemon(["anju nimishathula varen", "seri"], "draft")
    d.handle(Event("whatsapp", "", data={"name": "Amma", "preview": "saapta?"}))
    assert d._whatsapp.sent == [("Amma", "anju nimishathula varen")]

    d = _daemon(["anju nimishathula varen", ""], "draft")
    d.handle(Event("whatsapp", "", data={"name": "Amma", "preview": "saapta?"}))
    assert d._whatsapp.sent == []


def test_claude_next_step(monkeypatch):
    sent = []
    monkeypatch.setattr(claude_bridge, "send_to_claude", sent.append)
    d = _daemon(["ok"], "Add tests for the login page.")
    d.handle(Event("claude_done", "", data={"project": "app", "text": "Login page done."}))
    assert sent == ["Add tests for the login page."]

    d = _daemon([""], "Add tests.")
    d.handle(Event("claude_done", "", data={"project": "app", "text": "Done."}))
    assert sent == ["Add tests for the login page."]  # silence sends nothing


def test_gmail_rows_and_daemon_announce(tmp_path: Path, monkeypatch):
    from openjarvis.arise.browser import gmail_rows_to_mail

    rows = [
        {"sender": "Unstop", "subject": "You're invited: CodeSprint Hackathon", "id": "t1"},
        {"sender": "Amazon", "subject": "Your order shipped", "id": "t2"},
        {"sender": "", "subject": "", "id": "t3"},
    ]
    items = gmail_rows_to_mail("me@gmail.com", rows)
    assert [m.category for m in items] == ["hackathon", ""]
    monkeypatch.setattr(mail, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(mail.pick_new, "__defaults__", (tmp_path / "seen.json",))
    d = _daemon([], "")
    d._on_gmail(items, ["me@gmail.com"])
    d._on_gmail(items, ["me@gmail.com"])  # same mail again: nothing new
    events = []
    while not d.events.empty():
        events.append(d.events.get())
    assert len(events) == 1 and "hackathon" in events[0].say


class FakeChrome(FakeWhatsApp):
    def __init__(self, answers):
        super().__init__()
        self.answers = list(answers)
        self.prompts = []

    def ask_chatgpt(self, prompt, new_chat=False):
        self.prompts.append((prompt, new_chat))
        return self.answers.pop(0)


def test_away_mode_loops_until_done(monkeypatch):
    sent = []
    monkeypatch.setattr(claude_bridge, "send_to_claude", sent.append)
    d = _daemon([], "")
    d._whatsapp = FakeChrome(["Create the login page.", "Add tests.", "DONE"])
    d.start_away("Build a login page", rounds=5)
    assert sent == ["Create the login page."]
    assert d._whatsapp.prompts[0][1] is True  # fresh ChatGPT chat for a new goal
    d.handle(Event("claude_done", "", data={"text": "Login page created."}))
    assert sent[-1] == "Add tests." and "Login page created." in d._whatsapp.prompts[1][0]
    d.handle(Event("claude_done", "", data={"text": "Tests added."}))
    assert d.away is None and len(sent) == 2  # DONE ends it, nothing more sent


def test_away_mode_step_limit(monkeypatch):
    sent = []
    monkeypatch.setattr(claude_bridge, "send_to_claude", sent.append)
    d = _daemon([], "")
    d._whatsapp = FakeChrome(["step"] * 5)
    d.start_away("goal", rounds=2)
    d.handle(Event("claude_done", "", data={"text": "r1"}))
    d.handle(Event("claude_done", "", data={"text": "r2"}))
    assert len(sent) == 2 and d.away is None


@pytest.mark.parametrize(
    "text,switch",
    [("Arise turn off", "off"), ("Arise, off.", "off"), ("Arise turn on", "on"),
     ("Arise", ""), ("hello there", ""), ("அரைஸ் டேர்ன் ஆஃப்", "off"),
     ("அரைஸ் டர்ன் ஆன்", "on")],
)
def test_on_off(text, switch):
    from openjarvis.arise.daemon import on_off

    assert on_off(text) == switch


def test_paused_drops_questions_keeps_alerts():
    d = _daemon([], "")
    d.turn_off()
    d.events.put(Event("whatsapp", "", data={"name": "x", "preview": "hi"}))
    d.events.put(Event("alert", "Battery low", "low"))
    d.turn_on()
    assert [e.kind for e in list(d.events.queue)] == ["alert"]


def test_short_claude_turn_is_quiet(monkeypatch):
    sent = []
    monkeypatch.setattr(claude_bridge, "send_to_claude", sent.append)
    d = _daemon(["ok"], "Next step.")
    d.handle(Event("claude_done", "", data={"text": "done", "seconds": 20}))
    assert sent == [] and d.voice.answers == ["ok"]  # nothing asked


def test_whatsapp_system_lines_are_not_asked():
    d = _daemon([], "")
    d._on_whatsapp("Hacksprint", "+91 88 sent message history that starts on 20 Dec")
    assert d.events.empty()
