"""Programmatic G4 Capsule mark icon for MiniKeep.ai (window, taskbar, tray, .ico)."""
from pathlib import Path
import struct

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)


def _draw_icon(size: int = 64, accent: str = "#8B5CF6") -> QPixmap:
    """Render the MiniKeep.ai G4 Capsule mark at the requested square pixel size."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)

    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)

    s = size / 64.0

    # Squircle background gradient (#171D35 -> #080910)
    bg_grad = QLinearGradient(0.0, 0.0, float(size), float(size))
    bg_grad.setColorAt(0.0, QColor("#171D35"))
    bg_grad.setColorAt(1.0, QColor("#080910"))

    inset = 0.7 * s
    bg_rect = QRectF(inset, inset, size - 2.0 * inset, size - 2.0 * inset)
    border_pen = QPen(QColor(167, 139, 250, 82), max(1.0, 1.4 * s))
    p.setPen(border_pen)
    p.setBrush(bg_grad)
    p.drawRoundedRect(bg_rect, 16.0 * s, 16.0 * s)

    stroke_w = max(1.5, 5.2 * s)

    # Left white vault bracket
    left_path = QPainterPath()
    left_path.moveTo(32.0 * s, 15.0 * s)
    left_path.lineTo(24.0 * s, 15.0 * s)
    left_path.cubicTo(19.0 * s, 15.0 * s, 15.0 * s, 19.0 * s, 15.0 * s, 24.0 * s)
    left_path.lineTo(15.0 * s, 40.0 * s)
    left_path.cubicTo(15.0 * s, 45.0 * s, 19.0 * s, 49.0 * s, 24.0 * s, 49.0 * s)
    left_path.lineTo(32.0 * s, 49.0 * s)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#FFFFFF"), stroke_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(left_path)

    # Right translucent indigo vault bracket
    right_path = QPainterPath()
    right_path.moveTo(32.0 * s, 15.0 * s)
    right_path.lineTo(40.0 * s, 15.0 * s)
    right_path.cubicTo(45.0 * s, 15.0 * s, 49.0 * s, 19.0 * s, 49.0 * s, 24.0 * s)
    right_path.lineTo(49.0 * s, 40.0 * s)
    right_path.cubicTo(49.0 * s, 45.0 * s, 45.0 * s, 49.0 * s, 40.0 * s, 49.0 * s)
    right_path.lineTo(32.0 * s, 49.0 * s)
    p.setPen(QPen(QColor(129, 140, 248, 122), stroke_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(right_path)

    # Center electric capsule core (#67E8F9 -> #F0ABFC)
    core_grad = QLinearGradient(QPointF(0.0, 23.0 * s), QPointF(0.0, 41.0 * s))
    core_grad.setColorAt(0.0, QColor("#67E8F9"))
    core_grad.setColorAt(1.0, QColor("#F0ABFC"))
    p.setPen(Qt.NoPen)
    p.setBrush(core_grad)
    p.drawRoundedRect(
        QRectF(28.5 * s, 23.0 * s, 7.0 * s, 18.0 * s),
        3.5 * s,
        3.5 * s,
    )

    p.end()
    return pix


def create_pixmap(size: int = 64, accent: str = "#8B5CF6") -> QPixmap:
    """Return a single square QPixmap of the G4 Capsule mark."""
    return _draw_icon(size, accent)


def create_icon(accent: str = "#8B5CF6") -> QIcon:
    """Return a multi-resolution QIcon for window titlebars, taskbar, and tray."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_draw_icon(sz, accent))
    return icon


def _pixmap_to_png_bytes(pix: QPixmap) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    pix.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def generate_ico(output_path: str | Path, accent: str = "#8B5CF6") -> str:
    """Write a multi-resolution Windows .ico (PNG frames) to output_path."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sizes = (16, 24, 32, 48, 64, 128, 256)
    frames = [(sz, _pixmap_to_png_bytes(_draw_icon(sz, accent))) for sz in sizes]

    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    payloads = []
    for sz, png_bytes in frames:
        w = 0 if sz >= 256 else sz
        h = 0 if sz >= 256 else sz
        entries.append(
            struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(png_bytes), offset)
        )
        payloads.append(png_bytes)
        offset += len(png_bytes)

    out.write_bytes(header + b"".join(entries) + b"".join(payloads))
    return str(out)
