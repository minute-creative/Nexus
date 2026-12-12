"""LoRA fine-tuning panel — train a LoRA adapter on your documents."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QLineEdit, QSpinBox, QDoubleSpinBox, QFileDialog,
    QPlainTextEdit, QProgressBar, QTabWidget, QFrame,
    QMessageBox, QFormLayout,
)
from PySide6.QtCore import Qt, QThread, Signal

from backend.finetune_manager import (
    DatasetBuilder, FinetuneConfig, FinetuneWorker, check_dependencies,
)


class _DatasetWorker(QThread):
    done = Signal(int, str)
    failed = Signal(str)

    def __init__(self, folder: Path, out: Path, parent=None):
        super().__init__(parent)
        self._folder = folder
        self._out = out

    def run(self):
        try:
            count = DatasetBuilder(self._out).build_from_folder(self._folder)
            self.done.emit(count, self._folder.name)
        except Exception as e:
            self.failed.emit(str(e))


class _InstallDepsWorker(QThread):
    done = Signal(int, str, str)

    def run(self):
        from backend.finetune_manager import install_dependencies
        result = install_dependencies()
        self.done.emit(result.returncode, result.stdout or "", result.stderr or "")


class FinetunePanel(QWidget):
    def __init__(self, model_manager=None, context_manager=None, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._cm = context_manager
        self._worker = None
        self._prep_worker = None
        self._install_worker = None
        self._dataset_path: Path | None = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        hdr = QLabel("Custom Model Training (LoRA)")
        hdr.setProperty("class", "heading")
        layout.addWidget(hdr)
        layout.addWidget(QLabel(
            "Train an adapter on your documents or conversation history to personalize model tone.",
            wordWrap=True,
        ))

        ok, missing = check_dependencies()
        if not ok:
            banner = QFrame()
            banner.setProperty("class", "banner-warn")
            bl = QHBoxLayout(banner)
            bl.addWidget(QLabel(
                f"Training requires additional packages: {', '.join(missing)}. "
                "Click Install to set up automatically (requires internet).",
                wordWrap=True,
            ), 1)
            self._btn_install_deps = QPushButton("Install")
            self._btn_install_deps.clicked.connect(self._install_deps)
            bl.addWidget(self._btn_install_deps)
            layout.addWidget(banner)

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        # Tab 1: Data
        data_tab = QWidget()
        dl = QVBoxLayout(data_tab)
        dl.setContentsMargins(12, 12, 12, 12)
        dl.setSpacing(10)
        lbl_td = QLabel("Training Data")
        lbl_td.setProperty("class", "heading")
        dl.addWidget(lbl_td)
        dl.addWidget(QLabel("Pick a folder of documents, or use your conversation history.", wordWrap=True))

        folder_row = QHBoxLayout()
        self._folder_label = QLabel("No folder selected")
        self._folder_label.setProperty("class", "muted")
        folder_row.addWidget(self._folder_label, 1)
        btn_folder = QPushButton("Select Folder...")
        btn_folder.clicked.connect(self._pick_folder)
        folder_row.addWidget(btn_folder)
        dl.addLayout(folder_row)

        dl.addWidget(QLabel("or", alignment=Qt.AlignCenter))

        btn_convs = QPushButton("Use My Conversation History")
        btn_convs.clicked.connect(self._use_conversations)
        dl.addWidget(btn_convs)

        self._data_status = QLabel("")
        self._data_status.setProperty("class", "status-ok")
        dl.addWidget(self._data_status)
        dl.addStretch()
        tabs.addTab(data_tab, "1. Data")

        # Tab 2: Model
        model_tab = QWidget()
        ml = QFormLayout(model_tab)
        ml.setContentsMargins(12, 12, 12, 12)
        ml.setSpacing(10)
        self._base_model = QLineEdit("TinyLlama/TinyLlama-1.1B-Chat-v1.0")
        self._base_model.setPlaceholderText("HuggingFace model name or local folder path")
        ml.addRow("Base model:", self._base_model)
        ml.addRow("", QLabel(
            "Use a HuggingFace model name or a local model folder path.",
            wordWrap=True,
        ))
        self._output_dir = QLineEdit(str(Path.home() / ".nexus" / "lora_adapters" / "my_adapter"))
        ml.addRow("Save adapter to:", self._output_dir)
        tabs.addTab(model_tab, "2. Model")

        # Tab 3: Hyperparameters
        hp_tab = QWidget()
        hl = QFormLayout(hp_tab)
        hl.setContentsMargins(12, 12, 12, 12)
        hl.setSpacing(10)
        self._lora_rank = QSpinBox()
        self._lora_rank.setRange(4, 128)
        self._lora_rank.setValue(16)
        self._lora_rank.setToolTip("Higher rank gives more capacity but uses more memory (16 recommended).")
        hl.addRow("LoRA rank:", self._lora_rank)
        self._epochs = QSpinBox()
        self._epochs.setRange(1, 20)
        self._epochs.setValue(3)
        hl.addRow("Epochs:", self._epochs)
        self._lr = QDoubleSpinBox()
        self._lr.setRange(1e-5, 1e-3)
        self._lr.setSingleStep(1e-5)
        self._lr.setDecimals(5)
        self._lr.setValue(2e-4)
        hl.addRow("Learning rate:", self._lr)
        self._batch_size = QSpinBox()
        self._batch_size.setRange(1, 32)
        self._batch_size.setValue(4)
        hl.addRow("Batch size:", self._batch_size)
        tabs.addTab(hp_tab, "3. Parameters")

        # Tab 4: Train
        train_tab = QWidget()
        tl = QVBoxLayout(train_tab)
        tl.setContentsMargins(12, 12, 12, 12)
        tl.setSpacing(8)

        btn_row = QHBoxLayout()
        self._btn_train = QPushButton("Start Training")
        self._btn_train.setProperty("class", "primary")
        self._btn_train.setFixedHeight(36)
        self._btn_train.clicked.connect(self._start_training)
        btn_row.addWidget(self._btn_train)
        self._btn_stop = QPushButton("Stop")
        self._btn_stop.setProperty("class", "danger")
        self._btn_stop.setVisible(False)
        self._btn_stop.clicked.connect(self._stop_training)
        btn_row.addWidget(self._btn_stop)
        btn_row.addStretch()
        tl.addLayout(btn_row)

        self._progress = QProgressBar()
        self._progress.setFixedHeight(8)
        self._progress.setTextVisible(False)
        self._progress.setVisible(False)
        tl.addWidget(self._progress)

        self._status_label = QLabel("")
        self._status_label.setProperty("class", "muted")
        tl.addWidget(self._status_label)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        tl.addWidget(self._log, 1)
        tabs.addTab(train_tab, "4. Train")

    def _pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Training Data Folder")
        if not folder:
            return
        out = Path.home() / ".nexus" / "finetune_datasets" / "dataset.jsonl"
        self._folder_label.setText(f"Preparing {Path(folder).name}...")
        self._data_status.setText("Scanning files...")
        self._prep_worker = _DatasetWorker(Path(folder), out, self)
        self._prep_worker.done.connect(lambda count, name: self._on_dataset_ready(out, count, name))
        self._prep_worker.failed.connect(lambda err: self._data_status.setText(f"Error: {err}"))
        self._prep_worker.start()

    def _on_dataset_ready(self, out: Path, count: int, name: str):
        self._dataset_path = out
        self._folder_label.setText(name)
        self._data_status.setText(f"{count} training samples prepared")

    def _use_conversations(self):
        if not self._cm:
            QMessageBox.warning(self, "No data", "Conversation history is not available.")
            return
        convs = []
        try:
            convs = list(self._cm._conversations.values()) if hasattr(self._cm, "_conversations") else []
        except Exception:
            pass
        if not convs:
            QMessageBox.information(self, "No conversations", "No conversation history found yet.")
            return
        out = Path.home() / ".nexus" / "finetune_datasets" / "conversations.jsonl"
        count = DatasetBuilder(out).build_from_conversations(convs)
        self._dataset_path = out
        self._folder_label.setText("Conversation history")
        self._data_status.setText(f"{count} training pairs from conversations")

    def _install_deps(self):
        if self._install_worker and self._install_worker.isRunning():
            return
        if hasattr(self, "_btn_install_deps"):
            self._btn_install_deps.setEnabled(False)
        self._log.appendPlainText("Installing training dependencies (this may take a few minutes)...")
        self._install_worker = _InstallDepsWorker(self)
        self._install_worker.done.connect(self._on_deps_installed)
        self._install_worker.start()

    def _on_deps_installed(self, rc: int, out: str, err: str):
        if hasattr(self, "_btn_install_deps"):
            self._btn_install_deps.setEnabled(True)
        if out:
            self._log.appendPlainText(out)
        if rc == 0:
            self._log.appendPlainText("Installation complete. Restart Nexus to enable training.")
        else:
            self._log.appendPlainText(f"Install failed:\n{err}")

    def _start_training(self):
        if not self._dataset_path or not self._dataset_path.exists():
            QMessageBox.warning(self, "No data", "Prepare training data first (Tab 1).")
            return
        config = FinetuneConfig(
            base_model=self._base_model.text().strip(),
            dataset_path=self._dataset_path,
            output_dir=Path(self._output_dir.text().strip()),
            lora_rank=self._lora_rank.value(),
            lora_alpha=self._lora_rank.value() * 2,
            epochs=self._epochs.value(),
            learning_rate=self._lr.value(),
            batch_size=self._batch_size.value(),
        )
        self._log.clear()
        self._progress.setValue(0)
        self._progress.setVisible(True)
        self._btn_train.setVisible(False)
        self._btn_stop.setVisible(True)

        self._worker = FinetuneWorker(config, parent=self)
        self._worker.progress.connect(self._on_progress)
        self._worker.log_line.connect(self._log.appendPlainText)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _stop_training(self):
        if self._worker:
            self._worker.stop()

    def _on_progress(self, pct: int, msg: str):
        self._progress.setValue(pct)
        self._status_label.setText(msg)

    def _on_finished(self, success: bool, path_or_error: str):
        self._btn_train.setVisible(True)
        self._btn_stop.setVisible(False)
        if success:
            self._progress.setValue(100)
            self._status_label.setText(f"Training complete - adapter saved to {path_or_error}")
        else:
            self._status_label.setText(f"Error: {path_or_error}")
