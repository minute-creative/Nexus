"""First-run wizard: Welcome → Hardware Scan → Model Recommendation → Download."""
from pathlib import Path

from PySide6.QtWidgets import (
    QWizard, QWizardPage, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QProgressBar, QFrame, QPushButton, QButtonGroup,
    QScrollArea, QWidget, QSizePolicy, QFileDialog,
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QFont, QColor

from ui.app_icon import create_icon


# ── Wizard shell ─────────────────────────────────────────────────────────────

class FirstRunWizard(QWizard):
    """3-page wizard: Welcome → Hardware Scan → Model Download."""

    completed = Signal(str)  # emits chosen model path when done (empty = skipped)

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._recs = []
        self._selected_rec = None
        self._model_path = ""

        self.setWindowTitle("Welcome to Nexus")
        self.setWindowIcon(create_icon())
        self.setWizardStyle(QWizard.ModernStyle)
        self.setMinimumSize(680, 520)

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
        self._sm.set("first_run_complete", True)
        self._sm.save()
        if result == QWizard.Accepted:
            self.completed.emit(self._model_path)
        else:
            self.completed.emit("")


# ── Page 1: Welcome ──────────────────────────────────────────────────────────

class WelcomePage(QWizardPage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Welcome to Nexus")
        self.setSubTitle("Your private AI assistant. Everything runs on your machine — nothing leaves it.")

        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        layout.setContentsMargins(24, 16, 24, 16)

        bullets = [
            ("🔒", "100% Private",
             "No cloud, no telemetry, no data collection. Your conversations stay on your PC."),
            ("⚡", "Runs Offline",
             "Works without internet. Take it on a plane, use it on an air-gapped machine."),
            ("🧠", "Local AI Models",
             "Runs open-source AI models directly. No API key, no monthly bill."),
            ("🪟", "Windows-Native",
             "Alt+Space from anywhere. Tray icon. File associations. Built for Windows."),
        ]

        for icon, title, desc in bullets:
            row = QHBoxLayout()
            row.setSpacing(14)

            icon_lbl = QLabel(icon)
            icon_lbl.setFixedWidth(36)
            icon_lbl.setFont(QFont("Segoe UI Emoji", 20))
            icon_lbl.setAlignment(Qt.AlignTop | Qt.AlignHCenter)

            text = QLabel(f"<b>{title}</b><br/><span style='color:#888;font-size:12px'>{desc}</span>")
            text.setWordWrap(True)
            text.setTextFormat(Qt.RichText)

            row.addWidget(icon_lbl, 0, Qt.AlignTop)
            row.addWidget(text, 1)
            layout.addLayout(row)

        layout.addStretch()

        note = QLabel(
            "Takes ~1 min to scan your PC, then a one-time model download (3–6 GB).\n"
            "Future launches are instant — the model stays on your machine."
        )
        note.setStyleSheet("color: #666; font-size: 12px; font-style: italic;")
        note.setAlignment(Qt.AlignCenter)
        layout.addWidget(note)


# ── Page 2: Hardware Scan + Model Selection ──────────────────────────────────

class _RamBar(QWidget):
    """Small horizontal bar showing used vs available memory."""

    def __init__(self, label: str, used_gb: float, total_gb: float, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        name_lbl = QLabel(label)
        name_lbl.setFixedWidth(44)
        name_lbl.setStyleSheet("font-size: 12px; color: #aaa;")
        layout.addWidget(name_lbl)

        bar = QProgressBar()
        bar.setRange(0, int(total_gb * 10))
        bar.setValue(int(used_gb * 10))
        bar.setTextVisible(False)
        bar.setFixedHeight(10)
        bar.setStyleSheet("""
            QProgressBar { border: none; background: #2a2a2e; border-radius: 5px; }
            QProgressBar::chunk { background: #2563eb; border-radius: 5px; }
        """)
        layout.addWidget(bar, 1)

        val_lbl = QLabel(f"{used_gb:.1f} / {total_gb:.0f} GB")
        val_lbl.setStyleSheet("font-size: 12px; color: #aaa;")
        val_lbl.setFixedWidth(90)
        layout.addWidget(val_lbl)


class _ModelCard(QFrame):
    """Clickable card representing one model recommendation."""

    selected = Signal(object)  # ModelRecommendation

    def __init__(self, rec, is_recommended: bool = False, parent=None):
        super().__init__(parent)
        self.rec = rec
        self._checked = False

        self.setFixedHeight(90)
        self.setCursor(Qt.PointingHandCursor)
        self.setFrameShape(QFrame.StyledPanel)
        self._update_style()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        # Radio dot
        self._dot = QLabel("○")
        self._dot.setFixedWidth(18)
        self._dot.setStyleSheet("font-size: 16px; color: #555;")
        layout.addWidget(self._dot, 0, Qt.AlignTop)

        # Text block
        text_col = QVBoxLayout()
        text_col.setSpacing(3)

        name_row = QHBoxLayout()
        name_lbl = QLabel(f"<b>{rec.name}</b>")
        name_lbl.setTextFormat(Qt.RichText)
        name_row.addWidget(name_lbl)
        if is_recommended:
            badge = QLabel("  RECOMMENDED")
            badge.setStyleSheet(
                "color: #fff; background: #2563eb; border-radius: 3px;"
                "font-size: 10px; font-weight: bold; padding: 1px 5px;"
            )
            name_row.addWidget(badge)
        name_row.addStretch()

        size_lbl = QLabel(f"{rec.size_gb:.1f} GB download")
        size_lbl.setStyleSheet("color: #888; font-size: 11px;")
        name_row.addWidget(size_lbl)

        text_col.addLayout(name_row)

        desc_lbl = QLabel(rec.description)
        desc_lbl.setStyleSheet("color: #aaa; font-size: 12px;")
        desc_lbl.setWordWrap(True)
        text_col.addWidget(desc_lbl)

        tps_lbl = QLabel(f"~{rec.estimated_tps:.0f} tokens/sec on your PC")
        tps_lbl.setStyleSheet("color: #666; font-size: 11px;")
        text_col.addWidget(tps_lbl)

        layout.addLayout(text_col, 1)

    def set_checked(self, checked: bool):
        self._checked = checked
        self._dot.setText("●" if checked else "○")
        self._dot.setStyleSheet(
            f"font-size: 16px; color: {'#2563eb' if checked else '#555'};"
        )
        self._update_style()

    def _update_style(self):
        if self._checked:
            self.setStyleSheet("""
                _ModelCard {
                    border: 2px solid #2563eb;
                    border-radius: 8px;
                    background: #1a2540;
                }
            """)
        else:
            self.setStyleSheet("""
                _ModelCard {
                    border: 1px solid #333;
                    border-radius: 8px;
                    background: #18181b;
                }
                _ModelCard:hover {
                    border: 1px solid #555;
                    background: #1f1f23;
                }
            """)

    def mousePressEvent(self, event):
        self.selected.emit(self.rec)
        super().mousePressEvent(event)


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

        self.setTitle("Choose Your AI Model")
        self.setSubTitle("We're scanning your PC to recommend the right model.")

        self._root = QVBoxLayout(self)
        self._root.setSpacing(12)
        self._root.setContentsMargins(0, 0, 0, 0)

        # Scanning state
        self._scanning_frame = QWidget()
        scan_layout = QVBoxLayout(self._scanning_frame)
        self._scan_label = QLabel("Scanning hardware…")
        self._scan_label.setAlignment(Qt.AlignCenter)
        self._scan_label.setStyleSheet("font-size: 14px; color: #aaa;")
        self._scan_bar = QProgressBar()
        self._scan_bar.setRange(0, 0)
        self._scan_bar.setFixedHeight(6)
        self._scan_bar.setStyleSheet("""
            QProgressBar { border: none; background: #2a2a2e; border-radius: 3px; }
            QProgressBar::chunk { background: #2563eb; border-radius: 3px; }
        """)
        scan_layout.addStretch()
        scan_layout.addWidget(self._scan_label)
        scan_layout.addWidget(self._scan_bar)
        scan_layout.addStretch()
        self._root.addWidget(self._scanning_frame)

        # Results state (hidden until scan done)
        self._results_frame = QWidget()
        self._results_frame.setVisible(False)
        results_layout = QVBoxLayout(self._results_frame)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.setSpacing(10)

        # Hardware summary bars
        self._hw_bars = QWidget()
        bars_layout = QVBoxLayout(self._hw_bars)
        bars_layout.setContentsMargins(4, 0, 4, 0)
        bars_layout.setSpacing(4)
        self._hw_summary_lbl = QLabel()
        self._hw_summary_lbl.setStyleSheet("color: #888; font-size: 12px;")
        bars_layout.addWidget(self._hw_summary_lbl)
        self._bars_container = QVBoxLayout()
        bars_layout.addLayout(self._bars_container)
        results_layout.addWidget(self._hw_bars)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color: #333;")
        results_layout.addWidget(sep)

        pick_lbl = QLabel("<b>Select a model:</b>")
        pick_lbl.setTextFormat(Qt.RichText)
        results_layout.addWidget(pick_lbl)

        # Scrollable card list
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self._cards_widget = QWidget()
        self._cards_layout = QVBoxLayout(self._cards_widget)
        self._cards_layout.setSpacing(6)
        self._cards_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(self._cards_widget)
        results_layout.addWidget(scroll, 1)

        self._root.addWidget(self._results_frame, 1)

    def initializePage(self):
        self._complete = False
        self.completeChanged.emit()
        self._worker = _HardwareScanWorker()
        self._worker.done.connect(self._on_scan_done)
        self._worker.error.connect(self._on_scan_error)
        self._worker.start()

    def _on_scan_error(self, msg: str):
        self._scan_label.setText(
            "Hardware scan failed — using default recommendations.\n"
            f"({msg[:80]})"
        )
        self._scan_bar.setRange(0, 1)
        self._scan_bar.setValue(1)
        # Fall back to a default SystemInfo so we still show model cards
        try:
            from backend.hardware_detector import SystemInfo, CPUInfo
            fallback = SystemInfo(cpu=CPUInfo(name="Unknown CPU"),
                                  ram_total_mb=8192, ram_available_mb=6144)
            self._on_scan_done(fallback)
        except Exception:
            self._complete = True
            self.completeChanged.emit()

    def isComplete(self):
        return self._complete

    def _on_scan_done(self, hw):
        from backend.model_recommender import recommend

        self._scan_bar.setRange(0, 1)
        self._scan_bar.setValue(1)
        self._scanning_frame.setVisible(False)

        # Hardware summary line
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
        self._hw_summary_lbl.setText("  ·  ".join(summary_parts))

        # RAM bar
        ram_used = ram_total - ram_avail
        self._bars_container.addWidget(_RamBar("RAM", ram_used, ram_total))
        if vram_mb > 0:
            self._bars_container.addWidget(_RamBar("VRAM", 0, vram_mb / 1024))

        # Model cards
        recs = recommend(hw, top_n=4)
        self._wizard.set_recommendations(recs)
        self._cards.clear()

        for i, rec in enumerate(recs):
            card = _ModelCard(rec, is_recommended=(i == 0))
            card.selected.connect(self._on_card_selected)
            self._cards_layout.addWidget(card)
            self._cards.append(card)

        self._cards_layout.addStretch()

        if recs:
            self._select_card(0)

        self._results_frame.setVisible(True)
        self.setSubTitle("Select the model that's right for you.")
        self._complete = True
        self.completeChanged.emit()

    def _on_card_selected(self, rec):
        for i, card in enumerate(self._cards):
            card.set_checked(card.rec is rec)
        self._wizard.set_selected_rec(rec)

    def _select_card(self, idx: int):
        if 0 <= idx < len(self._cards):
            rec = self._cards[idx].rec
            for card in self._cards:
                card.set_checked(card.rec is rec)
            self._wizard.set_selected_rec(rec)


# ── Page 3: Download ─────────────────────────────────────────────────────────

class _DownloadWorkerWrapper(QThread):
    progress = Signal(int, str)
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, url: str, dest: str):
        super().__init__()
        self._url = url
        self._dest = dest
        self._stopped = False

    def stop(self):
        self._stopped = True

    def run(self):
        import httpx, time
        dest = Path(self._dest)
        dest.parent.mkdir(parents=True, exist_ok=True)

        if dest.exists():
            self.finished.emit(str(dest))
            return

        tmp = Path(str(dest) + ".part")
        try:
            start = time.time()
            downloaded = 0
            with httpx.stream("GET", self._url, follow_redirects=True, timeout=30) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length", 0))
                with open(tmp, "wb") as f:
                    for chunk in r.iter_bytes(chunk_size=1024 * 1024):
                        if self._stopped:
                            tmp.unlink(missing_ok=True)
                            return
                        f.write(chunk)
                        downloaded += len(chunk)
                        elapsed = max(time.time() - start, 0.01)
                        speed = downloaded / elapsed
                        pct = int(downloaded / max(total, 1) * 100) if total else 0
                        speed_str = f"{speed / (1024*1024):.1f} MB/s"
                        if total and speed > 0:
                            remaining = (total - downloaded) / speed
                            m, s = divmod(int(remaining), 60)
                            speed_str += f"  ·  {m}m {s:02d}s remaining"
                        self.progress.emit(pct, speed_str)
            tmp.rename(dest)
            self.finished.emit(str(dest))
        except Exception as e:
            tmp.unlink(missing_ok=True)
            self.error.emit(str(e))


class DownloadPage(QWizardPage):
    def __init__(self, wizard: FirstRunWizard, settings_manager, parent=None):
        super().__init__(parent)
        self._wizard = wizard
        self._sm = settings_manager
        self._worker = None
        self._complete = False
        self._dest = ""
        self._url = ""

        self.setTitle("Download Your AI Model")
        self.setSubTitle("One-time download — stays on your machine, runs fully offline.")

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 16, 24, 16)

        self._model_lbl = QLabel()
        self._model_lbl.setStyleSheet("font-size: 15px; font-weight: bold;")
        layout.addWidget(self._model_lbl)

        self._desc_lbl = QLabel()
        self._desc_lbl.setStyleSheet("color: #888; font-size: 12px;")
        layout.addWidget(self._desc_lbl)

        # Pre-download state: start button
        self._start_frame = QWidget()
        start_layout = QVBoxLayout(self._start_frame)
        start_layout.setContentsMargins(0, 8, 0, 0)
        start_layout.setSpacing(10)

        self._start_btn = QPushButton("Start Download")
        self._start_btn.setFixedHeight(38)
        self._start_btn.setStyleSheet(
            "QPushButton { background: #2563eb; color: #fff; border-radius: 6px; "
            "font-size: 14px; font-weight: bold; padding: 0 24px; } "
            "QPushButton:hover { background: #1d4ed8; }"
        )
        self._start_btn.clicked.connect(self._start_download)
        start_layout.addWidget(self._start_btn, 0, Qt.AlignLeft)

        browse_lbl = QLabel(
            "Already have a .gguf file? "
            "<a href='#browse' style='color:#2563eb'>Browse for it instead.</a>"
        )
        browse_lbl.setTextFormat(Qt.RichText)
        browse_lbl.setOpenExternalLinks(False)
        browse_lbl.linkActivated.connect(self._browse_existing)
        start_layout.addWidget(browse_lbl)

        layout.addWidget(self._start_frame)

        # Download-in-progress state (hidden until started)
        self._dl_frame = QWidget()
        self._dl_frame.setVisible(False)
        dl_layout = QVBoxLayout(self._dl_frame)
        dl_layout.setContentsMargins(0, 0, 0, 0)
        dl_layout.setSpacing(8)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFixedHeight(12)
        self._progress_bar.setStyleSheet("""
            QProgressBar { border: none; background: #2a2a2e; border-radius: 6px; }
            QProgressBar::chunk { background: #2563eb; border-radius: 6px; }
        """)
        dl_layout.addWidget(self._progress_bar)

        self._status_lbl = QLabel("Connecting…")
        self._status_lbl.setStyleSheet("color: #888; font-size: 12px;")
        dl_layout.addWidget(self._status_lbl)

        layout.addWidget(self._dl_frame)

        self._done_lbl = QLabel("Model ready. Click Finish to start chatting!")
        self._done_lbl.setStyleSheet(
            "color: #4caf50; font-size: 14px; font-weight: bold;"
        )
        self._done_lbl.setVisible(False)
        layout.addWidget(self._done_lbl)

        self._error_lbl = QLabel()
        self._error_lbl.setStyleSheet("color: #ef4444; font-size: 12px;")
        self._error_lbl.setWordWrap(True)
        self._error_lbl.setVisible(False)
        layout.addWidget(self._error_lbl)

        self._retry_btn = QPushButton("Retry Download")
        self._retry_btn.setVisible(False)
        self._retry_btn.clicked.connect(self._start_download)
        layout.addWidget(self._retry_btn, 0, Qt.AlignLeft)

        layout.addStretch()

        skip_btn = QPushButton("Skip — I'll open a model from Settings later")
        skip_btn.setFlat(True)
        skip_btn.setStyleSheet("color: #555; font-size: 11px;")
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
        self._desc_lbl.setText(f"{rec.description}  ·  {rec.size_gb:.1f} GB download")
        self._dest = str(Path.home() / ".nexus" / "models" / rec.filename)
        self._url = f"https://huggingface.co/{rec.repo_id}/resolve/main/{rec.filename}"

        # If already downloaded, go straight to done
        if Path(self._dest).exists():
            self._wizard.set_model_path(self._dest)
            self._start_frame.setVisible(False)
            self._progress_bar.setValue(100)
            self._done_lbl.setVisible(True)
            self._complete = True
            self.completeChanged.emit()
            return

        # Show start button — wait for user to explicitly begin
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
        self._status_lbl.setText("Connecting…")
        self._status_lbl.setStyleSheet("color: #888; font-size: 12px;")
        self._progress_bar.setValue(0)

        self._worker = _DownloadWorkerWrapper(self._url, self._dest)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _browse_existing(self, _link=None):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open GGUF Model", str(Path.home()), "GGUF Models (*.gguf)"
        )
        if path and Path(path).exists():
            self._wizard.set_model_path(path)
            self._start_frame.setVisible(False)
            self._dl_frame.setVisible(False)
            self._done_lbl.setText(f"Model selected: {Path(path).name}")
            self._done_lbl.setVisible(True)
            self._complete = True
            self.completeChanged.emit()

    def _on_progress(self, pct: int, speed_str: str):
        self._progress_bar.setValue(pct)
        self._status_lbl.setText(speed_str)

    def _on_finished(self, path: str):
        self._wizard.set_model_path(path)
        self._dl_frame.setVisible(False)
        self._done_lbl.setText("Model downloaded. Click 'Start Chatting' to begin!")
        self._done_lbl.setVisible(True)
        self._complete = True
        self.completeChanged.emit()

    def _on_error(self, msg: str):
        short = msg[:120] if len(msg) > 120 else msg
        self._error_lbl.setText(
            f"Download failed: {short}\n\n"
            "Check your internet connection and try again, or skip to add a model manually."
        )
        self._dl_frame.setVisible(False)
        self._error_lbl.setVisible(True)
        self._retry_btn.setVisible(True)
        self._complete = True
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
