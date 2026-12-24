"""Talk to the configured model and keep replies in Tanglish."""

from __future__ import annotations

import os
import re

from openjarvis.arise.privacy import cloud_allowed, require_local
from openjarvis.core.types import Message, Role

SYSTEM_PROMPT = """You are Arise, a voice assistant running on the user's laptop.
The user speaks Tamil or English. Never use Hindi words.
Reply in Tanglish (Tamil written in English letters, mixed with English) even when
the user speaks Tamil or English. Reply in English only if the user asks for
English, and keep doing so until they ask for Tanglish again.
You can only talk here: never claim you opened, changed or fixed something.
Keep replies to one to three short sentences.
Answer in exactly this format:
SHOW: <the reply as it appears on screen>
SAY: <the same reply for a speech engine; write Tamil words in Tamil script and
English words in English>"""

_REPLY = re.compile(r"SHOW:\s*(?P<show>.*?)\s*SAY:\s*(?P<say>.*)", re.S | re.I)
_MAX_HISTORY = 12


def split_reply(raw: str) -> tuple[str, str]:
    """Return ``(screen_text, spoken_text)``; fall back to the raw reply."""
    match = _REPLY.search(raw)
    if match and match["show"] and match["say"].strip():
        return match["show"].strip(), match["say"].strip()
    text = re.sub(r"^\s*(SHOW|SAY):\s*", "", raw.strip(), flags=re.I)
    return text, text


class Brain:
    """A short conversation with the engine OpenJarvis is configured to use."""

    def __init__(self, model: str | None = None) -> None:
        from openjarvis.sdk import Jarvis

        # Name the local engine so that no cloud service is even probed.
        engine = None if cloud_allowed() else os.environ.get("ARISE_ENGINE", "ollama")
        self._jarvis = Jarvis(model=model, engine_key=engine)
        self._model_override = model
        self._history: list[Message] = []

    def complete(self, messages: list[Message], max_tokens: int = 700) -> str:
        jarvis = self._jarvis
        jarvis._ensure_engine()
        require_local(jarvis._resolved_engine_key or "")
        model = self._model_override or jarvis._resolve_model(messages[-1].content)
        if not model:
            models = jarvis._engine.list_models()
            model = models[0] if models else "default"
        result = jarvis._engine.generate(
            messages, model=model, temperature=0.4, max_tokens=max_tokens
        )
        return result.get("content", "").strip()

    def reply(self, text: str) -> tuple[str, str]:
        self._history.append(Message(role=Role.USER, content=text))
        system = Message(role=Role.SYSTEM, content=SYSTEM_PROMPT)
        raw = self.complete([system, *self._history[-_MAX_HISTORY:]])
        show, say = split_reply(raw)
        self._history.append(Message(role=Role.ASSISTANT, content=show))
        return show, say
