"""Saved conversations for the Arise website, and streaming replies from Ollama."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

CHATS = Path.home() / ".openjarvis" / "arise" / "chats"
_ID = re.compile(r"^[a-f0-9]{12}$")

WEB_PROMPT = """You are Arise, a helpful assistant running on the user's own laptop.
The user writes Tamil, English or Tanglish. Never use Hindi words.
Always reply in Tanglish: Tamil written in English letters, mixed with English
technical words, like "Indha code list-a reverse pannum." Reply fully in English
or another language only when the user asks for it. Code stays as code.
Be clear and complete. Use Markdown: headings, lists, tables and fenced code
blocks with the language name when they help. Do not start with a greeting."""


# One sample exchange: small local models follow an example far better than a rule.
EXAMPLE = [
    {"role": "user", "content": "Python-la rendu number add panna code kudu"},
    {"role": "assistant", "content": (
        "Idho, rendu number-a add panra simple code:\n\n```python\na = 5\nb = 3\n"
        "print(a + b)\n```\n\nIdhu `8` nu print pannum. `input()` use panni user-kitta "
        "irundhu number vaangalaam.")},
]


class ChatStore:
    def __init__(self, folder: Path = CHATS) -> None:
        self.folder = folder
        self._lock = threading.Lock()

    def _path(self, chat_id: str) -> Path:
        if not _ID.match(chat_id or ""):
            raise KeyError(chat_id)
        return self.folder / f"{chat_id}.json"

    def list(self) -> list[dict]:
        found = []
        for path in self.folder.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            found.append({k: data.get(k) for k in ("id", "title", "updated")})
        return sorted(found, key=lambda c: c.get("updated") or 0, reverse=True)

    def get(self, chat_id: str) -> dict:
        path = self._path(chat_id)
        if not path.exists():
            raise KeyError(chat_id)
        return json.loads(path.read_text(encoding="utf-8"))

    def create(self, first_text: str) -> dict:
        title = " ".join(first_text.split())[:48] or "Pudhu chat"
        now = time.time()
        chat = {"id": uuid.uuid4().hex[:12], "title": title, "created": now,
                "updated": now, "messages": []}
        self.save(chat)
        return chat

    def save(self, chat: dict) -> None:
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self._path(chat["id"])
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(chat, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)

    def add(self, chat: dict, role: str, text: str) -> None:
        chat["messages"].append({"role": role, "text": text, "time": time.time()})
        chat["updated"] = time.time()
        self.save(chat)

    def rename(self, chat_id: str, title: str) -> dict:
        chat = self.get(chat_id)
        chat["title"] = " ".join(title.split())[:80] or chat["title"]
        self.save(chat)
        return chat

    def delete(self, chat_id: str) -> None:
        path = self._path(chat_id)
        if path.exists():
            path.unlink()


def _ollama_url() -> tuple[str, int]:
    raw = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    if "://" not in raw:
        raw = "http://" + raw
    parsed = urlparse(raw)
    return parsed.hostname or "127.0.0.1", parsed.port or 11434


def stream_reply(messages: list[dict], model: str, history: int = 20) -> Iterator[str]:
    """Yield pieces of the local model's reply as they are written."""
    import http.client

    host, port = _ollama_url()
    if host not in ("127.0.0.1", "localhost", "::1") and os.environ.get("ARISE_ALLOW_CLOUD") != "1":
        raise RuntimeError(f"OLLAMA_HOST {host} is not this laptop; set ARISE_ALLOW_CLOUD=1 to allow.")
    body = {
        "model": model,
        "stream": True,
        "think": False,
        "messages": [{"role": "system", "content": WEB_PROMPT}] + EXAMPLE
        + [{"role": m["role"], "content": m["text"]} for m in messages[-history:]],
        "options": {"temperature": 0.5},
    }
    conn = http.client.HTTPConnection(host, port, timeout=600)
    try:
        conn.request("POST", "/api/chat", json.dumps(body), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Ollama {response.status}: {response.read()[:300]!r}")
        while True:
            line = response.readline()
            if not line:
                break
            part = json.loads(line)
            if part.get("error"):
                raise RuntimeError(part["error"])
            piece = part.get("message", {}).get("content", "")
            if piece:
                yield piece
            if part.get("done"):
                break
    finally:
        conn.close()


def strip_markdown(text: str, limit: int = 600) -> str:
    """Plain text for the voice: no code blocks or symbols."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#*_>|~-]{1,}", " ", text)
    return " ".join(text.split())[:limit]
