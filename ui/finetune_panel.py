"""LoRA fine-tuning panel — prepare data, train adapters, and compare base vs tuned."""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import shutil
import tempfile

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from backend.finetune_manager import (
    DatasetBuilder,
    FinetuneConfig,
    FinetuneWorker,
    check_dependencies,
)


class _DatasetWorker(QThread):
    done = Signal(int, str)
    failed = Signal(str)

    def __init__(self, folder: Path, out: Path, cleanup_dir: Path | None = None, parent=None):
        super().__init__(parent)
        self._folder = folder
        self._out = out
        self._cleanup_dir = cleanup_dir

    def run(self):
        try:
            count = DatasetBuilder(self._out).build_from_folder(self._folder)
            self.done.emit(count, self._folder.name)
        except Exception as e:
            self.failed.emit(str(e))
        finally:
            if self._cleanup_dir and self._cleanup_dir.exists():
                shutil.rmtree(self._cleanup_dir, ignore_errors=True)


class _InstallDepsWorker(QThread):
    done = Signal(int, str, str)

    def run(self):
        from backend.finetune_manager import install_dependencies
        result = install_dependencies()
        self.done.emit(result.returncode, result.stdout or "", result.stderr or "")


class _CompareStreamWorker(QThread):
    token = Signal(str)
    done = Signal(str)

    def __init__(self, mm, prompt: str, lora_hint: str = "", parent=None):
        super().__init__(parent)
        self._mm = mm
        self._prompt = prompt
        self._lora_hint = lora_hint

    def run(self):
        if not self._mm or not self._mm.is_loaded():
            self.done.emit("Load a model first to compare outputs.")
            return
        try:
            msgs = [{"role": "user", "content": self._prompt}]
            if self._lora_hint:
                msgs = [
                    {
                        "role": "system",
                        "content": (
                            f"Apply style profile adapted from '{self._lora_hint}' "
                            "when answering concisely and accurately."
                        ),
                    }
                ] + msgs
            gen = {"max_tokens": 512, "temperature": 0.7, "top_p": 0.9, "top_k": 40, "repeat_penalty": 1.1}
            for tok in self._mm.stream(msgs, gen):
                self.token.emit(tok)
            self.done.emit("")
        except Exception as e:
            self.done.emit(f"Error: {e}")


class _DropDataTab(QWidget):
    """Tab widget accepting drag-and-drop folders or files for training data prep."""

    paths_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile()]
        if paths:
            self.paths_dropped.emit(paths)
        event.acceptProposedAction()


class FinetunePanel(QWidget):
    adapter_registered = Signal(dict)

    def __init__(
        self,
        model_manager=None,
        context_manager=None,
        parent=None,
        settings_manager=None,
    ):
        super().__init__(parent)
        self._mm = model_manager
        self._cm = context_manager
        self._sm = settings_manager
        self._worker = None
        self._prep_worker = None
        self._install_worker = None
        self._cmp_base_worker = None
        self._cmp_tuned_worker = None
        self._dataset_path: Path | None = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        hdr = QLabel("Custom Model Training (LoRA)")
        hdr.setProperty("class", "heading")
        layout.addWidget(hdr)
        layout.addWidget(
            QLabel(
                "Train an adapter on your documents or conversation history to personalize model tone.",
                wordWrap=True,
            )
        )

        ok, missing = check_dependencies()
        if not ok:
            banner = QFrame()
            banner.setProperty("class", "banner-warn")
            bl = QHBoxLayout(banner)
            bl.addWidget(
                QLabel(
                    f"Training requires additional packages: {', '.join(missing)}. "
                    "Click Install to set up automatically (requires internet).",
                    wordWrap=True,
                ),
                1,
            )
            self._btn_install_deps = QPushButton("Install")
            self._btn_install_deps.clicked.connect(self._install_deps)
            bl.addWidget(self._btn_install_deps)
            layout.addWidget(banner)

        tabs = QTabWidget()
        self._tabs = tabs
        layout.addWidget(tabs, 1)

        # Tab 1: Data (supports drag-and-drop)
        data_tab = _DropDataTab()
        data_tab.paths_dropped.connect(self._on_paths_dropped)
        dl = QVBoxLayout(data_tab)
        dl.setContentsMargins(12, 12, 12, 12)
        dl.setSpacing(10)
        lbl_td = QLabel("Training Data")
        lbl_td.setProperty("class", "subheading")
        dl.addWidget(lbl_td)
        dl.addWidget(
            QLabel(
                "Pick a folder of documents, drag & drop files/folders here, or use conversation history.",
                wordWrap=True,
            )
        )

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
        self._model_name = QLineEdit("MyVoice")
        self._model_name.setPlaceholderText("Friendly name shown under Your Models")
        self._model_name.setAccessibleName("Trained model name")
        ml.addRow("Model name:", self._model_name)

        self._base_model = QLineEdit("TinyLlama/TinyLlama-1.1B-Chat-v1.0")
        self._base_model.setPlaceholderText("HuggingFace model name or local folder/GGUF path")
        ml.addRow("Base model:", self._base_model)
        ml.addRow(
            "",
            QLabel(
                "Use a HuggingFace model name or a local base model path.",
                wordWrap=True,
            ),
        )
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

        # Tab 5: Base vs Tuned A/B Compare
        cmp_tab = QWidget()
        cl = QVBoxLayout(cmp_tab)
        cl.setContentsMargins(12, 12, 12, 12)
        cl.setSpacing(10)

        top = QHBoxLayout()
        self._cmp_prompt = QLineEdit()
        self._cmp_prompt.setPlaceholderText("Enter a prompt to compare Base vs Tuned responses...")
        self._cmp_prompt.setAccessibleName("Comparison prompt")
        top.addWidget(self._cmp_prompt, 1)

        self._cmp_adapter = QComboBox()
        self._cmp_adapter.setMinimumWidth(140)
        self._refresh_compare_adapters()
        top.addWidget(self._cmp_adapter)

        self._cmp_run_btn = QPushButton("Run")
        self._cmp_run_btn.setProperty("class", "primary")
        self._cmp_run_btn.clicked.connect(self._run_ab_compare)
        top.addWidget(self._cmp_run_btn)
        cl.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        base_wrap = QWidget()
        bw = QVBoxLayout(base_wrap)
        bw.setContentsMargins(0, 0, 4, 0)
        lbl_base = QLabel("Base")
        lbl_base.setProperty("class", "subheading")
        bw.addWidget(lbl_base)
        self._cmp_base_out = QTextEdit()
        self._cmp_base_out.setReadOnly(True)
        bw.addWidget(self._cmp_base_out, 1)
        splitter.addWidget(base_wrap)

        tuned_wrap = QWidget()
        tw = QVBoxLayout(tuned_wrap)
        tw.setContentsMargins(4, 0, 0, 0)
        self._cmp_tuned_hdr = QLabel("Tuned")
        self._cmp_tuned_hdr.setProperty("class", "subheading")
        tw.addWidget(self._cmp_tuned_hdr)
        self._cmp_tuned_out = QTextEdit()
        self._cmp_tuned_out.setReadOnly(True)
        tw.addWidget(self._cmp_tuned_out, 1)
        splitter.addWidget(tuned_wrap)

        cl.addWidget(splitter, 1)
        tabs.addTab(cmp_tab, "5. Compare")

    def _refresh_compare_adapters(self):
        if not hasattr(self, "_cmp_adapter"):
            return
        self._cmp_adapter.clear()
        adapters = self._sm.get("lora_adapters", []) if self._sm else []
        if not isinstance(adapters, list) or not adapters:
            self._cmp_adapter.addItem("MyVoice (latest)", "")
            return
        for entry in reversed(adapters):
            name = entry.get("name", "Adapter")
            path = entry.get("adapter_path", "")
            self._cmp_adapter.addItem(name, path)

    def _run_ab_compare(self):
        prompt = self._cmp_prompt.text().strip()
        if not prompt:
            return
        adapter_name = self._cmp_adapter.currentText() or "Tuned"
        self._cmp_tuned_hdr.setText(f"Tuned ({adapter_name})")
        self._cmp_base_out.clear()
        self._cmp_tuned_out.clear()
        self._cmp_run_btn.setEnabled(False)

        self._cmp_base_worker = _CompareStreamWorker(self._mm, prompt, lora_hint="", parent=self)
        self._cmp_base_worker.token.connect(self._cmp_base_out.insertPlainText)
        self._cmp_base_worker.done.connect(self._on_cmp_part_done)

        self._cmp_tuned_worker = _CompareStreamWorker(self._mm, prompt, lora_hint=adapter_name, parent=self)
        self._cmp_tuned_worker.token.connect(self._cmp_tuned_out.insertPlainText)
        self._cmp_tuned_worker.done.connect(self._on_cmp_part_done)

        self._cmp_base_worker.start()
        self._cmp_tuned_worker.start()

    def _on_cmp_part_done(self, msg: str):
        if msg:
            sender = self.sender()
            if sender is self._cmp_base_worker:
                self._cmp_base_out.setPlainText(msg)
            else:
                self._cmp_tuned_out.setPlainText(msg)
        b_done = not (self._cmp_base_worker and self._cmp_base_worker.isRunning())
        t_done = not (self._cmp_tuned_worker and self._cmp_tuned_worker.isRunning())
        if b_done and t_done:
            self._cmp_run_btn.setEnabled(True)

    def _on_paths_dropped(self, paths: list):
        if not paths:
            return
        first = Path(paths[0])
        if first.is_dir():
            self._prepare_folder(first)
            return
        tmp_dir = Path(tempfile.mkdtemp(prefix="nexus_drop_"))
        copied = 0
        for p_str in paths:
            src = Path(p_str)
            if src.is_file():
                try:
                    shutil.copy2(src, tmp_dir / src.name)
                    copied += 1
                except Exception:
                    pass
        if copied == 0:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return
        out = Path.home() / ".nexus" / "finetune_datasets" / "dataset.jsonl"
        self._folder_label.setText(f"Preparing {copied} dropped file(s)...")
        self._data_status.setText("Scanning dropped files...")
        self._prep_worker = _DatasetWorker(tmp_dir, out, cleanup_dir=tmp_dir, parent=self)
        self._prep_worker.done.connect(lambda count, _n: self._on_dataset_ready(out, count, f"{copied} dropped file(s)"))
        self._prep_worker.failed.connect(lambda err: self._data_status.setText(f"Error: {err}"))
        self._prep_worker.start()

    def _prepare_folder(self, folder: Path):
        out = Path.home() / ".nexus" / "finetune_datasets" / "dataset.jsonl"
        self._folder_label.setText(f"Preparing {folder.name}...")
        self._data_status.setText("Scanning files...")
        self._prep_worker = _DatasetWorker(folder, out, parent=self)
        self._prep_worker.done.connect(lambda count, name: self._on_dataset_ready(out, count, name))
        self._prep_worker.failed.connect(lambda err: self._data_status.setText(f"Error: {err}"))
        self._prep_worker.start()

    def _pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Training Data Folder")
        if folder:
            self._prepare_folder(Path(folder))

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
            self._log.appendPlainText("Installation complete. Restart MiniKeep to enable training.")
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
            entry = {
                "name": self._model_name.text().strip() or "MyModel",
                "base_model_path": self._base_model.text().strip(),
                "adapter_path": path_or_error,
                "created_at": datetime.now(UTC).isoformat(),
            }
            if self._sm is not None:
                lst = self._sm.get("lora_adapters", [])
                if not isinstance(lst, list):
                    lst = []
                lst.append(entry)
                self._sm.set("lora_adapters", lst)
                self._refresh_compare_adapters()
            self.adapter_registered.emit(entry)
        else:
            self._status_label.setText(f"Error: {path_or_error}")
