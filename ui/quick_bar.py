"""Floating command-palette style quick bar (Alt+Space)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from backend.quick_actions import BUILT_IN_ACTIONS, QuickAction


class QuickBar(QFrame):
    """Floating input bar for quick queries and actions.

    Appears on Alt+Space, dismisses on Escape. Shows quick actions when input
    is empty; filters them as the user types.
    """

    query_submitted = Signal(str)        # user typed a free-form question
    action_selected = Signal(str, str)   # (action_id, clipboard_text)
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(
            parent,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(680)
        self._clipboard_text = ""
        self._setup_ui()
        self._setup_style()

    # ── Setup ─────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._container = QFrame()
        self._container.setObjectName("quickbar_container")
        layout = QVBoxLayout(self._container)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Input row
        input_row = QHBoxLayout()
        self._search_icon = QLabel("🔍")
        self._search_icon.setFixedWidth(24)
        self._input = QLineEdit()
        self._input.setPlaceholderText("Ask Nexus anything…")
        self._input.setObjectName("quickbar_input")
        input_row.addWidget(self._search_icon)
        input_row.addWidget(self._input)
        layout.addLayout(input_row)

        # Clipboard context hint
        self._context_label = QLabel()
        self._context_label.setObjectName("quickbar_context")
        self._context_label.setVisible(False)
        layout.addWidget(self._context_label)

        # Results / actions list
        self._list = QListWidget()
        self._list.setObjectName("quickbar_list")
        self._list.setMaximumHeight(280)
        self._list.setFocusPolicy(Qt.NoFocus)
        layout.addWidget(self._list)

        outer.addWidget(self._container)

        # Connections
        self._input.textChanged.connect(self._on_text_changed)
        self._input.returnPressed.connect(self._on_return)
        self._input.installEventFilter(self)
        self._list.itemActivated.connect(self._on_item_activated)

        self._populate_actions("")

    def _setup_style(self):
        self._container.setStyleSheet("""
            QFrame#quickbar_container {
                background: #18181b;
                border: 1px solid #3f3f46;
                border-radius: 10px;
            }
            QLineEdit#quickbar_input {
                background: transparent;
                border: none;
                color: #fafafa;
                font-size: 16px;
                padding: 4px 0;
            }
            QLabel#quickbar_context {
                color: #71717a;
                font-size: 12px;
                padding-left: 28px;
            }
            QListWidget#quickbar_list {
                background: transparent;
                border: none;
                color: #d4d4d8;
                font-size: 13px;
            }
            QListWidget#quickbar_list::item {
                padding: 6px 8px;
                border-radius: 6px;
            }
            QListWidget#quickbar_list::item:selected,
            QListWidget#quickbar_list::item:hover {
                background: #3f3f46;
                color: #fafafa;
            }
        """)

    # ── Public API ─────────────────────────────────────────────────────────────

    def show_at_center(self):
        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - self.width()) // 2
        y = screen.height() // 4
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self._input.clear()
        self._input.setFocus()
        self._detect_clipboard()

    def show_with_selection(self, text: str):
        """Pre-load clipboard text as context (Ctrl+Shift+N flow)."""
        self._clipboard_text = text
        self.show_at_center()

    # ── Slots ──────────────────────────────────────────────────────────────────

    def _detect_clipboard(self):
        clip = QApplication.clipboard().text().strip()
        self._clipboard_text = clip
        if clip:
            preview = clip[:80] + ("…" if len(clip) > 80 else "")
            self._context_label.setText(f"Clipboard: {preview}")
            self._context_label.setVisible(True)
        else:
            self._context_label.setVisible(False)

    def _on_text_changed(self, text: str):
        self._populate_actions(text)

    def _populate_actions(self, query: str):
        self._list.clear()
        q = query.lower().strip()
        for action in BUILT_IN_ACTIONS:
            if not q or q in action.label.lower() or q in action.id:
                item = QListWidgetItem(f"{action.icon}  {action.label}")
                item.setData(Qt.UserRole, ("action", action.id))
                self._list.addItem(item)

        if q and self._list.count() == 0:
            item = QListWidgetItem(f'Ask: "{query}"')
            item.setData(Qt.UserRole, ("query", query))
            self._list.addItem(item)

    def _on_return(self):
        query = self._input.text().strip()
        if not query:
            self.close()
            self.dismissed.emit()
            return
        self.close()
        self.query_submitted.emit(query)

    def _on_item_activated(self, item: QListWidgetItem):
        kind, value = item.data(Qt.UserRole)
        self.close()
        if kind == "action":
            self.action_selected.emit(value, self._clipboard_text)
        else:
            self.query_submitted.emit(value)

    # ── Keyboard navigation ────────────────────────────────────────────────────

    def eventFilter(self, obj, event):
        if obj is self._input and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key_Down:
                self._list.setFocus()
                if self._list.count():
                    self._list.setCurrentRow(0)
                return True
            if event.key() == Qt.Key_Escape:
                self.close()
                self.dismissed.emit()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key_Escape:
            self.close()
            self.dismissed.emit()
