"""Full-screen overlay for capturing a screen region."""

from __future__ import annotations

from PySide6.QtCore import Qt, QRect, QPoint, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QScreen, QPixmap
from PySide6.QtWidgets import QWidget, QApplication


class ScreenCapture(QWidget):
    """Full-screen translucent overlay. User drags to select a region."""

    captured = Signal(QPixmap)
    cancelled = Signal()

    def __init__(self):
        super().__init__(
            None,
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(Qt.CrossCursor)
        self._start: QPoint | None = None
        self._end: QPoint | None = None
        self._screenshot: QPixmap | None = None

    def start(self):
        """Take a background screenshot and show the overlay."""
        screen: QScreen = QApplication.primaryScreen()
        self._screenshot = screen.grabWindow(0)
        self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()

    # ── Qt events ────────────────────────────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
            self.cancelled.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = event.position().toPoint()
            self._end = self._start

    def mouseMoveEvent(self, event):
        if self._start is not None:
            self._end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._start and self._end:
            rect = QRect(self._start, self._end).normalized()
            if rect.width() > 4 and rect.height() > 4 and self._screenshot:
                cropped = self._screenshot.copy(rect)
                self.close()
                self.captured.emit(cropped)
            else:
                self._start = None
                self._end = None
                self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        # Dim the whole screen
        painter.fillRect(self.rect(), QColor(0, 0, 0, 100))

        if self._start and self._end:
            sel = QRect(self._start, self._end).normalized()
            # Clear the selection area so user can see what's captured
            if self._screenshot:
                painter.drawPixmap(sel, self._screenshot, sel)
            pen = QPen(QColor("#22d3ee"), 2)
            painter.setPen(pen)
            painter.drawRect(sel)
