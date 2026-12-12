"""Compact sync status indicator for the sidebar."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton


_STATUS_MAP = {
    "synced":   ("#4CAF50", "Synced"),
    "syncing":  ("#2196F3", "Syncing…"),
    "offline":  ("#9E9E9E", "Offline"),
    "conflict": ("#FF9800", "Conflict — click to resolve"),
    "error":    ("#F44336", "Sync error"),
    "idle":     ("#9E9E9E", "Not synced"),
}


class SyncStatusWidget(QFrame):
    """Small row showing current sync state with a coloured dot."""

    sync_requested    = Signal()
    setup_requested   = Signal()
    conflict_clicked  = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)

        self._dot = QLabel("●")
        self._dot.setFixedWidth(12)
        self._label = QLabel("Not configured")
        self._action = QPushButton("Enable Sync")
        self._action.setFlat(True)
        self._action.clicked.connect(self._on_action_clicked)

        layout.addWidget(self._dot)
        layout.addWidget(self._label, 1)
        layout.addWidget(self._action)

        self._current_status = ""

    def set_status(self, status: str):
        self._current_status = status
        color, text = _STATUS_MAP.get(status, ("#9E9E9E", status))
        self._dot.setStyleSheet(f"color: {color}; font-size: 10px;")
        self._label.setText(text)
        if status in ("synced", "syncing", "offline", "error", "idle"):
            self._action.setText("Sync now")
        elif status == "conflict":
            self._action.setText("Resolve")
        else:
            self._action.setText("Enable Sync")

    def set_configured(self, configured: bool):
        if not configured:
            self._dot.setProperty("class", "muted")
            self._dot.setStyleSheet("")
            self._label.setText("Not configured")
            self._action.setText("Enable Sync")

    def _on_action_clicked(self):
        if self._current_status == "conflict":
            self.conflict_clicked.emit()
        elif self._current_status == "":
            self.setup_requested.emit()
        else:
            self.sync_requested.emit()
