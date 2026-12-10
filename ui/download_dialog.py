import os
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QProgressBar, QFileDialog,
    QGroupBox, QLineEdit, QTabWidget, QWidget, QFormLayout,
    QFrame,
)
from PySide6.QtCore import Qt

from backend.model_downloader import FEATURED_MODELS, DownloadWorker


class DownloadDialog(QDialog):
    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Model")
        self.setMinimumSize(600, 500)
        self._sm = settings_manager
        self._worker = None
        self._dest_dir = str(Path.home() / "nexus-models")
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 16, 16, 16)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        self._build_featured_tab()
        self._build_custom_tab()
        self._build_import_tab()

        # Shared: destination folder
        dest_grp = QGroupBox("Save to folder")
        dest_row = QHBoxLayout(dest_grp)
        self.dest_label = QLabel(self._dest_dir)
        self.dest_label.setStyleSheet("color: #a1a1aa; font-size: 12px;")
        dest_row.addWidget(self.dest_label, 1)
        btn_browse_dest = QPushButton("Change…")
        btn_browse_dest.clicked.connect(self._browse_dest)
        dest_row.addWidget(btn_browse_dest)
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
        self.btn_action = QPushButton("Download")
        self.btn_action.setProperty("class", "primary")
        self.btn_action.clicked.connect(self._on_action)
        btn_row.addWidget(self.btn_action)

        self.btn_cancel_dl = QPushButton("Cancel Download")
        self.btn_cancel_dl.setVisible(False)
        self.btn_cancel_dl.clicked.connect(self._cancel_download)
        btn_row.addWidget(self.btn_cancel_dl)

        btn_row.addStretch()
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._on_tab_changed(0)

    def _build_featured_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(8)
        layout.setContentsMargins(0, 8, 0, 0)

        layout.addWidget(QLabel("Select a model:"))

        self.model_list = QListWidget()
        for m in FEATURED_MODELS:
            item = QListWidgetItem(f"{m['name']}  ({m['size_gb']} GB)\n{m['description']}")
            item.setData(Qt.UserRole, m)
            self.model_list.addItem(item)
        self.model_list.setCurrentRow(0)
        self.model_list.setSpacing(2)
        layout.addWidget(self.model_list)

        self.tabs.addTab(w, "Featured Models")

    def _build_custom_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(0, 12, 0, 0)

        info = QLabel(
            "Paste any of these:\n"
            "• Direct URL:  https://example.com/model.gguf\n"
            "• HuggingFace repo:  owner/repo/filename.gguf\n"
            "• HuggingFace URL:  https://huggingface.co/owner/repo/blob/main/model.gguf\n"
            "• llama.cpp release URL or any other direct .gguf link"
        )
        info.setStyleSheet("color: #71717a; font-size: 12px; padding: 8px; background: #111113; border-radius: 6px;")
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QFormLayout()
        form.setSpacing(8)

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/main/qwen3-8b-q4_k_m.gguf")
        form.addRow("URL / repo path:", self.url_edit)

        self.filename_edit = QLineEdit()
        self.filename_edit.setPlaceholderText("model.gguf  (auto-detected from URL if blank)")
        form.addRow("Save as filename:", self.filename_edit)

        layout.addLayout(form)
        layout.addStretch()

        self.tabs.addTab(w, "Custom URL")

    def _build_import_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(0, 12, 0, 0)

        info = QLabel(
            "Already have a .gguf file on your computer?\n"
            "Browse to it and Nexus will use it directly — no copy needed."
        )
        info.setStyleSheet("color: #71717a; font-size: 12px; padding: 8px; background: #111113; border-radius: 6px;")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.import_path_label = QLabel("No file selected")
        self.import_path_label.setStyleSheet("color: #a1a1aa; font-size: 12px; padding: 4px;")
        self.import_path_label.setWordWrap(True)
        layout.addWidget(self.import_path_label)

        btn_browse = QPushButton("Browse for .gguf file…")
        btn_browse.setProperty("class", "primary")
        btn_browse.clicked.connect(self._browse_model_file)
        layout.addWidget(btn_browse)

        layout.addStretch()
        self.tabs.addTab(w, "Import Local File")

    def _on_tab_changed(self, idx: int):
        labels = ["Download", "Download", "Use This Model"]
        self.btn_action.setText(labels[idx])

    def _browse_dest(self):
        d = QFileDialog.getExistingDirectory(self, "Select Download Folder", self._dest_dir)
        if d:
            self._dest_dir = d
            self.dest_label.setText(d)

    def _browse_model_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select GGUF Model", "", "GGUF Files (*.gguf);;All Files (*)"
        )
        if path:
            self.import_path_label.setText(path)
            self._sm.set("model.path", path)
            self.status_label.setText(f"✓ Model set to: {path}")
            self.status_label.setStyleSheet("font-size: 12px; color: #22c55e;")

    def _on_action(self):
        idx = self.tabs.currentIndex()
        if idx == 2:
            # Import — already handled by browse
            path = self.import_path_label.text()
            if path and path != "No file selected":
                self.accept()
            return

        if idx == 0:
            item = self.model_list.currentItem()
            if not item:
                return
            m = item.data(Qt.UserRole)
            url = f"https://huggingface.co/{m['repo']}/resolve/main/{m['filename']}"
            filename = m["filename"]
        else:
            url = self.url_edit.text().strip()
            if not url:
                self.status_label.setText("Please enter a URL or repo path.")
                return
            filename = self.filename_edit.text().strip()
            if not filename:
                # Auto-detect filename from URL
                filename = url.rstrip("/").split("/")[-1]
                if not filename.endswith(".gguf"):
                    filename += ".gguf"

        dest_path = str(Path(self._dest_dir) / filename)
        self._start_download(url, dest_path)

    def _start_download(self, url: str, dest_path: str):
        self.btn_action.setVisible(False)
        self.btn_cancel_dl.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        filename = Path(dest_path).name
        self.status_label.setStyleSheet("font-size: 12px; color: #71717a;")
        self.status_label.setText(f"Downloading {filename}…")

        self._worker = DownloadWorker(url, dest_path)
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
        self.status_label.setStyleSheet("font-size: 12px; color: #22c55e;")
        self.status_label.setText(f"✓ Saved: {path}")
        self.btn_cancel_dl.setVisible(False)
        self.btn_action.setVisible(True)
        self._sm.set("model.path", path)

    def _on_error(self, msg: str):
        self.status_label.setStyleSheet("font-size: 12px; color: #ef4444;")
        self.status_label.setText(f"✗ {msg}")
        self.btn_cancel_dl.setVisible(False)
        self.btn_action.setVisible(True)
        self.progress_bar.setVisible(False)
