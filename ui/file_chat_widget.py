"""File Chat Widget — search indexed docs + chat about them."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class FileChatWidget(QWidget):
    """Left: search results list. Right: selected excerpt + chat."""

    query_submitted = Signal(str, list)  # (user_query, context_chunks)

    def __init__(self, rag_engine, parent=None):
        super().__init__(parent)
        self._rag = rag_engine
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        from PySide6.QtWidgets import QLineEdit, QPushButton
        # Search bar
        search_row = QHBoxLayout()
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search your documents…")
        self._search_input.returnPressed.connect(self._do_search)
        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self._do_search)
        search_row.addWidget(self._search_input, 1)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Results list
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel("Results"))
        self._results = QListWidget()
        self._results.currentItemChanged.connect(self._on_result_selected)
        left_layout.addWidget(self._results)
        splitter.addWidget(left)

        # Excerpt preview + ask button
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(QLabel("Excerpt"))
        self._excerpt = QTextEdit()
        self._excerpt.setReadOnly(True)
        right_layout.addWidget(self._excerpt, 1)

        ask_row = QHBoxLayout()
        self._ask_input = QLineEdit()
        self._ask_input.setPlaceholderText("Ask about this document…")
        self._ask_input.returnPressed.connect(self._on_ask)
        from PySide6.QtWidgets import QPushButton
        ask_btn = QPushButton("Ask")
        ask_btn.clicked.connect(self._on_ask)
        ask_row.addWidget(self._ask_input, 1)
        ask_row.addWidget(ask_btn)
        right_layout.addLayout(ask_row)
        splitter.addWidget(right)

        splitter.setSizes([250, 450])
        layout.addWidget(splitter, 1)

        self._chunks: list[dict] = []

    def _do_search(self):
        query = self._search_input.text().strip()
        if not query:
            return
        results = self._rag.search(query, top_k=15)
        self._chunks = results
        self._results.clear()
        for r in results:
            fname = r.get("file_name", "?")
            score = r.get("score", 0.0)
            item = QListWidgetItem(f"{fname}  ({score:.2f})")
            item.setData(Qt.ItemDataRole.UserRole, r)
            self._results.addItem(item)
        if results:
            self._results.setCurrentRow(0)

    def _on_result_selected(self, current, _prev):
        if not current:
            return
        r = current.data(Qt.ItemDataRole.UserRole)
        fname = r.get("file_name", "")
        fpath = r.get("file_path", "")
        chunk = r.get("chunk_text", "")
        score = r.get("score", 0.0)
        self._excerpt.setPlainText(
            f"File: {fname}\nPath: {fpath}\nScore: {score:.3f}\n\n{chunk}"
        )

    def _on_ask(self):
        question = self._ask_input.text().strip()
        if not question:
            return
        # Pass top results as context to the caller
        context = self._chunks[:5]
        self.query_submitted.emit(question, context)
        self._ask_input.clear()
