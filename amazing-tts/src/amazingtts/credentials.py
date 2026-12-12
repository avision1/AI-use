import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_selected = ContextVar("gemini_credential", default=None)


@contextmanager
def google_env(path: Path):
    from dotenv import dotenv_values

    with path.open(encoding="utf-8") as stream:
        values = dotenv_values(stream=stream, interpolate=False)
    key = next((value.strip() for name, value in values.items()
                if name in ("GOOGLE_API_KEY", "GOOGLE_API_KEY2") and value and value.strip()), None)
    if not key:
        raise ValueError("No supported Google API credential in the specified file")
    token = _selected.set(key)
    try:
        yield
    finally:
        _selected.reset(token)


def gemini_key() -> str:
    key = _selected.get() or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise ValueError("Set GEMINI_API_KEY in the process environment")
    return key
