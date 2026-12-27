"""``arise web``: Arise in the browser, served only to this laptop."""

from __future__ import annotations

import base64
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterator

logger = logging.getLogger(__name__)

PAGE = Path(__file__).with_name("web.html")
_MAX_BODY = 20 * 1024 * 1024  # 20 MB is far more than 15 s of speech


class Assistant:
    """Loads the speech model and the brain once, on first use."""

    def __init__(self, model: str | None = None) -> None:
        self._model = model
        self._lock = threading.Lock()
        self._stt: Any = None
        self._brain: Any = None
        self.log: Any = None
        from openjarvis.arise.chats import ChatStore

        self.chats = ChatStore()

    @property
    def model(self) -> str:
        import os

        return self._model or os.environ.get("ARISE_MODEL", "qwen3:8b")

    def send(self, chat_id: str, text: str) -> Iterator[dict[str, Any]]:
        """Save the question, stream the answer, save the answer."""
        from openjarvis.arise.chats import stream_reply

        chat = self.chats.get(chat_id) if chat_id else self.chats.create(text)
        self.chats.add(chat, "user", text)
        yield {"chat_id": chat["id"], "title": chat["title"]}
        parts: list[str] = []
        try:
            for piece in stream_reply(chat["messages"], self.model):
                parts.append(piece)
                yield {"delta": piece}
        finally:
            # Keep what was written even if the user pressed Stop.
            answer = "".join(parts).strip()
            if answer:
                self.chats.add(chat, "assistant", answer)
        yield {"done": True}

    def _speech(self) -> Any:
        with self._lock:
            if self._stt is None:
                from openjarvis.arise.voice import load_stt

                self._stt = load_stt()
            return self._stt

    def _get_brain(self) -> Any:
        with self._lock:
            if self._brain is None:
                from openjarvis.arise.brain import Brain

                self._brain = Brain(self._model)
            return self._brain

    def hear(self, audio: bytes, fmt: str, wake: bool) -> dict[str, Any]:
        from openjarvis.arise.voice import heard_wake_word

        stt = self._speech()
        if wake:
            text = stt.transcribe(audio, format=fmt, language="en", hotwords="Arise").text
            return {"text": text.strip(), "wake": heard_wake_word(text)}
        result = stt.transcribe(audio, format=fmt, vad=True)
        if result.language not in ("ta", "en"):
            result = stt.transcribe(audio, format=fmt, language="ta", vad=True)
        if not result.text.strip():
            result = stt.transcribe(audio, format=fmt, language="ta")
        return {"text": result.text.strip(), "wake": False}

    def chat(self, text: str) -> dict[str, Any]:
        show, say = self._get_brain().reply(text)
        return {"show": show, "say": say, "audio": speak(say)}


def speak(text: str) -> str | None:
    """Tamil voice as base64 MP3, or None when ARISE_VOICE=off or it fails."""
    from openjarvis.arise.voice import tamil_mp3

    try:
        data = tamil_mp3(text)
    except Exception:
        logger.debug("Tamil voice failed", exc_info=True)
        return None
    return base64.b64encode(data).decode() if data else None


def make_handler(assistant: Assistant) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            logger.debug(fmt, *args)

        def _send(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data: dict[str, Any]) -> None:
            self._send(code, json.dumps(data).encode(), "application/json")

        def _local_host(self) -> bool:
            # Only this laptop by name, so another site cannot rebind to it.
            host = self.headers.get("Host", "").rsplit(":", 1)[0]
            return host in ("127.0.0.1", "localhost")

        def _stream(self, events: Iterator[dict[str, Any]]) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                for event in events:
                    self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionError):
                pass  # the page pressed Stop
            except Exception as exc:
                try:
                    self.wfile.write(json.dumps({"error": str(exc)}).encode() + b"\n")
                except OSError:
                    pass
            self.close_connection = True

        def _local_origin(self) -> bool:
            # Other websites open in the browser must not drive Arise.
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            return origin is None or origin == f"http://{host}"

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path in ("/logo.png", "/favicon.ico"):
                self._send(200, PAGE.with_name("arise.png").read_bytes(), "image/png")
            elif self.path.startswith("/api/") and not self._local_host():
                self._json(403, {"error": "forbidden"})
            elif self.path == "/api/log":
                lines = assistant.log.recent() if assistant.log else []
                self._json(200, {"lines": lines[-80:]})
            elif self.path == "/api/info":
                self._json(200, {"model": getattr(assistant, "model", ""),
                                 "running": assistant.log is not None})
            elif self.path == "/api/chats":
                self._json(200, {"chats": assistant.chats.list()})
            elif self.path.startswith("/api/chats/"):
                try:
                    self._json(200, assistant.chats.get(self.path.rsplit("/", 1)[1]))
                except KeyError:
                    self._json(404, {"error": "not found"})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self) -> None:
            if not self._local_origin() or not self._local_host():
                self._json(403, {"error": "forbidden"})
                return
            size = int(self.headers.get("Content-Length") or 0)
            if size <= 0 or size > _MAX_BODY:
                self._json(400, {"error": "empty or too large"})
                return
            body = self.rfile.read(size)
            if self.path == "/api/send":
                data = json.loads(body or b"{}")
                text = str(data.get("text", "")).strip()[:20000]
                if not text:
                    self._json(400, {"error": "empty"})
                    return
                self._stream(assistant.send(str(data.get("chat_id") or ""), text))
                return
            parts = self.path.split("/")
            if len(parts) == 5 and parts[2] == "chats" and parts[4] in ("rename", "delete"):
                try:
                    if parts[4] == "delete":
                        assistant.chats.delete(parts[3])
                        self._json(200, {"ok": True})
                    else:
                        self._json(200, assistant.chats.rename(parts[3], _text(body)))
                except KeyError:
                    self._json(404, {"error": "not found"})
                return
            routes: dict[str, Callable[[], dict[str, Any]]] = {
                "/api/hear": lambda: assistant.hear(
                    body,
                    _audio_format(self.headers.get("Content-Type", "")),
                    self.headers.get("X-Arise-Wake") == "1",
                ),
                "/api/chat": lambda: assistant.chat(_text(body)),
                "/api/say": lambda: {"audio": speak(_plain(_text(body)))},
            }
            route = routes.get(self.path)
            if route is None:
                self._json(404, {"error": "not found"})
                return
            try:
                self._json(200, route())
            except Exception as exc:
                logger.debug("Request failed", exc_info=True)
                self._json(500, {"error": str(exc)})

    return Handler


def _plain(text: str) -> str:
    from openjarvis.arise.chats import strip_markdown

    return strip_markdown(text)


def _text(body: bytes) -> str:
    return str(json.loads(body or b"{}").get("text", "")).strip()[:2000]


def _audio_format(content_type: str) -> str:
    kind = content_type.split(";")[0].strip().lower()
    return {"audio/wav": "wav", "audio/ogg": "ogg", "audio/mp4": "mp4"}.get(kind, "webm")


def serve(port: int, model: str | None, log: Any = None) -> ThreadingHTTPServer:
    assistant = Assistant(model)
    assistant.log = log
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(assistant))
