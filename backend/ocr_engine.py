"""OCR extraction from images. Tries Windows.Media.Ocr first, falls back to pytesseract."""

from __future__ import annotations


def ocr_image(source) -> str:
    """Extract text from a QPixmap, PIL Image, or file path.

    Returns extracted text or empty string if no OCR engine is available.
    """
    pil_image = _to_pil(source)
    if pil_image is None:
        return ""

    text = _try_windows_ocr(pil_image)
    if text is not None:
        return text

    text = _try_tesseract(pil_image)
    if text is not None:
        return text

    return ""


def is_available() -> bool:
    """Return True if at least one OCR backend is usable."""
    try:
        import winrt  # noqa: F401
        return True
    except ImportError:
        pass
    try:
        import pytesseract  # noqa: F401
        return True
    except ImportError:
        pass
    return False


# ── Helpers ──────────────────────────────────────────────────────────────────

def _to_pil(source):
    """Convert QPixmap, PIL Image, or file path to PIL Image."""
    try:
        from PIL import Image
    except ImportError:
        return None

    if isinstance(source, str):
        try:
            return Image.open(source)
        except (FileNotFoundError, OSError):
            return None

    # Try QPixmap → PIL
    try:
        from PySide6.QtGui import QPixmap
        from PySide6.QtCore import QBuffer, QIODevice
        import io
        if isinstance(source, QPixmap):
            buf = QBuffer()
            buf.open(QIODevice.WriteOnly)
            source.save(buf, "PNG")
            return Image.open(io.BytesIO(bytes(buf.data())))
    except ImportError:
        pass

    # Already a PIL Image
    if hasattr(source, "tobytes"):
        return source

    return None


def _try_windows_ocr(pil_image) -> str | None:
    """Use Windows.Media.Ocr.OcrEngine (built-in on Windows 10+)."""
    try:
        import asyncio
        import io
        import winrt.windows.media.ocr as ocr
        import winrt.windows.storage.streams as streams
        import winrt.windows.graphics.imaging as imaging

        async def _run():
            engine = ocr.OcrEngine.try_create_from_user_profile_languages()
            if engine is None:
                return None
            buf = io.BytesIO()
            pil_image.save(buf, format="PNG")
            data = buf.getvalue()
            stream = streams.InMemoryRandomAccessStream()
            writer = streams.DataWriter(stream)
            writer.write_bytes(list(data))
            await writer.store_async()
            stream.seek(0)
            decoder = await imaging.BitmapDecoder.create_async(stream)
            bitmap = await decoder.get_software_bitmap_async()
            result = await engine.recognize_async(bitmap)
            return result.text

        return asyncio.run(_run())
    except Exception:
        return None


def _try_tesseract(pil_image) -> str | None:
    try:
        import pytesseract
        return pytesseract.image_to_string(pil_image)
    except Exception:
        return None
