"""Full-content conversation search dialog — searches all messages, not just titles."""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout,
    QLineEdit, QListWidget, QListWidgetItem, QLabel, QFrame,
)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QFont

from backend.conversation_search import search_conversations as _search_conversations


class SearchDialog(QDialog):
    conversation_selected = Signal(str)  # conv_id

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint)
        self._sm = settings_manager
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self._do_search)

        self.setMinimumWidth(520)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._setup_ui()

        # Position near top-center of parent
        if parent:
            pw = parent.geometry()
            x = pw.x() + (pw.width() - self.minimumWidth()) // 2
            y = pw.y() + 60
            self.move(x, y)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        frame = QFrame()
        frame.setObjectName("SearchFrame")
        frame.setStyleSheet("""
            QFrame#SearchFrame {
                background: #111113;
                border: 1px solid #3f3f46;
                border-radius: 10px;
            }
        """)
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)

        # Search input
        input_row = QHBoxLayout()
        input_row.setContentsMargins(14, 10, 14, 10)
        self._input = QLineEdit()
        self._input.setPlaceholderText("Search conversations…")
        self._input.setStyleSheet("""
            QLineEdit {
                background: transparent;
                border: none;
                font-size: 15px;
                color: #f4f4f5;
            }
        """)
        self._input.textChanged.connect(lambda _: self._debounce.start())
        self._input.returnPressed.connect(self._accept_top)

        hint = QLabel("Esc to close")
        hint.setStyleSheet("color: #52525b; font-size: 11px;")

        input_row.addWidget(self._input, 1)
        input_row.addWidget(hint)
        fl.addLayout(input_row)

        # Divider
        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setStyleSheet("color: #27272a;")
        fl.addWidget(div)

        # Results
        self._results = QListWidget()
        self._results.setStyleSheet("""
            QListWidget {
                background: transparent;
                border: none;
                outline: none;
            }
            QListWidget::item {
                padding: 8px 14px;
                border-bottom: 1px solid #1f1f23;
            }
            QListWidget::item:selected {
                background: #1e1e28;
            }
            QListWidget::item:hover {
                background: #1a1a1f;
            }
        """)
        self._results.setMaximumHeight(360)
        self._results.itemActivated.connect(self._on_item_activated)
        fl.addWidget(self._results)

        # Empty state
        self._empty_label = QLabel("Start typing to search…")
        self._empty_label.setAlignment(Qt.AlignCenter)
        self._empty_label.setStyleSheet("color: #52525b; padding: 20px;")
        fl.addWidget(self._empty_label)

        layout.addWidget(frame)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        elif event.key() == Qt.Key_Down:
            if self._results.count() > 0:
                self._results.setFocus()
                self._results.setCurrentRow(0)
        elif event.key() == Qt.Key_Up:
            self._input.setFocus()
        else:
            super().keyPressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._input.setFocus()
        self._input.clear()
        self._results.clear()

    def _do_search(self):
        query = self._input.text().strip()
        self._results.clear()

        if not query:
            self._results.setVisible(False)
            self._empty_label.setVisible(True)
            self._empty_label.setText("Start typing to search…")
            self.adjustSize()
            return

        matches = _search_conversations(self._sm, query)

        if not matches:
            self._results.setVisible(False)
            self._empty_label.setVisible(True)
            self._empty_label.setText(f'No results for “{query}”')
            self.adjustSize()
            return

        self._empty_label.setVisible(False)
        self._results.setVisible(True)

        for m in matches:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, m["conv_id"])

            widget = QFrame()
            wl = QVBoxLayout(widget)
            wl.setContentsMargins(0, 2, 0, 2)
            wl.setSpacing(2)

            title_lbl = QLabel(m["title"])
            title_lbl.setStyleSheet("font-weight: bold; font-size: 13px; color: #f4f4f5;")
            snippet_lbl = QLabel(m["snippet"])
            snippet_lbl.setStyleSheet("font-size: 11px; color: #a1a1aa;")
            snippet_lbl.setWordWrap(True)
            wl.addWidget(title_lbl)
            wl.addWidget(snippet_lbl)

            item.setSizeHint(widget.sizeHint())
            self._results.addItem(item)
            self._results.setItemWidget(item, widget)

        self.adjustSize()

    def _accept_top(self):
        if self._results.count() > 0:
            self._results.setCurrentRow(0)
            self._on_item_activated(self._results.currentItem())

    def _on_item_activated(self, item):
        if item:
            conv_id = item.data(Qt.UserRole)
            if conv_id:
                self.conversation_selected.emit(conv_id)
                self.close()
