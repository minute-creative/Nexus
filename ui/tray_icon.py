"""System tray icon for MiniKeep.ai — minimizes to tray instead of quitting."""
from PySide6.QtWidgets import QSystemTrayIcon, QMenu
from PySide6.QtCore import Signal

from ui.app_icon import create_icon


class NexusTrayIcon(QSystemTrayIcon):
    show_requested = Signal()
    quit_requested = Signal()
    new_chat_requested = Signal()
    toggle_theme_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setIcon(create_icon())
        self.setToolTip("MiniKeep.ai — Local AI")
        self._build_menu()
        self.activated.connect(self._on_activated)

    def _build_menu(self):
        menu = QMenu()
        menu.addAction("Open MiniKeep.ai", self.show_requested.emit)
        menu.addAction("New Chat", self.new_chat_requested.emit)
        menu.addSeparator()
        self._status_action = menu.addAction("No model loaded")
        self._status_action.setEnabled(False)
        menu.addSeparator()
        menu.addAction("Toggle Theme", self.toggle_theme_requested.emit)
        menu.addSeparator()
        menu.addAction("Quit MiniKeep.ai", self.quit_requested.emit)
        self.setContextMenu(menu)

    def set_status(self, text: str):
        self._status_action.setText(text)

    def set_generating(self, generating: bool):
        self.setToolTip("MiniKeep.ai — Generating..." if generating else "MiniKeep.ai — Ready")

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:  # single-click
            self.show_requested.emit()
