from pathlib import Path

import pytest

from openjarvis.arise.brain import split_reply
from openjarvis.arise.monitor import check
from openjarvis.arise.privacy import require_local
from openjarvis.arise.relay import relay
from openjarvis.arise.resilience import keep_trying
from openjarvis.arise.voice import heard_wake_word
from openjarvis.arise.whatsapp import draft_link, number_for


def test_wake_word():
    assert heard_wake_word("Arise!")
    assert heard_wake_word("a rise")
    assert heard_wake_word("அரைஸ்")
    assert not heard_wake_word("sunrise and prices")


def test_split_reply():
    assert split_reply("SHOW: Seri\nSAY: சரி") == ("Seri", "சரி")
    assert split_reply("Seri") == ("Seri", "Seri")


def test_monitor_alerts():
    stats = {"cpu": 95, "ram": 40, "disk": 50, "battery": 10, "plugged": False}
    assert [a.key for a in check(stats)] == ["cpu", "battery"]
    stats.update(cpu=5, plugged=True)
    assert check(stats) == []


def test_relay_stops_on_done(tmp_path: Path):
    plans = iter(["write tests", "DONE"])
    ran = []
    steps = relay(
        "goal",
        tmp_path,
        plan=lambda _: next(plans),
        approve=lambda _: True,
        run=lambda prompt, _: ran.append(prompt) or "ok",
        log_dir=tmp_path,
    )
    assert steps == 1 and ran == ["write tests"]


def test_relay_needs_approval(tmp_path: Path):
    steps = relay(
        "goal",
        tmp_path,
        plan=lambda _: "do it",
        approve=lambda _: False,
        run=lambda *_: (_ for _ in ()).throw(AssertionError("ran")),
        log_dir=tmp_path,
    )
    assert steps == 0


def test_keep_trying_waits_for_internet():
    states = iter([False, False, True])
    calls = []

    def call(interrupted):
        calls.append(interrupted)
        if len(calls) == 1:
            raise RuntimeError("connection reset")
        return "ok"

    result = keep_trying(
        call,
        notify=lambda _: None,
        is_online=lambda: next(states),
        sleep=lambda _: None,
    )
    assert result == "ok" and calls == [False, True]


def test_keep_trying_usage_limit_and_other_errors():
    waits = []
    errors = iter([RuntimeError("usage limit reached"), ValueError("bad")])

    def call(_):
        raise next(errors)

    with pytest.raises(ValueError):
        keep_trying(
            call, notify=lambda _: None, is_online=lambda: True, sleep=waits.append
        )
    assert waits == [1800]


def test_whatsapp_draft_only(tmp_path: Path):
    book = tmp_path / "contacts.json"
    book.write_text('{"Kumar": "+91 90000 00000"}', encoding="utf-8")
    assert number_for("kumar.", book) == "919000000000"
    assert number_for("nobody", book) == ""
    assert draft_link("hi da", "91900") == "https://wa.me/91900?text=hi%20da"


def test_cloud_engine_needs_opt_in(monkeypatch):
    monkeypatch.delenv("ARISE_ALLOW_CLOUD", raising=False)
    with pytest.raises(RuntimeError):
        require_local("multi")
    require_local("ollama")
    monkeypatch.setenv("ARISE_ALLOW_CLOUD", "1")
    require_local("multi")


def test_hosted_nvidia_is_not_contacted_without_a_key(monkeypatch):
    from openjarvis.engine.nim import NIMEngine

    monkeypatch.delenv("NIM_API_KEY", raising=False)
    monkeypatch.delenv("NIM_HOST", raising=False)
    engine = NIMEngine()
    calls = []
    monkeypatch.setattr(engine._client, "get", lambda *a, **k: calls.append(a))
    assert engine.health() is False
    assert calls == []
