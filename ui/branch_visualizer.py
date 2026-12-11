"""Branch tree visualizer — draws the conversation branch tree as an interactive node graph."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal, QRect, QPoint, QSize
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QFontMetrics

from backend.branch_tree import BranchNode, build_tree

_NODE_W = 140
_NODE_H = 36
_H_GAP = 60    # horizontal gap between levels
_V_GAP = 14    # vertical gap between siblings

_COL_CURRENT   = QColor("#2563eb")
_COL_NORMAL    = QColor("#27272a")
_COL_TEXT      = QColor("#f4f4f5")
_COL_DIM       = QColor("#71717a")
_COL_LINE      = QColor("#3f3f46")
_COL_HOVER     = QColor("#1e3a5f")


class _TreeCanvas(QWidget):
    """Custom widget that paints the branch tree."""
    node_clicked = Signal(str)   # branch_id

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root: BranchNode | None = None
        self._rects: dict[str, QRect] = {}   # branch_id → screen rect
        self._hovered: str | None = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def load(self, conv: dict):
        if not conv or not conv.get("branches"):
            self._root = None
            self._rects = {}
            self.update()
            return
        self._root = build_tree(conv)
        self._layout()
        self.update()

    # ── Layout ──────────────────────────────────────────────────────────────

    def _layout(self):
        """Assign (x, y) positions to every node using a simple recursive layout."""
        self._rects = {}
        if self._root is None:
            return
        self._counter = [0]
        self._assign_positions(self._root, depth=0)
        # Shift all nodes so minimum y ≥ 10
        if self._rects:
            min_y = min(r.y() for r in self._rects.values())
            shift = max(0, 10 - min_y)
            if shift:
                self._rects = {bid: r.translated(0, shift) for bid, r in self._rects.items()}
        # Update canvas size
        if self._rects:
            max_x = max(r.right() for r in self._rects.values()) + 20
            max_y = max(r.bottom() for r in self._rects.values()) + 20
            self.setMinimumSize(max_x, max_y)

    def _assign_positions(self, node: BranchNode, depth: int) -> int:
        """Return the vertical centre of this subtree."""
        if not node.children:
            row = self._counter[0]
            self._counter[0] += 1
            x = 10 + depth * (_NODE_W + _H_GAP)
            y = 10 + row * (_NODE_H + _V_GAP)
            self._rects[node.branch_id] = QRect(x, y, _NODE_W, _NODE_H)
            return y + _NODE_H // 2

        centres = [self._assign_positions(child, depth + 1) for child in node.children]
        mid_y = (centres[0] + centres[-1]) // 2
        x = 10 + depth * (_NODE_W + _H_GAP)
        y = mid_y - _NODE_H // 2
        self._rects[node.branch_id] = QRect(x, y, _NODE_W, _NODE_H)
        return mid_y

    # ── Paint ────────────────────────────────────────────────────────────────

    def paintEvent(self, _event):
        if self._root is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._draw_edges(p, self._root)
        self._draw_nodes(p, self._root)

    def _draw_edges(self, p: QPainter, node: BranchNode):
        pen = QPen(_COL_LINE, 2)
        p.setPen(pen)
        src = self._rects.get(node.branch_id)
        if src is None:
            return
        for child in node.children:
            dst = self._rects.get(child.branch_id)
            if dst is None:
                continue
            x1 = src.right()
            y1 = src.center().y()
            x2 = dst.left()
            y2 = dst.center().y()
            mid_x = (x1 + x2) // 2
            path_points = [
                QPoint(x1, y1), QPoint(mid_x, y1),
                QPoint(mid_x, y2), QPoint(x2, y2),
            ]
            for i in range(len(path_points) - 1):
                p.drawLine(path_points[i], path_points[i + 1])
            self._draw_edges(p, child)

    def _draw_nodes(self, p: QPainter, node: BranchNode):
        rect = self._rects.get(node.branch_id)
        if rect is None:
            return
        # Background
        if node.is_current:
            bg = _COL_CURRENT
        elif self._hovered == node.branch_id:
            bg = _COL_HOVER
        else:
            bg = _COL_NORMAL
        p.setBrush(bg)
        p.setPen(QPen(_COL_LINE, 1))
        p.drawRoundedRect(rect, 6, 6)
        # Label
        font = QFont()
        font.setPointSize(10)
        if node.is_current:
            font.setBold(True)
        p.setFont(font)
        p.setPen(_COL_TEXT)
        label = node.label
        fm = QFontMetrics(font)
        elided = fm.elidedText(label, Qt.ElideRight, rect.width() - 12)
        p.drawText(rect.adjusted(6, 0, -6, -8), Qt.AlignVCenter | Qt.AlignLeft, elided)
        # Message count
        font2 = QFont()
        font2.setPointSize(8)
        p.setFont(font2)
        p.setPen(_COL_DIM)
        p.drawText(rect.adjusted(6, 8, -6, 0), Qt.AlignBottom | Qt.AlignRight,
                   f"{node.message_count} msgs")
        for child in node.children:
            self._draw_nodes(p, child)

    # ── Interaction ──────────────────────────────────────────────────────────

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

    def _hit(self, pos: QPoint) -> str | None:
        for bid, rect in self._rects.items():
            if rect.contains(pos):
                return bid
        return None


class BranchVisualizer(QWidget):
    """Panel that shows the branch tree and emits switch/create signals."""
    switch_requested = Signal(str)   # branch_id
    create_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Branch Tree")
        self.setMinimumSize(400, 300)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("Branch Tree")
        title.setStyleSheet("font-weight:600; font-size:13px; color:#f4f4f5; padding:8px;")
        hdr.addWidget(title)
        hdr.addStretch()
        new_btn = QPushButton("+ New Branch")
        new_btn.setStyleSheet(
            "background:#2563eb;color:#fff;border:none;border-radius:4px;"
            "padding:4px 10px;font-size:12px;"
        )
        new_btn.clicked.connect(self.create_requested.emit)
        hdr.addWidget(new_btn)
        root.addLayout(hdr)

        # Scroll area with canvas
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background:#0d0d0f;border:none;")
        self._canvas = _TreeCanvas()
        self._canvas.node_clicked.connect(self._on_node_clicked)
        scroll.setWidget(self._canvas)
        root.addWidget(scroll)

        # Legend
        legend = QLabel(
            "● current branch   click to switch"
        )
        legend.setStyleSheet("color:#71717a;font-size:11px;padding:4px 8px;")
        root.addWidget(legend)

        self.setStyleSheet("background:#0d0d0f;")

    def load_conversation(self, conv: dict):
        self._canvas.load(conv)

    def _on_node_clicked(self, branch_id: str):
        self.switch_requested.emit(branch_id)
