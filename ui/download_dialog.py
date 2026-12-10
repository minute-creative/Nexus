from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QProgressBar, QFileDialog,
    QGroupBox, QDialogButtonBox,
)
from PySide6.QtCore import Qt
from pathlib import Path

from backend.model_downloader import FEATURED_MODELS, DownloadWorker


class DownloadDialog(QDialog):
    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Download Model")
        self.setMinimumSize(560, 420)
        self._sm = settings_manager
        self._worker = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        layout.addWidget(QLabel("Select a model to download:"))

        self.model_list = QListWidget()
        for m in FEATURED_MODELS:
            item = QListWidgetItem(f"{m['name']}  ({m['size_gb']} GB)\n{m['description']}")
            item.setData(Qt.UserRole, m)
            self.model_list.addItem(item)
        self.model_list.setCurrentRow(0)
        self.model_list.setSpacing(2)
        layout.addWidget(self.model_list, 1)

        # Destination
        dest_grp = QGroupBox("Save to")
        dest_layout = QHBoxLayout(dest_grp)
        default_dir = str(Path.home() / "nexus-models")
        self.dest_edit = QLabel(default_dir)
        self.dest_edit.setStyleSheet("color: #a1a1aa; font-size: 12px;")
        dest_layout.addWidget(self.dest_edit, 1)
        btn_browse = QPushButton("Change…")
        btn_browse.clicked.connect(self._browse_dest)
        dest_layout.addWidget(btn_browse)
        layout.addWidget(dest_grp)

        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet("font-size: 12px; color: #71717a;")
        layout.addWidget(self.status_label)

        # Buttons
        btn_row = QHBoxLayout()
        self.btn_download = QPushButton("Download")
        self.btn_download.setProperty("class", "primary")
        self.btn_download.clicked.connect(self._start_download)
        btn_row.addWidget(self.btn_download)

        self.btn_cancel_dl = QPushButton("Cancel Download")
        self.btn_cancel_dl.setVisible(False)
        self.btn_cancel_dl.clicked.connect(self._cancel_download)
        btn_row.addWidget(self.btn_cancel_dl)

        btn_row.addStretch()
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        self._dest_dir = default_dir

    def _browse_dest(self):
        d = QFileDialog.getExistingDirectory(self, "Select Download Folder", self._dest_dir)
        if d:
            self._dest_dir = d
            self.dest_edit.setText(d)

    def _start_download(self):
        item = self.model_list.currentItem()
        if not item:
            return
        m = item.data(Qt.UserRole)

        self.btn_download.setVisible(False)
        self.btn_cancel_dl.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.status_label.setText(f"Downloading {m['filename']}…")

        self._worker = DownloadWorker(m["repo"], m["filename"], self._dest_dir)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _cancel_download(self):
        if self._worker:
            self._worker.stop()

    def _on_progress(self, pct: int, speed: str):
        self.progress_bar.setValue(pct)
        self.status_label.setText(f"{pct}%  —  {speed}")

    def _on_finished(self, path: str):
        self.progress_bar.setValue(100)
        self.status_label.setText(f"✓ Saved to: {path}")
        self.btn_cancel_dl.setVisible(False)
        self.btn_download.setVisible(True)
        self._sm.set("model.path", path)

    def _on_error(self, msg: str):
        self.status_label.setText(f"✗ Error: {msg}")
        self.btn_cancel_dl.setVisible(False)
        self.btn_download.setVisible(True)
        self.progress_bar.setVisible(False)
