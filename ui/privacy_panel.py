"""Settings page for everything that can use the internet."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QGroupBox, QLabel, QVBoxLayout, QWidget

# setting, default, label, what it does
_SWITCHES = (
    ("updates.check", True, "Look for a new version when MiniKeep starts",
     "Asks github.com for the latest version number. Nothing about you or your chats is sent."),
    ("agent.web_search", False, "Let the agent search the web",
     "Sends the agent's search words to duckduckgo.com. They can contain words from your chat."),
)


class PrivacyPanel(QWidget):
    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        intro = QLabel(
            "Chats, files and memories stay on this PC. MiniKeep goes online only for the things "
            "switched on here, and when you start something that needs it: a download, reading a "
            "web page, sync to your own folder, or a tool server you added.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        box = QGroupBox("Internet use")
        rows = QVBoxLayout(box)
        for key, default, label, detail in _SWITCHES:
            check = QCheckBox(label)
            check.setChecked(settings_manager.get(key, default) is True)
            check.toggled.connect(lambda on, k=key: settings_manager.set(k, on))
            note = QLabel(detail)
            note.setWordWrap(True)
            note.setProperty("class", "muted")
            rows.addWidget(check)
            rows.addWidget(note)
        layout.addWidget(box)
        layout.addStretch()
