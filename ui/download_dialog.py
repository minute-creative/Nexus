import shutil
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QProgressBar, QFileDialog,
    QGroupBox, QLineEdit, QTabWidget, QWidget, QFormLayout, QFrame,
)
from PySide6.QtCore import Qt

from backend.model_downloader import FEATURED_MODELS, DownloadWorker, default_models_dir


class DownloadDialog(QDialog):
    def __init__(self, settings_manager, parent=None, initial_repo: str = ""):
        # Support Marketplace callers that pass (repo, sm) gracefully
        if isinstance(settings_manager, str) and not initial_repo:
            initial_repo = settings_manager
            settings_manager = parent
            parent = None
        super().__init__(parent)
        self.setWindowTitle("Get an Offline AI Model")
        self.setMinimumSize(600, 500)
        self._sm = settings_manager
        self._worker = None
        self._initial_repo = initial_repo
        self._dest_dir = str(default_models_dir())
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

        dest_grp = QGroupBox("Save models to folder")
        dest_row = QHBoxLayout(dest_grp)
        self.dest_label = QLabel(self._dest_dir)
        self.dest_label.setProperty("class", "muted")
        dest_row.addWidget(self.dest_label, 1)
        btn_browse_dest = QPushButton("Change...")
        btn_browse_dest.setAccessibleName("Change model download folder")
        btn_browse_dest.clicked.connect(self._browse_dest)
        dest_row.addWidget(btn_browse_dest)
        layout.addWidget(dest_grp)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("")
        self.status_label.setProperty("class", "muted")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        btn_row = QHBoxLayout()
        self.btn_action = QPushButton("Download")
        self.btn_action.setProperty("class", "primary")
        self.btn_action.clicked.connect(self._on_action)
        btn_row.addWidget(self.btn_action)

        self.btn_cancel_dl = QPushButton("Cancel Download")
        self.btn_cancel_dl.setProperty("class", "danger")
        self.btn_cancel_dl.setVisible(False)
        self.btn_cancel_dl.clicked.connect(self._cancel_download)
        btn_row.addWidget(self.btn_cancel_dl)

        btn_row.addStretch()
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        self.tabs.currentChanged.connect(self._on_tab_changed)
        if self._initial_repo:
            self.url_edit.setText(self._initial_repo)
            self.tabs.setCurrentIndex(1)
        self._on_tab_changed(self.tabs.currentIndex())

    def _build_featured_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(8)
        layout.setContentsMargins(8, 10, 8, 8)

        layout.addWidget(QLabel("Recommended offline models (runs 100% privately on your PC):"))

        self.model_list = QListWidget()
        self.model_list.setAccessibleName("Featured AI models")
        for m in FEATURED_MODELS:
            item = QListWidgetItem(f"{m['name']}  ({m['size_gb']} GB)\n{m['description']}")
            item.setData(Qt.UserRole, m)
            self.model_list.addItem(item)
        self.model_list.setCurrentRow(0)
        self.model_list.setSpacing(2)
        layout.addWidget(self.model_list)

        self.tabs.addTab(w, "Recommended")

    def _build_custom_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(8, 12, 8, 8)

        info_box = QFrame()
        info_box.setProperty("class", "card")
        il = QVBoxLayout(info_box)
        info = QLabel(
            "Paste a direct model link or HuggingFace repo path:\n"
            "- owner/repo/filename.gguf\n"
            "- https://huggingface.co/owner/repo/blob/main/model.gguf\n"
            "- Any direct .gguf file URL"
        )
        info.setProperty("class", "muted")
        info.setWordWrap(True)
        il.addWidget(info)
        layout.addWidget(info_box)

        form = QFormLayout()
        form.setSpacing(8)

        self.url_edit = QLineEdit()
        self.url_edit.setAccessibleName("Model URL or HuggingFace path")
        self.url_edit.setPlaceholderText("https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/main/Qwen3-8B-Q4_K_M.gguf")
        form.addRow("Model link:", self.url_edit)

        self.filename_edit = QLineEdit()
        self.filename_edit.setAccessibleName("Custom filename")
        self.filename_edit.setPlaceholderText("Auto-detected from link if blank")
        form.addRow("File name:", self.filename_edit)

        layout.addLayout(form)
        layout.addStretch()

        self.tabs.addTab(w, "Download by Link")

    def _build_import_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(8, 12, 8, 8)

        info_box = QFrame()
        info_box.setProperty("class", "card")
        il = QVBoxLayout(info_box)
        info = QLabel(
            "Already have an offline AI model file (.gguf) on this PC?\n"
            "Select it below to use it directly without copying."
        )
        info.setProperty("class", "muted")
        info.setWordWrap(True)
        il.addWidget(info)
        layout.addWidget(info_box)

        self.import_path_label = QLabel("No file selected")
        self.import_path_label.setProperty("class", "muted")
        self.import_path_label.setWordWrap(True)
        layout.addWidget(self.import_path_label)

        btn_browse = QPushButton("Choose Model File...")
        btn_browse.setProperty("class", "primary")
        btn_browse.clicked.connect(self._browse_model_file)
        layout.addWidget(btn_browse)

        layout.addStretch()
        self.tabs.addTab(w, "Open Local File")

    def _repolish_status(self, variant: str):
        self.status_label.setProperty("class", variant)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def _on_tab_changed(self, idx: int):
        labels = ["Download", "Download", "Use Selected File"]
        if 0 <= idx < len(labels):
            self.btn_action.setText(labels[idx])

    def _browse_dest(self):
        d = QFileDialog.getExistingDirectory(self, "Select Download Folder", self._dest_dir)
        if d:
            self._dest_dir = d
            self.dest_label.setText(d)

    def _browse_model_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Offline AI Model", "", "GGUF Models (*.gguf);;All Files (*)"
        )
        if path:
            self.import_path_label.setText(path)
            if self._sm:
                self._sm.set("model.path", path)
            self.status_label.setText(f"Ready to use: {Path(path).name}")
            self._repolish_status("status-ok")

    def _on_action(self):
        idx = self.tabs.currentIndex()
        if idx == 2:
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
            need_gb = float(m.get("size_gb", 0))
        else:
            url = self.url_edit.text().strip()
            if not url:
                self.status_label.setText("Paste a model link or HuggingFace path first.")
                self._repolish_status("status-warn")
                return
            filename = self.filename_edit.text().strip()
            if not filename:
                filename = url.rstrip("/").split("/")[-1]
                if not filename.endswith(".gguf"):
                    filename += ".gguf"
            need_gb = 0.0

        dest_path = Path(self._dest_dir) / filename
        try:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            free_gb = shutil.disk_usage(dest_path.parent).free / (1024 ** 3)
            if need_gb > 0 and free_gb < need_gb + 0.5:
                self.status_label.setText(
                    f"Not enough disk space ({free_gb:.1f} GB free, need ~{need_gb + 0.5:.1f} GB). "
                    "Choose a smaller model or change the save folder."
                )
                self._repolish_status("status-err")
                return
        except Exception:
            pass

        self._start_download(url, str(dest_path))

    def _start_download(self, url: str, dest_path: str):
        self.btn_action.setVisible(False)
        self.btn_cancel_dl.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        filename = Path(dest_path).name
        self._repolish_status("muted")
        self.status_label.setText(f"Connecting to download {filename}...")

        self._worker = DownloadWorker(url, dest_path)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _cancel_download(self):
        if self._worker and self._worker.isRunning():
            self.status_label.setText("Cancelling download...")
            self._worker.stop()

    def _on_progress(self, pct: int, speed: str):
        self.progress_bar.setValue(pct)
        self.status_label.setText(f"{pct}%  -  {speed}")

    def _on_finished(self, path: str):
        self.progress_bar.setValue(100)
        self._repolish_status("status-ok")
        self.status_label.setText(f"Saved: {Path(path).name}")
        self.btn_cancel_dl.setVisible(False)
        self.btn_action.setVisible(True)
        if self._sm:
            self._sm.set("model.path", path)

    def _on_error(self, msg: str):
        self._repolish_status("status-err")
        if msg == "Cancelled":
            self.status_label.setText("Download cancelled. You can pick another model or retry.")
        else:
            self.status_label.setText(
                f"Download stopped ({msg[:120]}). Check your internet connection and click Download to retry."
            )
        self.btn_cancel_dl.setVisible(False)
        self.btn_action.setVisible(True)
        self.progress_bar.setVisible(False)

    def reject(self):
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(2000)
        super().reject()
