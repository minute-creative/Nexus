"""Vision / image input manager — handles image encoding and LLaVA-style prompts."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap


def encode_image_b64(source) -> str | None:
    """Encode a QPixmap, file path, or PIL Image as base64 PNG for vision models.

    Returns None if encoding fails or required libraries are unavailable.
    """
    pil_image = _to_pil(source)
    if pil_image is None:
        return None
    buf = io.BytesIO()
    pil_image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def build_vision_messages(text: str, image_source) -> list[dict]:
    """Build an OpenAI-compatible messages list with an image content block.

    Compatible with LLaVA and other vision models that accept base64 images.
    Returns a simple text-only messages list if encoding fails (graceful fallback).
    """
    b64 = encode_image_b64(image_source)
    if b64 is None:
        return [{"role": "user", "content": text}]
    return [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                {"type": "text", "text": text},
            ],
        }
    ]


def is_vision_model(model_path: str) -> bool:
    """Heuristic: return True if the model filename suggests vision capability."""
    name = Path(model_path).name.lower()
    return any(kw in name for kw in ("llava", "vision", "moondream", "cogvlm", "bakllava", "minicpm-v"))


class VisionManager:
    """Manages vision-capable model state and image queue."""

    def __init__(self):
        self._pending_image = None   # QPixmap or PIL Image waiting to be sent
        self._pending_b64: str | None = None

    def attach_image(self, source) -> bool:
        """Attach an image to the next outgoing message. Returns True if encoded OK."""
        b64 = encode_image_b64(source)
        if b64 is None:
            return False
        self._pending_image = source
        self._pending_b64 = b64
        return True

    def has_pending(self) -> bool:
        return self._pending_b64 is not None

    def consume_messages(self, text: str) -> list[dict]:
        """Build messages list consuming the pending image (clears it)."""
        if self._pending_b64 is None:
            return [{"role": "user", "content": text}]
        b64 = self._pending_b64
        self._pending_image = None
        self._pending_b64 = None
        return [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    {"type": "text", "text": text},
                ],
            }
        ]

    def clear(self):
        self._pending_image = None
        self._pending_b64 = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _to_pil(source):
    """Convert QPixmap, file path string, or PIL Image to PIL Image."""
    try:
        from PIL import Image
    except ImportError:
        return None

    if isinstance(source, (str, Path)):
        try:
            return Image.open(str(source))
        except (FileNotFoundError, OSError):
            return None

    # QPixmap → PIL
    try:
        from PySide6.QtGui import QPixmap
        from PySide6.QtCore import QBuffer, QIODeviceBase
        if isinstance(source, QPixmap):
            buf = QBuffer()
            buf.open(QIODeviceBase.WriteOnly)
            source.save(buf, "PNG")
            return Image.open(io.BytesIO(bytes(buf.data())))
    except (ImportError, Exception):
        pass

    # Already a PIL Image
    if hasattr(source, "tobytes"):
        return source

    return None
