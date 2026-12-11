"""The one saved signature, kept between sources."""

from __future__ import annotations

from pathlib import Path


def signature_path() -> Path:
    return Path.home() / ".local" / "share" / "pdf-editor" / "signature.png"


def load_signature() -> bytes | None:
    path = signature_path()
    if not path.is_file():
        return None
    data = path.read_bytes()
    return data or None


def save_signature(data: bytes) -> None:
    path = signature_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
