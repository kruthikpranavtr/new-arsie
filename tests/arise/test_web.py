from pathlib import Path
import json
import threading
import urllib.error
import urllib.request

import pytest

from openjarvis.arise import web


class FakeAssistant:
    def hear(self, audio, fmt, wake):
        return {"text": f"{len(audio)} {fmt} {wake}", "wake": wake}

    def chat(self, text):
        return {"show": f"Seri: {text}", "say": text, "audio": None}


@pytest.fixture()
def base_url(monkeypatch):
    monkeypatch.setattr(web, "speak", lambda text: None)
    server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(FakeAssistant()))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def post(url, body, headers=None):
    req = urllib.request.Request(url, data=body, headers=headers or {}, method="POST")
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_page_is_served(base_url):
    with urllib.request.urlopen(base_url + "/") as r:
        assert b"Arise" in r.read()


def test_hear_and_chat(base_url):
    heard = post(base_url + "/api/hear", b"abc",
                 {"Content-Type": "audio/webm;codecs=opus", "X-Arise-Wake": "1"})
    assert heard == {"text": "3 webm True", "wake": True}
    reply = post(base_url + "/api/chat", json.dumps({"text": "vanakkam"}).encode())
    assert reply["show"] == "Seri: vanakkam"
    assert post(base_url + "/api/say", b'{"text": "x"}') == {"audio": None}


def test_other_websites_are_refused(base_url):
    with pytest.raises(urllib.error.HTTPError) as err:
        post(base_url + "/api/chat", b'{"text": "hi"}', {"Origin": "https://evil.example"})
    assert err.value.code == 403


def test_chats_are_saved_and_streamed(tmp_path, monkeypatch):
    from openjarvis.arise import chats

    monkeypatch.setattr(chats, "stream_reply", lambda messages, model: iter(["Va", "nakkam!"]))
    assistant = web.Assistant("test-model")
    assistant.chats = chats.ChatStore(tmp_path)
    server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(assistant))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        req = urllib.request.Request(base + "/api/send", data=b'{"text": "hi"}', method="POST")
        with urllib.request.urlopen(req) as r:
            events = [json.loads(line) for line in r.read().splitlines()]
        chat_id = events[0]["chat_id"]
        assert "".join(e.get("delta", "") for e in events) == "Vanakkam!"
        with urllib.request.urlopen(base + "/api/chats") as r:
            assert json.loads(r.read())["chats"][0]["title"] == "hi"
        with urllib.request.urlopen(base + f"/api/chats/{chat_id}") as r:
            assert [m["text"] for m in json.loads(r.read())["messages"]] == ["hi", "Vanakkam!"]
        assert post(base + f"/api/chats/{chat_id}/delete", b"{}") == {"ok": True}
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/api/chats/../../etc")
    finally:
        server.shutdown()
        server.server_close()


def test_launcher_opens_loading_page_when_server_is_down(monkeypatch, tmp_path):
    from openjarvis.arise import launcher

    started, opened = [], []
    monkeypatch.setattr(launcher, "port_open", lambda port=launcher.PORT: False)
    monkeypatch.setattr(launcher, "start_server", lambda: started.append(1))
    monkeypatch.setattr(launcher.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(launcher, "CHROME", [Path(__file__)])
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda cmd, **k: opened.append(cmd))
    launcher.main()
    assert started == [1]
    assert any(a.startswith("--app=file:") for a in opened[0])
    assert "http://127.0.0.1:8765/" in (tmp_path / "arise-loading.html").read_text(encoding="utf-8")
