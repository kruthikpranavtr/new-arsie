"""Claude Code ``Stop`` hook: tell Arise that a Claude task has finished.

Run by Claude Code (desktop app or CLI) after every reply. It only appends one
line to ``~/.openjarvis/arise/events.jsonl``; Arise reads it from there. It uses
the standard library only so that it starts fast, and it never fails the hook.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

EVENTS = Path.home() / ".openjarvis" / "arise" / "events.jsonl"
_MAX_TEXT = 4000


def last_reply(transcript: Path) -> str:
    """Text of the last assistant message in a Claude Code transcript."""
    text = ""
    try:
        with transcript.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"assistant"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") != "assistant":
                    continue
                parts = entry.get("message", {}).get("content", [])
                if isinstance(parts, str):
                    parts = [{"type": "text", "text": parts}]
                found = "\n".join(
                    p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text"
                ).strip()
                if found:
                    text = found
    except OSError:
        pass
    return text[-_MAX_TEXT:]


def turn_seconds(transcript: Path, now: float | None = None) -> float | None:
    """Seconds since the user's last own message (not a tool result), if known."""
    from datetime import datetime

    stamp = None
    try:
        with transcript.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"user"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") != "user":
                    continue
                content = entry.get("message", {}).get("content")
                if isinstance(content, list) and any(
                    isinstance(p, dict) and p.get("type") == "tool_result" for p in content
                ):
                    continue
                stamp = entry.get("timestamp") or stamp
    except OSError:
        return None
    if not stamp:
        return None
    try:
        began = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    return (now or time.time()) - began


def record(payload: dict, events: Path = EVENTS) -> None:
    transcript = Path(payload.get("transcript_path") or "")
    event = {
        "kind": "claude_done",
        "time": time.time(),
        "session": payload.get("session_id", ""),
        "project": Path(payload.get("cwd") or ".").name,
        "text": last_reply(transcript) if transcript.name else "",
        "seconds": turn_seconds(transcript) if transcript.name else None,
    }
    events.parent.mkdir(parents=True, exist_ok=True)
    with events.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def main() -> None:
    try:
        record(json.loads(sys.stdin.read() or "{}"))
    except Exception:
        pass  # never block or fail Claude Code


if __name__ == "__main__":
    main()
