"""Ctrl+/ command palette — searchable list of all app actions."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence


class CommandPalette(QDialog):
    """Keyboard-driven action launcher. Show with Ctrl+/."""

    action_triggered = Signal(str)  # emits action id

    def __init__(self, actions: list[tuple[str, str, str]], parent=None):
        """actions: list of (id, label, shortcut_hint)."""
        super().__init__(parent)
        self._actions = actions

        self.setWindowTitle("Command Palette")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setMinimumWidth(480)
        self.setStyleSheet("""
            QDialog { background:#18181b; border:1px solid #3f3f46; border-radius:10px; }
            QLineEdit { background:#27272a; border:none; border-radius:6px;
                        color:#f4f4f5; font-size:15px; padding:10px 14px; }
            QListWidget { background:transparent; border:none; color:#a1a1aa; font-size:13px; }
            QListWidget::item { padding:8px 14px; border-radius:6px; }
            QListWidget::item:selected { background:#2563eb; color:#fff; }
            QListWidget::item:hover { background:#27272a; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Type a command…")
        self._search.textChanged.connect(self._filter)
        layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.itemActivated.connect(self._on_activate)
        layout.addWidget(self._list)

        self._populate(actions)

    def _populate(self, actions):
        self._list.clear()
        for action_id, label, hint in actions:
            item = QListWidgetItem(f"{label}  {hint}" if hint else label)
            item.setData(Qt.UserRole, action_id)
            self._list.addItem(item)
        if self._list.count():
            self._list.setCurrentRow(0)

    def _filter(self, text: str):
        q = text.lower()
        filtered = [(aid, lbl, hint) for aid, lbl, hint in self._actions
                    if q in lbl.lower() or q in aid.lower()]
        self._populate(filtered)

    def _on_activate(self, item: QListWidgetItem):
        action_id = item.data(Qt.UserRole)
        if action_id:
            self.action_triggered.emit(action_id)
        self.accept()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape:
            self.reject()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            cur = self._list.currentItem()
            if cur:
                self._on_activate(cur)
        elif key == Qt.Key_Down:
            row = self._list.currentRow()
            self._list.setCurrentRow(min(row + 1, self._list.count() - 1))
        elif key == Qt.Key_Up:
            row = self._list.currentRow()
            self._list.setCurrentRow(max(row - 1, 0))
        else:
            super().keyPressEvent(event)
