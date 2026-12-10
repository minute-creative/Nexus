"""Generate the Nexus app icon programmatically using QPainter.

Produces a hexagonal gradient icon at any size. Also generates
a multi-resolution .ico file for the Windows exe build.
"""
import math
from pathlib import Path

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (
    QIcon, QPixmap, QPainter, QColor, QLinearGradient,
    QPainterPath, QFont, QPen, QRadialGradient, QImage,
)


def _draw_icon(size: int, accent: str = "#2563eb") -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)

    cx, cy = size / 2, size / 2
    r = size * 0.44

    # Hexagon path
    hex_path = QPainterPath()
    for i in range(6):
        angle = math.radians(60 * i - 30)
        x = cx + r * math.cos(angle)
        y = cy + r * math.sin(angle)
        if i == 0:
            hex_path.moveTo(x, y)
        else:
            hex_path.lineTo(x, y)
    hex_path.closeSubpath()

    # Background gradient fill
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(accent))
    grad.setColorAt(1.0, QColor("#7c3aed"))
    p.setBrush(grad)
    p.setPen(Qt.NoPen)
    p.drawPath(hex_path)

    # Inner glow
    glow = QRadialGradient(cx, cy * 0.75, r * 0.6)
    glow.setColorAt(0.0, QColor(255, 255, 255, 50))
    glow.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(glow)
    p.drawPath(hex_path)

    # "N" letter
    letter_size = int(size * 0.42)
    font = QFont("Segoe UI", letter_size)
    font.setWeight(QFont.Bold)
    p.setFont(font)
    p.setPen(QPen(QColor(255, 255, 255, 240)))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, "N")

    p.end()
    return pix


def create_icon(accent: str = "#2563eb") -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_draw_icon(sz, accent))
    return icon


def generate_ico(output_path: str, accent: str = "#2563eb"):
    """Generate a Windows .ico file with multiple resolutions."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = []
    for sz in sizes:
        pix = _draw_icon(sz, accent)
        images.append(pix.toImage().convertToFormat(QImage.Format_ARGB32))

    # Write ICO format manually
    num = len(images)
    header = bytearray(6)
    header[2] = 1  # ICO type
    header[4] = num & 0xFF
    header[5] = (num >> 8) & 0xFF

    entries = bytearray()
    data_blocks = []
    offset = 6 + 16 * num

    for img in images:
        w, h = img.width(), img.height()
        # Convert to PNG bytes
        from PySide6.QtCore import QBuffer, QIODevice
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        png_bytes = bytes(buf.data())
        buf.close()

        entry = bytearray(16)
        entry[0] = w if w < 256 else 0
        entry[1] = h if h < 256 else 0
        entry[4] = 1  # color planes
        entry[6] = 32  # bits per pixel
        # data size
        ds = len(png_bytes)
        entry[8] = ds & 0xFF
        entry[9] = (ds >> 8) & 0xFF
        entry[10] = (ds >> 16) & 0xFF
        entry[11] = (ds >> 24) & 0xFF
        # offset
        entry[12] = offset & 0xFF
        entry[13] = (offset >> 8) & 0xFF
        entry[14] = (offset >> 16) & 0xFF
        entry[15] = (offset >> 24) & 0xFF
        entries.extend(entry)
        data_blocks.append(png_bytes)
        offset += ds

    with open(out, "wb") as f:
        f.write(header)
        f.write(entries)
        for block in data_blocks:
            f.write(block)
