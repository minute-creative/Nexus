"""Conversation search panel — full-text and semantic search over all conversations."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QLabel, QPushButton,
)


class SearchPanel(QWidget):
    """Floating/docked search panel for conversations."""

    conversation_selected = Signal(str)  # emits conversation id

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._debounce = QTimer()
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._run_search)
        self._index = None  # ConversationIndex, injected via set_index
        self._setup_ui()

    def set_index(self, index):
        """Inject a ConversationIndex instance for semantic search."""
        self._index = index

    # ── UI ────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        search_row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Search conversations…")
        self._input.textChanged.connect(self._debounce.start)
        self._input.setClearButtonEnabled(True)
        search_row.addWidget(self._input, 1)
        self._clear_btn = QPushButton("✕")
        self._clear_btn.setFixedWidth(28)
        self._clear_btn.setStyleSheet("border: none; color: #71717a;")
        self._clear_btn.clicked.connect(self._input.clear)
        search_row.addWidget(self._clear_btn)
        layout.addLayout(search_row)

        self._status = QLabel("")
        self._status.setStyleSheet("color: #71717a; font-size: 11px;")
        layout.addWidget(self._status)

        self._results = QListWidget()
        self._results.setStyleSheet(
            "QListWidget { background: #18181b; border: 1px solid #3f3f46; border-radius: 6px; }"
            "QListWidget::item { padding: 8px; border-bottom: 1px solid #27272a; color: #f4f4f5; }"
            "QListWidget::item:selected { background: #2563eb; }"
        )
        self._results.itemDoubleClicked.connect(self._on_item_activated)
        layout.addWidget(self._results, 1)

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _run_search(self):
        query = self._input.text().strip()
        if not query:
            self._results.clear()
            self._status.setText("")
            return

        self._status.setText("Searching…")
        results = []

        if self._index is not None:
            try:
                results = self._index.search(query, top_k=20)
            except Exception:
                pass

        if not results:
            # Fallback: load from settings manager and simple substring search
            try:
                convs = self._sm.list_conversations() if hasattr(self._sm, "list_conversations") else []
                for c in convs:
                    if query.lower() in str(c.get("title", "")).lower():
                        results.append({
                            "id": c.get("id", ""),
                            "title": c.get("title", "Untitled"),
                            "preview": "",
                            "score": 1.0,
                        })
            except Exception:
                pass

        self._results.clear()
        for r in results:
            title = r.get("title") or r.get("id", "")
            preview = r.get("preview", "")
            item = QListWidgetItem()
            item.setData(Qt.UserRole, r.get("id", ""))
            if preview:
                item.setText(f"{title}\n{preview[:80]}")
            else:
                item.setText(title)
            self._results.addItem(item)

        count = len(results)
        self._status.setText(f"{count} result{'s' if count != 1 else ''}")

    def _on_item_activated(self, item: QListWidgetItem):
        conv_id = item.data(Qt.UserRole)
        if conv_id:
            self.conversation_selected.emit(conv_id)

    def focus_input(self):
        self._input.setFocus()
        self._input.selectAll()
