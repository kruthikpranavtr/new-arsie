"""Keep prompts and audio on this laptop unless the user opts in to cloud."""

from __future__ import annotations

import os


def cloud_allowed() -> bool:
    return os.environ.get("ARISE_ALLOW_CLOUD") == "1"


def require_local(engine_key: str) -> None:
    """Refuse an engine that sends text to an outside provider."""
    from openjarvis.core.registry import EngineRegistry

    remote = engine_key in ("multi", "") or (
        EngineRegistry.contains(engine_key)
        and getattr(EngineRegistry.get(engine_key), "is_cloud", False)
    )
    if remote and not cloud_allowed():
        raise RuntimeError(
            f"'{engine_key}' is a cloud engine. Start Ollama, "
            "or set ARISE_ALLOW_CLOUD=1 to allow it."
        )
