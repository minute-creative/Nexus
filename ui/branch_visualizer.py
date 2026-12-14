"""Branch tree visualizer — interactive node graph of conversation drafts."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal, QRect, QPoint
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QFontMetrics

from backend.branch_tree import BranchNode, build_tree
from ui.theme import get_palette

_NODE_W = 152
_NODE_H = 40
_H_GAP = 56
_V_GAP = 14


class _TreeCanvas(QWidget):
    """Custom widget that paints the branch tree using active theme tokens."""
    node_clicked = Signal(str)

    def __init__(self, theme_mode: str = "dark", accent: str = "#8B5CF6", parent=None):
        super().__init__(parent)
        self._root: BranchNode | None = None
        self._rects: dict[str, QRect] = {}
        self._hovered: str | None = None
        self._theme_mode = theme_mode
        self._accent = accent
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Conversation draft tree graph")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_theme(self, theme_mode: str, accent: str):
        self._theme_mode = theme_mode
        self._accent = accent
        self.update()

    def load(self, conv: dict):
        if not conv or not conv.get("branches"):
            self._root = None
            self._rects = {}
            self.update()
            return
        self._root = build_tree(conv)
        self._layout()
        self.update()

    def _layout(self):
        self._rects = {}
        if self._root is None:
            return
        self._counter = [0]
        self._assign_positions(self._root, depth=0)
        if self._rects:
            min_y = min(r.y() for r in self._rects.values())
            shift = max(0, 10 - min_y)
            if shift:
                self._rects = {bid: r.translated(0, shift) for bid, r in self._rects.items()}
            max_x = max(r.right() for r in self._rects.values()) + 20
            max_y = max(r.bottom() for r in self._rects.values()) + 20
            self.setMinimumSize(max_x, max_y)

    def _assign_positions(self, node: BranchNode, depth: int) -> int:
        if not node.children:
            row = self._counter[0]
            self._counter[0] += 1
            x = 12 + depth * (_NODE_W + _H_GAP)
            y = 12 + row * (_NODE_H + _V_GAP)
            self._rects[node.branch_id] = QRect(x, y, _NODE_W, _NODE_H)
            return y + _NODE_H // 2

        centres = [self._assign_positions(child, depth + 1) for child in node.children]
        mid_y = (centres[0] + centres[-1]) // 2
        x = 12 + depth * (_NODE_W + _H_GAP)
        y = mid_y - _NODE_H // 2
        self._rects[node.branch_id] = QRect(x, y, _NODE_W, _NODE_H)
        return mid_y

    def paintEvent(self, _event):
        if self._root is None:
            return
        pal = get_palette(self._theme_mode, self._accent)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._draw_edges(p, self._root, pal)
        self._draw_nodes(p, self._root, pal)

    def _draw_edges(self, p: QPainter, node: BranchNode, pal: dict):
        p.setPen(QPen(QColor(pal["border_strong"]), 2))
        src = self._rects.get(node.branch_id)
        if src is None:
            return
        for child in node.children:
            dst = self._rects.get(child.branch_id)
            if dst is None:
                continue
            x1, y1 = src.right(), src.center().y()
            x2, y2 = dst.left(), dst.center().y()
            mid_x = (x1 + x2) // 2
            pts = [QPoint(x1, y1), QPoint(mid_x, y1), QPoint(mid_x, y2), QPoint(x2, y2)]
            for i in range(len(pts) - 1):
                p.drawLine(pts[i], pts[i + 1])
            self._draw_edges(p, child, pal)

    def _draw_nodes(self, p: QPainter, node: BranchNode, pal: dict):
        rect = self._rects.get(node.branch_id)
        if rect is None:
            return
        if node.is_current:
            bg = QColor(pal["accent"])
            fg = QColor(pal["accent_text"])
            sub_fg = QColor(pal["accent_text"])
            border = QColor(pal["accent"])
        elif self._hovered == node.branch_id:
            bg = QColor(pal["bg_hover"])
            fg = QColor(pal["text_primary"])
            sub_fg = QColor(pal["text_secondary"])
            border = QColor(pal["accent"])
        else:
            bg = QColor(pal["bg_input"])
            fg = QColor(pal["text_primary"])
            sub_fg = QColor(pal["text_muted"])
            border = QColor(pal["border"])

        p.setBrush(bg)
        p.setPen(QPen(border, 1.5))
        p.drawRoundedRect(rect, 8, 8)

        font = QFont()
        font.setPointSize(10)
        if node.is_current:
            font.setBold(True)
        p.setFont(font)
        p.setPen(fg)
        fm = QFontMetrics(font)
        elided = fm.elidedText(node.label, Qt.ElideRight, rect.width() - 14)
        p.drawText(rect.adjusted(8, 2, -8, -14), Qt.AlignVCenter | Qt.AlignLeft, elided)

        font2 = QFont()
        font2.setPointSize(9)
        p.setFont(font2)
        p.setPen(sub_fg)
        p.drawText(rect.adjusted(8, 12, -8, -2), Qt.AlignBottom | Qt.AlignRight, f"{node.message_count} msgs")

        for child in node.children:
            self._draw_nodes(p, child, pal)

    def mouseMoveEvent(self, event):
        bid = self._hit(event.pos())
        if bid != self._hovered:
            self._hovered = bid
            self.update()
        self.setCursor(Qt.PointingHandCursor if bid else Qt.ArrowCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            bid = self._hit(event.pos())
            if bid:
                self.node_clicked.emit(bid)

    def keyPressEvent(self, event):
        keys = list(self._rects.keys())
        if not keys:
            return
        if event.key() in (Qt.Key_Right, Qt.Key_Down):
            idx = (keys.index(self._hovered) + 1) % len(keys) if self._hovered in keys else 0
            self._hovered = keys[idx]
            self.update()
        elif event.key() in (Qt.Key_Left, Qt.Key_Up):
            idx = (keys.index(self._hovered) - 1) % len(keys) if self._hovered in keys else 0
            self._hovered = keys[idx]
            self.update()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self._hovered:
            self.node_clicked.emit(self._hovered)
        else:
            super().keyPressEvent(event)

    def _hit(self, pos: QPoint) -> str | None:
        for bid, rect in self._rects.items():
            if rect.contains(pos):
                return bid
        return None


class BranchVisualizer(QWidget):
    """Panel that shows the conversation draft tree and emits switch/create signals."""
    switch_requested = Signal(str)
    create_requested = Signal()

    def __init__(self, parent=None, theme_mode: str = "dark", accent: str = "#8B5CF6"):
        super().__init__(parent)
        self.setWindowTitle("Conversation Drafts")
        self.setMinimumSize(420, 320)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        hdr = QHBoxLayout()
        title = QLabel("Conversation Drafts")
        title.setProperty("class", "heading")
        hdr.addWidget(title)
        hdr.addStretch()
        new_btn = QPushButton("+ New Draft")
        new_btn.setProperty("class", "primary")
        new_btn.setAccessibleName("Create new conversation branch")
        new_btn.clicked.connect(self.create_requested.emit)
        hdr.addWidget(new_btn)
        root.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._canvas = _TreeCanvas(theme_mode=theme_mode, accent=accent)
        self._canvas.node_clicked.connect(self._on_node_clicked)
        scroll.setWidget(self._canvas)
        root.addWidget(scroll, 1)

        legend = QLabel("Active draft is highlighted. Click or use Arrow keys + Enter to switch.")
        legend.setProperty("class", "muted")
        root.addWidget(legend)

    def load_conversation(self, conv: dict):
        self._canvas.load(conv)

    def _on_node_clicked(self, branch_id: str):
        self.switch_requested.emit(branch_id)
