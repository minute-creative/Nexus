"""First-run wizard: Welcome → Hardware Scan → Model Download."""
from pathlib import Path

from PySide6.QtWidgets import (
    QWizard, QWizardPage, QVBoxLayout, QHBoxLayout,
    QLabel, QProgressBar, QComboBox, QPushButton, QFrame,
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QFont

from ui.app_icon import create_icon


class FirstRunWizard(QWizard):
    """3-page wizard: Welcome → Hardware Scan → Model Download."""

    completed = Signal(str)  # emits chosen model path when done (empty = skipped)

    PAGE_WELCOME = 0
    PAGE_HARDWARE = 1
    PAGE_DOWNLOAD = 2

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._recs = []
        self._selected_rec = None
        self._model_path = ""

        self.setWindowTitle("Welcome to Nexus")
        self.setWindowIcon(create_icon())
        self.setWizardStyle(QWizard.ModernStyle)
        self.setMinimumSize(600, 440)

        # Custom button text
        self.setButtonText(QWizard.NextButton, "Next →")
        self.setButtonText(QWizard.FinishButton, "Start Chatting")
        self.setButtonText(QWizard.CancelButton, "Skip Setup")

        self.addPage(WelcomePage())
        self.addPage(HardwarePage(self))
        self.addPage(DownloadPage(self, settings_manager))

        self.finished.connect(self._on_finished)

    def set_recommendations(self, recs):
        self._recs = recs
        if recs:
            self._selected_rec = recs[0]

    def set_selected_rec(self, rec):
        self._selected_rec = rec

    def set_model_path(self, path: str):
        self._model_path = path

    def _on_finished(self, result):
        if result == QWizard.Accepted:
            self._sm.set("first_run_complete", True)
            self.completed.emit(self._model_path)
        else:
            # Skipped — still mark complete so we don't re-show wizard
            self._sm.set("first_run_complete", True)
            self.completed.emit("")


class WelcomePage(QWizardPage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Welcome to Nexus")
        self.setSubTitle("Your private AI assistant. Everything runs on your machine.")

        layout = QVBoxLayout(self)
        layout.setSpacing(16)

        # Feature bullets
        bullets = [
            ("🔒", "100% Private", "Nothing leaves your computer. No cloud, no telemetry."),
            ("⚡", "Runs Offline", "No internet required after setup. Works anywhere."),
            ("🆓", "Completely Free", "No subscriptions. No API costs. Local models only."),
        ]

        for icon, title, desc in bullets:
            row = QHBoxLayout()
            icon_lbl = QLabel(icon)
            icon_lbl.setFixedWidth(32)
            icon_lbl.setFont(QFont("Segoe UI Emoji", 18))
            text_lbl = QLabel(f"<b>{title}</b> — {desc}")
            text_lbl.setWordWrap(True)
            row.addWidget(icon_lbl, 0, Qt.AlignTop)
            row.addWidget(text_lbl, 1)
            layout.addLayout(row)

        layout.addStretch()
        note = QLabel("This setup takes about 2 minutes. We'll scan your hardware and "
                      "download the best AI model for your PC.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #888; font-style: italic;")
        layout.addWidget(note)


class _HardwareScanWorker(QThread):
    done = Signal(object)  # SystemInfo

    def run(self):
        from backend.hardware_detector import detect_system
        self.done.emit(detect_system())


class HardwarePage(QWizardPage):
    def __init__(self, wizard: FirstRunWizard, parent=None):
        super().__init__(parent)
        self._wizard = wizard
        self._worker = None
        self._hw = None
        self._complete = False

        self.setTitle("Hardware Scan")
        self.setSubTitle("Detecting your PC specs to recommend the right model...")

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # Scan status area
        self._scan_label = QLabel("Scanning hardware…")
        self._scan_label.setAlignment(Qt.AlignCenter)
        self._scan_bar = QProgressBar()
        self._scan_bar.setRange(0, 0)  # indeterminate
        layout.addWidget(self._scan_label)
        layout.addWidget(self._scan_bar)

        # Hardware summary (shown after scan)
        self._hw_frame = QFrame()
        self._hw_frame.setVisible(False)
        hw_layout = QVBoxLayout(self._hw_frame)
        self._hw_label = QLabel()
        self._hw_label.setStyleSheet("font-family: monospace; font-size: 12px;")
        hw_layout.addWidget(self._hw_label)
        layout.addWidget(self._hw_frame)

        # Model selector
        self._model_frame = QFrame()
        self._model_frame.setVisible(False)
        model_layout = QVBoxLayout(self._model_frame)
        model_layout.addWidget(QLabel("<b>Recommended model for your PC:</b>"))
        self._model_combo = QComboBox()
        self._model_combo.currentIndexChanged.connect(self._on_model_changed)
        model_layout.addWidget(self._model_combo)
        self._model_reason = QLabel()
        self._model_reason.setStyleSheet("color: #888; font-size: 12px;")
        self._model_reason.setWordWrap(True)
        model_layout.addWidget(self._model_reason)
        layout.addWidget(self._model_frame)

        layout.addStretch()

    def initializePage(self):
        self._complete = False
        self.completeChanged.emit()
        self._worker = _HardwareScanWorker()
        self._worker.done.connect(self._on_scan_done)
        self._worker.start()

    def isComplete(self):
        return self._complete

    def _on_scan_done(self, hw):
        from backend.hardware_detector import system_summary
        from backend.model_recommender import recommend

        self._hw = hw
        self._scan_bar.setRange(0, 1)
        self._scan_bar.setValue(1)
        self._scan_label.setText("Scan complete ✓")

        # Show hardware summary
        summary = system_summary(hw)
        self._hw_label.setText(summary)
        self._hw_frame.setVisible(True)

        # Populate model choices
        recs = recommend(hw, top_n=4)
        self._wizard.set_recommendations(recs)

        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        for rec in recs:
            label = f"{rec.name} ({rec.size_gb:.1f} GB) — {rec.quality_tier}"
            self._model_combo.addItem(label)
        self._model_combo.blockSignals(False)
        self._model_frame.setVisible(True)

        if recs:
            self._model_combo.setCurrentIndex(0)
            self._on_model_changed(0)

        self._complete = True
        self.completeChanged.emit()

    def _on_model_changed(self, idx):
        recs = self._wizard._recs
        if 0 <= idx < len(recs):
            rec = recs[idx]
            self._wizard.set_selected_rec(rec)
            self._model_reason.setText(
                f"{rec.reason}  ·  ~{rec.estimated_tps:.0f} tokens/sec  ·  "
                f"{rec.size_gb:.1f} GB download"
            )


class DownloadPage(QWizardPage):
    def __init__(self, wizard: FirstRunWizard, settings_manager, parent=None):
        super().__init__(parent)
        self._wizard = wizard
        self._sm = settings_manager
        self._worker = None
        self._complete = False

        self.setTitle("Download Model")
        self.setSubTitle("Downloading your AI model. This is a one-time download.")

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self._model_name_label = QLabel()
        self._model_name_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        layout.addWidget(self._model_name_label)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        layout.addWidget(self._progress_bar)

        self._status_label = QLabel("Preparing download…")
        self._status_label.setStyleSheet("color: #888; font-size: 12px;")
        layout.addWidget(self._status_label)

        self._done_label = QLabel()
        self._done_label.setStyleSheet("color: #4CAF50; font-weight: bold;")
        self._done_label.setVisible(False)
        layout.addWidget(self._done_label)

        skip_btn = QPushButton("Skip — I'll download a model later")
        skip_btn.setFlat(True)
        skip_btn.setStyleSheet("color: #888; font-size: 11px;")
        skip_btn.clicked.connect(self._on_skip)
        layout.addWidget(skip_btn, 0, Qt.AlignLeft)

        layout.addStretch()

    def initializePage(self):
        self._complete = False
        self.completeChanged.emit()

        rec = self._wizard._selected_rec
        if not rec:
            self._on_skip()
            return

        self._model_name_label.setText(rec.name)
        self._status_label.setText("Starting download…")

        # Determine destination path
        models_dir = Path.home() / ".nexus" / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        dest = str(models_dir / rec.filename)

        # Build HuggingFace URL
        url = f"https://huggingface.co/{rec.repo_id}/resolve/main/{rec.filename}"

        from backend.model_downloader import DownloadWorker
        self._worker = DownloadWorker(url, dest)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def isComplete(self):
        return self._complete

    def _on_progress(self, pct: int, speed: str):
        self._progress_bar.setValue(pct)
        self._status_label.setText(f"{pct}%  ·  {speed}")

    def _on_finished(self, path: str):
        self._wizard.set_model_path(path)
        self._progress_bar.setValue(100)
        self._status_label.setVisible(False)
        self._done_label.setText("✓ Download complete! Nexus is ready.")
        self._done_label.setVisible(True)
        self._complete = True
        self.completeChanged.emit()

    def _on_error(self, msg: str):
        self._status_label.setText(f"Download failed: {msg}")
        self._status_label.setStyleSheet("color: #F44336;")
        # Still allow finishing — user can load a model manually
        self._complete = True
        self.completeChanged.emit()

    def _on_skip(self):
        if self._worker:
            self._worker.stop()
        self._wizard.set_model_path("")
        self._complete = True
        self.completeChanged.emit()
        # Jump to finish
        wizard = self.wizard()
        if wizard:
            QTimer.singleShot(0, wizard.accept)
