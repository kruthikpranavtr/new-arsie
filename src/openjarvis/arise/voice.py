"""Listening (Whisper) and speaking (Tamil voice) for Arise."""

from __future__ import annotations

import io
import logging
import os
import re
import struct
import tempfile
import wave
from typing import Any

from openjarvis.arise.privacy import cloud_allowed

logger = logging.getLogger(__name__)

TAMIL_VOICE = "ta-IN-PallaviNeural"
_WAKE = re.compile(r"\b(a ?rise|arais|arice|arize)\b|அரைஸ்|ஆரைஸ்|அரைஸ", re.I)
_SPEECH_RMS = 500


def heard_wake_word(text: str) -> bool:
    return bool(_WAKE.search(text or ""))


def has_speech(audio: bytes) -> bool:
    """True if any part of the WAV is loud enough; Whisper invents text from noise."""
    with wave.open(io.BytesIO(audio), "rb") as wav:
        data = wav.readframes(wav.getnframes())
    samples = struct.unpack(f"{len(data) // 2}h", data[: len(data) // 2 * 2])
    step = 1024
    for start in range(0, len(samples), step):
        block = samples[start : start + step]
        if block and (sum(s * s for s in block) / len(block)) ** 0.5 > _SPEECH_RMS:
            return True
    return False


class Voice:
    def __init__(self, stt_model: str = "small") -> None:
        from openjarvis.core.config import load_config
        from openjarvis.speech._discovery import get_speech_backend

        config = load_config()
        if config.speech.model == "base":  # too weak for Tamil
            config.speech.model = stt_model
        if not cloud_allowed():
            config.speech.backend = "faster-whisper"
        self._stt: Any = get_speech_backend(config)
        if self._stt is None:
            raise RuntimeError(
                "Speech model load aagala. First time internet venum. "
                "Run: uv sync --extra speech"
            )
        self._warned = False

    def listen(self, *, wake: bool = False) -> str:
        """Record until silence and return the transcript ('' if nothing)."""
        from openjarvis.speech.voice_io import record_until_silence

        audio = record_until_silence()
        if not has_speech(audio):
            return ""
        if wake:
            return self._stt.transcribe(audio, language="en", hotwords="Arise").text
        result = self._stt.transcribe(audio)
        if result.language not in ("ta", "en"):
            result = self._stt.transcribe(audio, language="ta")
        return result.text.strip()

    def say(self, text: str, console: Any) -> None:
        """Speak with the online Tamil voice; ARISE_VOICE=off keeps text only."""
        if os.environ.get("ARISE_VOICE") == "off":
            return
        try:
            self._say_tamil(text)
        except Exception as exc:
            logger.debug("Tamil voice failed", exc_info=True)
            if not self._warned:
                self._warned = True
                console.print(f"[yellow]Voice mudiyala: {exc}[/yellow]")

    def _say_tamil(self, text: str) -> None:
        import asyncio

        import edge_tts  # optional: pip install edge-tts

        from openjarvis.speech.voice_io import play_audio_file

        handle, path = tempfile.mkstemp(suffix=".mp3")
        os.close(handle)
        try:
            asyncio.run(edge_tts.Communicate(text, TAMIL_VOICE).save(path))
            play_audio_file(path)
        finally:
            os.unlink(path)
