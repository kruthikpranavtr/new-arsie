"""Listening (Whisper) and speaking (Tamil voice) for Arise."""

from __future__ import annotations

import inspect
import io
import logging
import os
import re
import struct
import tempfile
import threading
import time
import wave
from typing import Any

from openjarvis.arise.privacy import cloud_allowed

logger = logging.getLogger(__name__)

# Male Tamil voice; ARISE_VOICE_NAME=ta-IN-PallaviNeural brings back the female one.
TAMIL_VOICE = os.environ.get("ARISE_VOICE_NAME", "ta-IN-ValluvarNeural")
VOICE_RATE = os.environ.get("ARISE_VOICE_RATE", "+8%")
_WAKE = re.compile(r"\b(a ?rise|arais|arice|arize)\b|அரைஸ்|ஆரைஸ்|அரைஸ", re.I)
_SPEECH_RMS = 500
_SAMPLE_RATE = 16000
_WAKE_STEP = 2.0  # check for "Arise" after this much new audio
_WAKE_OVERLAP = 1.0  # so a word on the edge of two windows is not cut
_WAKE_MAX = 8.0  # longest window; long noisy audio makes Whisper miss the word
_COMMAND_SECONDS = 15.0
_MAX_AUTO_RMS = 1000  # talking during the noise check must not deafen Arise


_WAKE_MAX_WORDS = 6  # "Hello, I am Arise and ..." from background talk is not a call


def heard_wake_word(text: str) -> bool:
    text = text or ""
    return bool(_WAKE.search(text)) and len(text.split()) <= _WAKE_MAX_WORDS


def has_speech(audio: bytes, threshold: float = _SPEECH_RMS) -> bool:
    """True if any part of the WAV is loud enough; Whisper invents text from noise."""
    with wave.open(io.BytesIO(audio), "rb") as wav:
        data = wav.readframes(wav.getnframes())
    samples = struct.unpack(f"{len(data) // 2}h", data[: len(data) // 2 * 2])
    step = 1024
    for start in range(0, len(samples), step):
        block = samples[start : start + step]
        if block and (sum(s * s for s in block) / len(block)) ** 0.5 > threshold:
            return True
    return False


def speech_threshold(noise_rms: float) -> float:
    """Loudness that counts as speech, above the room's background noise."""
    override = os.environ.get("ARISE_MIC_THRESHOLD")
    if override:
        return float(override)
    return min(_MAX_AUTO_RMS, max(_SPEECH_RMS, noise_rms * 2.5))


def measure_noise(seconds: float = 1.5, sample_rate: int = 16000) -> float:
    """RMS of the microphone while nobody is talking (0 if it cannot record)."""
    try:
        import numpy as np
        import sounddevice as sd

        frames = sd.rec(
            int(seconds * sample_rate), samplerate=sample_rate, channels=1, dtype="int16"
        )
        sd.wait()
        blocks = frames[:, 0].astype(float)
        usable = len(blocks) // 1600 * 1600
        if not usable:
            return 0.0
        rms = np.sqrt((blocks[:usable].reshape(-1, 1600) ** 2).mean(axis=1))
        return float(np.percentile(rms, 20))  # quietest moments, not talk
    except Exception:
        logger.debug("Noise check failed", exc_info=True)
        return 0.0


def _to_wav(pcm: bytes, sample_rate: int = _SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buf.getvalue()


class MicTap:
    """Keeps recording in the background, so nothing said is lost while
    Whisper is busy with the previous window."""

    def __init__(self, sample_rate: int = _SAMPLE_RATE, keep_seconds: float = 20.0):
        self.rate = sample_rate
        self._keep = int(keep_seconds * sample_rate) * 2
        self._buf = bytearray()
        self._start = 0  # byte offset of _buf[0] since start()
        self._lock = threading.Lock()
        self._stream: Any = None

    @property
    def running(self) -> bool:
        return self._stream is not None

    @property
    def position(self) -> int:
        with self._lock:
            return self._start + len(self._buf)

    def feed(self, pcm: bytes) -> None:
        with self._lock:
            self._buf += pcm
            extra = len(self._buf) - self._keep
            if extra > 0:
                del self._buf[:extra]
                self._start += extra

    def read(self, begin: int, end: int) -> bytes:
        with self._lock:
            lo = max(begin, self._start) - self._start
            return bytes(self._buf[lo : end - self._start])

    def start(self) -> None:
        import sounddevice as sd

        with self._lock:
            self._buf.clear()
            self._start = 0
        self._stream = sd.RawInputStream(
            samplerate=self.rate,
            channels=1,
            dtype="int16",
            blocksize=1024,
            callback=lambda data, *_: self.feed(bytes(data)),
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None


def next_window(done: int, now: int, rate: int = _SAMPLE_RATE) -> tuple[int, int] | None:
    """Byte range of the next wake window, or None while too little is new."""
    if now - done < int(_WAKE_STEP * rate) * 2:
        return None
    begin = max(0, done - int(_WAKE_OVERLAP * rate) * 2, now - int(_WAKE_MAX * rate) * 2)
    return begin, now


def load_stt(stt_model: str = "small") -> Any:
    """The local Whisper backend Arise listens with."""
    from openjarvis.core.config import load_config
    from openjarvis.speech._discovery import get_speech_backend

    config = load_config()
    if os.environ.get("ARISE_STT_MODEL"):
        config.speech.model = os.environ["ARISE_STT_MODEL"]
    elif config.speech.model == "base":  # too weak for Tamil
        config.speech.model = stt_model
    if not cloud_allowed():
        config.speech.backend = "faster-whisper"
    stt = get_speech_backend(config)
    if stt is None:
        raise RuntimeError(
            "Speech model load aagala. First time internet venum. "
            "Run: uv sync --extra speech"
        )
    return stt


def tamil_mp3(text: str) -> bytes:
    """MP3 of the online Tamil voice; empty when ARISE_VOICE=off."""
    if os.environ.get("ARISE_VOICE") == "off" or not text.strip():
        return b""
    import asyncio

    import edge_tts  # optional: pip install edge-tts

    async def collect() -> bytes:
        chunks = []
        async for part in edge_tts.Communicate(text, TAMIL_VOICE, rate=VOICE_RATE).stream():
            if part["type"] == "audio":
                chunks.append(part["data"])
        return b"".join(chunks)

    return asyncio.run(collect())


class Voice:
    def __init__(self, stt_model: str = "small") -> None:
        self._stt: Any = load_stt(stt_model)
        self._warned = False
        params = inspect.signature(self._stt.transcribe).parameters
        self._extra: dict[str, Any] = {"vad": True} if "vad" in params else {}
        self._threshold = speech_threshold(measure_noise())
        logger.debug("Mic speech threshold: %.0f", self._threshold)
        self._tap = MicTap()
        self.last_miss = ""
        self._done = 0

    @property
    def threshold(self) -> float:
        return self._threshold

    def _save_debug(self, audio: bytes, text: str) -> None:
        """With ARISE_DEBUG_AUDIO=<folder>, keep each wake window to check later."""
        folder = os.environ.get("ARISE_DEBUG_AUDIO")
        if not folder:
            return
        os.makedirs(folder, exist_ok=True)
        name = time.strftime("%H%M%S")
        with open(os.path.join(folder, f"{name}.wav"), "wb") as f:
            f.write(audio)
        with open(os.path.join(folder, "heard.txt"), "a", encoding="utf-8") as f:
            f.write(f"{name}\t{text}\n")

    def _wake_window(self, keep_mic: bool = False) -> str:
        """Transcribe the newest audio from the always-on mic."""
        if not self._tap.running:
            self._tap.start()
            self._done = 0
        while (window := next_window(self._done, self._tap.position)) is None:
            time.sleep(0.1)
        begin, end = window
        self._done = end
        audio = _to_wav(self._tap.read(begin, end))
        if not has_speech(audio, self._threshold):
            return ""
        text = self._stt.transcribe(audio, language="en", hotwords="Arise").text
        self._save_debug(audio, text)
        if heard_wake_word(text) and not keep_mic:
            self._tap.stop()  # free the mic for the question and the reply
        return text

    def stop_mic(self) -> None:
        """Stop the always-on mic so a question can be recorded."""
        if self._tap.running:
            self._tap.stop()

    def listen(self, *, wake: bool = False, keep_mic: bool = False) -> str:
        """Return the transcript ('' if nothing). With ``wake`` the mic stays on
        between calls until "Arise" is heard."""
        from openjarvis.speech.voice_io import record_until_silence

        if wake:
            return self._wake_window(keep_mic)
        self._tap.stop()
        audio = record_until_silence(
            silence_threshold=int(self._threshold), max_seconds=_COMMAND_SECONDS
        )
        seconds = max(0, len(audio) - 44) / (2 * _SAMPLE_RATE)
        if not has_speech(audio, self._threshold):
            self.last_miss = f"{seconds:.1f}s audio, sattham threshold-ku keezha"
            return ""
        result = self._stt.transcribe(audio, **self._extra)
        if result.language not in ("ta", "en"):
            result = self._stt.transcribe(audio, language="ta", **self._extra)
        if not result.text.strip():
            # The speech filter can drop a quiet or distant question entirely.
            result = self._stt.transcribe(audio, language="ta")
        self._save_debug(audio, f"[kelvi] {result.text}")
        if not result.text.strip():
            self.last_miss = f"{seconds:.1f}s audio, Whisper edhuvum sollala ({result.language})"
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
            asyncio.run(edge_tts.Communicate(text, TAMIL_VOICE, rate=VOICE_RATE).save(path))
            play_audio_file(path)
        finally:
            os.unlink(path)
