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


_MICRO_TEMPLATES = [
    ("summarize_clip", "Summarize clipboard", "Summarize the clipboard text concisely."),
    ("fix_error", "Fix this error", "Explain and fix this error from my clipboard."),
    ("rewrite_shorter", "Rewrite shorter", "Rewrite the clipboard text to be shorter and clearer."),
    ("translate", "Translate", "Translate the clipboard text into English."),
]


class QuickBar(QFrame):
    """Floating input bar for quick queries and actions.

    Appears on Alt+Space, dismisses on Escape. Shows quick actions & templates
    when input is empty; filters them as the user types.
    """

    query_submitted = Signal(str)
    action_selected = Signal(str, str)
    dismissed = Signal()

    def __init__(self, parent=None, settings_manager=None):
        super().__init__(
            parent,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(680)
        self._sm = settings_manager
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
        self._search_icon = QLabel(">")
        self._search_icon.setProperty("class", "muted")
        self._search_icon.setFixedWidth(18)
        self._input = QLineEdit()
        self._input.setPlaceholderText("Ask MiniKeep.ai anything...")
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

        self._uses_lbl = QLabel()
        self._uses_lbl.setProperty("class", "muted")
        self._refresh_uses_label()
        layout.addWidget(self._uses_lbl)

        outer.addWidget(self._container)

        # Connections
        self._input.textChanged.connect(self._on_text_changed)
        self._input.returnPressed.connect(self._on_return)
        self._input.installEventFilter(self)
        self._list.itemActivated.connect(self._on_item_activated)

        self._populate_actions("")

    def _setup_style(self):
        self._container.setProperty("class", "overlay-panel")
        self._context_label.setProperty("class", "muted")
        self._input.setAccessibleName("Quick assistant prompt")
        self._list.setAccessibleName("Quick action commands")

    # ── Public API ─────────────────────────────────────────────────────────────

    def show_at_center(self):
        from PySide6.QtGui import QCursor
        screen_obj = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        screen = screen_obj.availableGeometry()
        target_w = min(580, max(360, screen.width() - 48))
        self.setFixedWidth(target_w)
        x = screen.x() + (screen.width() - self.width()) // 2
        y = screen.y() + screen.height() // 4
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

    def _refresh_uses_label(self):
        n = 0
        if self._sm is not None:
            v = self._sm.get("quickbar_uses", 0)
            n = v if isinstance(v, int) and not isinstance(v, bool) else 0
        self._uses_lbl.setText(f"Used {n} times")

    def _increment_uses(self):
        if self._sm is not None:
            v = self._sm.get("quickbar_uses", 0)
            n = (v if isinstance(v, int) and not isinstance(v, bool) else 0) + 1
            self._sm.set("quickbar_uses", n)
        self._refresh_uses_label()

    def _populate_actions(self, query: str):
        self._list.clear()
        q = query.lower().strip()
        for action in BUILT_IN_ACTIONS:
            if not q or q in action.label.lower() or q in action.id:
                item = QListWidgetItem(f"{action.icon}  {action.label}")
                item.setData(Qt.UserRole, ("action", action.id))
                self._list.addItem(item)

        if not q:
            for tid, label, tip in _MICRO_TEMPLATES:
                item = QListWidgetItem(f"Template: {label}")
                item.setToolTip(tip)
                item.setData(Qt.UserRole, ("action", tid))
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
        self._increment_uses()
        self.close()
        self.query_submitted.emit(query)

    def _on_item_activated(self, item: QListWidgetItem):
        kind, value = item.data(Qt.UserRole)
        self._increment_uses()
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
