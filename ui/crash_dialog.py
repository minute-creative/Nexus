"""Dialog shown at startup when a previous crash was detected."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
)


class CrashDialog(QDialog):
    """Shown once on first launch after an unhandled exception."""

    def __init__(self, report: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MiniKeep.ai crashed last time")
        self.setMinimumWidth(520)
        self._setup_ui(report)

    def _setup_ui(self, report: dict):
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(
            "MiniKeep.ai quit unexpectedly last time. The error details are shown below.\n"
            "You can dismiss this — it won't affect your conversations or memory."
        ))

        exc = report.get("exception", "Unknown")
        msg = report.get("message", "")
        layout.addWidget(QLabel(f"<b>{exc}:</b> {msg}"))

        tb = QPlainTextEdit()
        tb.setPlainText(report.get("traceback", "No traceback available."))
        tb.setReadOnly(True)
        tb.setMaximumHeight(200)
        layout.addWidget(tb)

        layout.addWidget(QLabel(
            "No data is sent anywhere. This information stays on your device."
        ))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
