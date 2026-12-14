"""First-run wizard: Welcome -> Hardware Scan -> Model Download."""
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from backend.model_downloader import DownloadWorker, default_models_dir
from ui.app_icon import create_icon


class FirstRunWizard(QWizard):
    """3-page onboarding wizard: Welcome -> Hardware Scan -> Model Download."""

    completed = Signal(str)  # emits chosen model path when done (empty = skipped)

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._recs = []
        self._selected_rec = None
        self._hw_info = None
        self._model_path = ""

        self.setWindowTitle("Welcome to MiniKeep.ai")
        self.setWindowIcon(create_icon())
        self.setWizardStyle(QWizard.ModernStyle)
        self.setMinimumSize(680, 520)

        self.setButtonText(QWizard.NextButton, "Next")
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

    def set_hw_info(self, hw):
        self._hw_info = hw
        # Cache detected hardware summary so MainWindow doesn't need to re-scan on startup
        if self._sm and hw:
            try:
                ram_gb = round((hw.ram_total_mb or 0) / 1024, 1)
                self._sm.set("hardware.ram_gb", ram_gb)
                if hw.gpus and hw.recommended_gpu_index >= 0:
                    self._sm.set("hardware.gpu_name", hw.gpus[hw.recommended_gpu_index].name)
            except Exception:
                pass

    def set_model_path(self, path: str):
        self._model_path = path

    def _on_finished(self, result):
        if self._sm:
            self._sm.set("first_run_complete", True)
            self._sm.save()
        if result == QWizard.Accepted:
            self.completed.emit(self._model_path)
        else:
            self.completed.emit("")


class WelcomePage(QWizardPage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Welcome to MiniKeep.ai")
        self.setSubTitle("Your private AI assistant. Everything stays on your computer.")

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 16, 24, 16)

        highlights = [
            (
                "01",
                "100% Private",
                "No cloud accounts or tracking. Your chats and documents never leave your PC.",
            ),
            (
                "02",
                "Works Offline",
                "No internet required once your assistant is downloaded.",
            ),
            (
                "03",
                "No Monthly Fees",
                "Runs free open AI models directly on your computer with no API keys.",
            ),
            (
                "04",
                "Ready Everywhere",
                "Press Alt+Space anytime to open the quick bar from any Windows app.",
            ),
        ]

        for idx_txt, title, desc in highlights:
            card = QFrame()
            card.setProperty("class", "card")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 12, 14, 12)
            row.setSpacing(14)

            badge = QLabel(idx_txt)
            badge.setFixedSize(32, 32)
            badge.setAlignment(Qt.AlignCenter)
            badge.setProperty("class", "chip")

            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            t_lbl = QLabel(title)
            t_lbl.setProperty("class", "subheading")
            d_lbl = QLabel(desc)
            d_lbl.setProperty("class", "muted")
            d_lbl.setWordWrap(True)
            text_col.addWidget(t_lbl)
            text_col.addWidget(d_lbl)

            row.addWidget(badge, 0, Qt.AlignTop)
            row.addLayout(text_col, 1)
            layout.addWidget(card)

        layout.addStretch()

        note = QLabel(
            "Next we will check your PC speed, then download one starter assistant (3-6 GB). "
            "Future launches start instantly."
        )
        note.setProperty("class", "muted")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignCenter)
        layout.addWidget(note)


class _RamBar(QWidget):
    """Horizontal bar showing used vs total PC memory."""

    def __init__(self, label: str, used_gb: float, total_gb: float, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        name_lbl = QLabel(label)
        name_lbl.setFixedWidth(56)
        name_lbl.setProperty("class", "muted")
        layout.addWidget(name_lbl)

        bar = QProgressBar()
        bar.setRange(0, max(int(total_gb * 10), 1))
        bar.setValue(int(used_gb * 10))
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        bar.setAccessibleName(f"{label} capacity bar")
        layout.addWidget(bar, 1)

        val_lbl = QLabel(f"{used_gb:.1f} / {total_gb:.0f} GB")
        val_lbl.setProperty("class", "muted")
        val_lbl.setFixedWidth(94)
        layout.addWidget(val_lbl)


class _ModelCard(QFrame):
    """Clickable card representing one recommended assistant model."""

    selected = Signal(object)

    def __init__(self, rec, is_recommended: bool = False, parent=None):
        super().__init__(parent)
        self.rec = rec
        self._checked = False

        self.setMinimumHeight(86)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"Model option {rec.name}, {rec.size_gb:.1f} gigabytes")
        self._update_style()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        self._dot = QLabel("o")
        self._dot.setFixedWidth(18)
        self._dot.setAlignment(Qt.AlignCenter)
        self._dot.setProperty("class", "muted")
        layout.addWidget(self._dot, 0, Qt.AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)

        name_row = QHBoxLayout()
        name_lbl = QLabel(rec.name)
        name_lbl.setProperty("class", "subheading")
        name_row.addWidget(name_lbl)
        if is_recommended:
            badge = QLabel("Recommended")
            badge.setProperty("class", "chip")
            name_row.addWidget(badge)
        name_row.addStretch()

        size_lbl = QLabel(f"{rec.size_gb:.1f} GB download")
        size_lbl.setProperty("class", "muted")
        name_row.addWidget(size_lbl)
        text_col.addLayout(name_row)

        desc_lbl = QLabel(rec.description)
        desc_lbl.setProperty("class", "muted")
        desc_lbl.setWordWrap(True)
        text_col.addWidget(desc_lbl)

        speed_txt = "Fast on your PC" if rec.estimated_tps >= 25 else (
            "Smooth on your PC" if rec.estimated_tps >= 12 else "Steady on CPU"
        )
        tps_lbl = QLabel(f"{speed_txt} (~{rec.estimated_tps:.0f} words/sec)")
        tps_lbl.setProperty("class", "muted")
        text_col.addWidget(tps_lbl)

        layout.addLayout(text_col, 1)

    def set_checked(self, checked: bool):
        self._checked = checked
        self._dot.setText("*" if checked else "o")
        self._dot.setProperty("class", "status-info" if checked else "muted")
        self._dot.style().unpolish(self._dot)
        self._dot.style().polish(self._dot)
        self._update_style()

    def _update_style(self):
        self.setProperty("class", "card-selected" if self._checked else "card")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event):
        self.selected.emit(self.rec)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.selected.emit(self.rec)
            return
        super().keyPressEvent(event)


class _HardwareScanWorker(QThread):
    done = Signal(object)
    error = Signal(str)

    def run(self):
        try:
            from backend.hardware_detector import detect_system
            self.done.emit(detect_system())
        except Exception as e:
            self.error.emit(str(e))


class HardwarePage(QWizardPage):
    def __init__(self, wizard: FirstRunWizard, parent=None):
        super().__init__(parent)
        self._wizard = wizard
        self._worker = None
        self._cards: list[_ModelCard] = []
        self._complete = False

        self.setTitle("Choose Your AI Assistant")
        self.setSubTitle("Checking your computer so we recommend the best fit.")

        self._root = QVBoxLayout(self)
        self._root.setSpacing(12)
        self._root.setContentsMargins(0, 0, 0, 0)

        self._scanning_frame = QWidget()
        scan_layout = QVBoxLayout(self._scanning_frame)
        self._scan_label = QLabel("Checking PC memory and graphics...")
        self._scan_label.setAlignment(Qt.AlignCenter)
        self._scan_label.setProperty("class", "subheading")
        self._scan_bar = QProgressBar()
        self._scan_bar.setRange(0, 0)
        self._scan_bar.setFixedHeight(6)
        self._scan_bar.setAccessibleName("Hardware scan progress")
        scan_layout.addStretch()
        scan_layout.addWidget(self._scan_label)
        scan_layout.addWidget(self._scan_bar)
        scan_layout.addStretch()
        self._root.addWidget(self._scanning_frame)

        self._results_frame = QWidget()
        self._results_frame.setVisible(False)
        results_layout = QVBoxLayout(self._results_frame)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.setSpacing(10)

        self._hw_bars = QWidget()
        bars_layout = QVBoxLayout(self._hw_bars)
        bars_layout.setContentsMargins(4, 0, 4, 0)
        bars_layout.setSpacing(4)
        self._hw_summary_lbl = QLabel()
        self._hw_summary_lbl.setProperty("class", "muted")
        bars_layout.addWidget(self._hw_summary_lbl)
        self._bars_container = QVBoxLayout()
        bars_layout.addLayout(self._bars_container)
        results_layout.addWidget(self._hw_bars)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        results_layout.addWidget(sep)

        pick_lbl = QLabel("Pick an assistant to download:")
        pick_lbl.setProperty("class", "subheading")
        results_layout.addWidget(pick_lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._cards_widget = QWidget()
        self._cards_layout = QVBoxLayout(self._cards_widget)
        self._cards_layout.setSpacing(8)
        self._cards_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(self._cards_widget)
        results_layout.addWidget(scroll, 1)

        self._root.addWidget(self._results_frame, 1)

    def initializePage(self):
        self._complete = False
        self.completeChanged.emit()
        self._worker = _HardwareScanWorker(self)
        self._worker.done.connect(self._on_scan_done)
        self._worker.error.connect(self._on_scan_error)
        self._worker.start()

    def _on_scan_error(self, msg: str):
        self._scan_label.setText(
            f"Hardware check had a small issue ({msg[:80]}). Using safe defaults."
        )
        self._scan_bar.setRange(0, 1)
        self._scan_bar.setValue(1)
        try:
            from backend.hardware_detector import SystemInfo, CPUInfo
            fallback = SystemInfo(
                cpu=CPUInfo(name="Windows PC"),
                ram_total_mb=8192,
                ram_available_mb=6144,
            )
            self._on_scan_done(fallback)
        except Exception:
            self._complete = True
            self.completeChanged.emit()

    def isComplete(self):
        return self._complete

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _on_scan_done(self, hw):
        from backend.model_recommender import recommend

        self._wizard.set_hw_info(hw)
        self._scan_bar.setRange(0, 1)
        self._scan_bar.setValue(1)
        self._scanning_frame.setVisible(False)

        self._clear_layout(self._bars_container)
        self._clear_layout(self._cards_layout)
        self._cards.clear()

        ram_total = hw.ram_total_mb / 1024
        ram_avail = (hw.ram_available_mb or hw.ram_total_mb) / 1024
        gpu_name = ""
        vram_mb = 0
        if hw.gpus and hw.recommended_gpu_index >= 0:
            gpu = hw.gpus[hw.recommended_gpu_index]
            gpu_name = gpu.name
            vram_mb = gpu.vram_mb

        cpu_name = hw.cpu.name or "Unknown CPU"
        summary_parts = [cpu_name]
        if gpu_name:
            summary_parts.append(gpu_name)
        self._hw_summary_lbl.setText("  -  ".join(summary_parts))

        ram_used = max(0.0, ram_total - ram_avail)
        self._bars_container.addWidget(_RamBar("Memory", ram_used, ram_total))
        if vram_mb > 0:
            self._bars_container.addWidget(_RamBar("Graphics", 0, vram_mb / 1024))

        recs = recommend(hw, top_n=4)
        self._wizard.set_recommendations(recs)

        for i, rec in enumerate(recs):
            card = _ModelCard(rec, is_recommended=(i == 0))
            card.selected.connect(self._on_card_selected)
            self._cards_layout.addWidget(card)
            self._cards.append(card)

        self._cards_layout.addStretch()

        if recs:
            self._select_card(0)

        self._results_frame.setVisible(True)
        self.setSubTitle("We pre-selected the best match for your computer.")
        self._complete = True
        self.completeChanged.emit()

    def _on_card_selected(self, rec):
        for card in self._cards:
            card.set_checked(card.rec is rec)
        self._wizard.set_selected_rec(rec)

    def _select_card(self, idx: int):
        if 0 <= idx < len(self._cards):
            rec = self._cards[idx].rec
            for card in self._cards:
                card.set_checked(card.rec is rec)
            self._wizard.set_selected_rec(rec)


class DownloadPage(QWizardPage):
    def __init__(self, wizard: FirstRunWizard, settings_manager, parent=None):
        super().__init__(parent)
        self._wizard = wizard
        self._sm = settings_manager
        self._worker: DownloadWorker | None = None
        self._complete = False
        self._dest = ""
        self._url = ""

        self.setTitle("Download Your Assistant")
        self.setSubTitle("One-time download. Stored locally on your PC.")

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 16, 24, 16)

        self._model_lbl = QLabel()
        self._model_lbl.setProperty("class", "heading")
        layout.addWidget(self._model_lbl)

        self._desc_lbl = QLabel()
        self._desc_lbl.setProperty("class", "muted")
        self._desc_lbl.setWordWrap(True)
        layout.addWidget(self._desc_lbl)

        # Pre-download state
        self._start_frame = QWidget()
        start_layout = QVBoxLayout(self._start_frame)
        start_layout.setContentsMargins(0, 8, 0, 0)
        start_layout.setSpacing(10)

        self._start_btn = QPushButton("Download & Setup")
        self._start_btn.setProperty("class", "primary")
        self._start_btn.setFixedHeight(38)
        self._start_btn.setAccessibleName("Start downloading selected AI model")
        self._start_btn.clicked.connect(self._start_download)
        start_layout.addWidget(self._start_btn, 0, Qt.AlignLeft)

        browse_btn = QPushButton("Already downloaded a model file? Choose from this PC...")
        browse_btn.setProperty("class", "ghost")
        browse_btn.setAccessibleName("Browse for an existing model file")
        browse_btn.clicked.connect(self._browse_existing)
        start_layout.addWidget(browse_btn, 0, Qt.AlignLeft)

        layout.addWidget(self._start_frame)

        # Download-in-progress state
        self._dl_frame = QWidget()
        self._dl_frame.setVisible(False)
        dl_layout = QVBoxLayout(self._dl_frame)
        dl_layout.setContentsMargins(0, 0, 0, 0)
        dl_layout.setSpacing(8)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFixedHeight(12)
        self._progress_bar.setAccessibleName("Model download progress")
        dl_layout.addWidget(self._progress_bar)

        dl_info_row = QHBoxLayout()
        self._status_lbl = QLabel("Connecting...")
        self._status_lbl.setProperty("class", "muted")
        dl_info_row.addWidget(self._status_lbl, 1)

        self._cancel_btn = QPushButton("Cancel Download")
        self._cancel_btn.setAccessibleName("Cancel active download")
        self._cancel_btn.clicked.connect(self._cancel_download)
        dl_info_row.addWidget(self._cancel_btn)
        dl_layout.addLayout(dl_info_row)

        layout.addWidget(self._dl_frame)

        self._done_lbl = QLabel("Model ready! Click 'Start Chatting' below.")
        self._done_lbl.setProperty("class", "status-ok")
        self._done_lbl.setWordWrap(True)
        self._done_lbl.setVisible(False)
        layout.addWidget(self._done_lbl)

        self._error_lbl = QLabel()
        self._error_lbl.setProperty("class", "status-err")
        self._error_lbl.setWordWrap(True)
        self._error_lbl.setVisible(False)
        layout.addWidget(self._error_lbl)

        self._retry_btn = QPushButton("Retry Download")
        self._retry_btn.setProperty("class", "primary")
        self._retry_btn.setVisible(False)
        self._retry_btn.clicked.connect(self._start_download)
        layout.addWidget(self._retry_btn, 0, Qt.AlignLeft)

        layout.addStretch()

        skip_btn = QPushButton("Skip for now — open MiniKeep.ai without downloading a model")
        skip_btn.setProperty("class", "ghost")
        skip_btn.setAccessibleName("Skip model download")
        skip_btn.clicked.connect(self._on_skip)
        layout.addWidget(skip_btn, 0, Qt.AlignCenter)

    def initializePage(self):
        self._complete = False
        self.completeChanged.emit()

        rec = self._wizard._selected_rec
        if not rec:
            self._on_skip()
            return

        self._model_lbl.setText(rec.name)
        self._desc_lbl.setText(f"{rec.description}  ({rec.size_gb:.1f} GB download)")
        models_dir = default_models_dir()
        models_dir.mkdir(parents=True, exist_ok=True)
        self._dest = str(models_dir / rec.filename)
        self._url = f"https://huggingface.co/{rec.repo_id}/resolve/main/{rec.filename}"

        if Path(self._dest).exists():
            self._wizard.set_model_path(self._dest)
            self._start_frame.setVisible(False)
            self._dl_frame.setVisible(False)
            self._progress_bar.setValue(100)
            self._done_lbl.setText("Already downloaded! Click 'Start Chatting' to begin.")
            self._done_lbl.setVisible(True)
            self._complete = True
            self.completeChanged.emit()
            return

        self._start_frame.setVisible(True)
        self._dl_frame.setVisible(False)
        self._done_lbl.setVisible(False)
        self._error_lbl.setVisible(False)
        self._retry_btn.setVisible(False)

    def isComplete(self):
        return self._complete

    def _start_download(self):
        self._start_frame.setVisible(False)
        self._dl_frame.setVisible(True)
        self._retry_btn.setVisible(False)
        self._error_lbl.setVisible(False)
        self._status_lbl.setText("Connecting...")
        self._progress_bar.setValue(0)
        self._complete = False
        self.completeChanged.emit()

        self._worker = DownloadWorker(self._url, self._dest)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _cancel_download(self):
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(2000)
        self._dl_frame.setVisible(False)
        self._start_frame.setVisible(True)
        self._error_lbl.setVisible(False)
        self._retry_btn.setVisible(False)
        self._complete = False
        self.completeChanged.emit()

    def _browse_existing(self, _checked=False):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Model File", str(Path.home()), "AI Model Files (*.gguf)"
        )
        if path and Path(path).exists():
            self._wizard.set_model_path(path)
            self._start_frame.setVisible(False)
            self._dl_frame.setVisible(False)
            self._error_lbl.setVisible(False)
            self._retry_btn.setVisible(False)
            self._done_lbl.setText(f"Selected: {Path(path).name}. Click 'Start Chatting' below.")
            self._done_lbl.setVisible(True)
            self._complete = True
            self.completeChanged.emit()

    def _on_progress(self, pct: int, speed_str: str):
        self._progress_bar.setValue(pct)
        self._status_lbl.setText(speed_str)

    def _on_finished(self, path: str):
        self._wizard.set_model_path(path)
        self._dl_frame.setVisible(False)
        self._done_lbl.setText("Download complete! Click 'Start Chatting' to begin.")
        self._done_lbl.setVisible(True)
        self._complete = True
        self.completeChanged.emit()

    def _on_error(self, msg: str):
        if msg == "Cancelled":
            self._dl_frame.setVisible(False)
            self._start_frame.setVisible(True)
            return
        short = msg[:160]
        self._error_lbl.setText(
            f"Could not finish download: {short}\n\n"
            "Check your internet connection and click Retry, or skip for now."
        )
        self._dl_frame.setVisible(False)
        self._error_lbl.setVisible(True)
        self._retry_btn.setVisible(True)
        self._start_frame.setVisible(True)
        self._complete = False
        self.completeChanged.emit()

    def _on_skip(self):
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(2000)
        self._wizard.set_model_path("")
        self._complete = True
        self.completeChanged.emit()
        wizard = self.wizard()
        if wizard:
            QTimer.singleShot(0, wizard.accept)
