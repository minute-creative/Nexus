"""Model browser panel — lists downloaded models with metadata and actions."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QThread
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QPushButton, QLabel, QProgressDialog, QMessageBox,
    QAbstractItemView,
)

from backend.machine_detector import read_gguf_meta


def _read_one(path: Path) -> dict:
    meta = read_gguf_meta(str(path))
    meta["_path"] = str(path)
    meta["_name"] = path.name
    return meta


class _ScanWorker(QThread):
    """Background GGUF scanner — reads metadata in parallel without blocking the UI."""
    finished = Signal(list)  # list of meta dicts

    def __init__(self, model_dir: Path):
        super().__init__()
        self._dir = model_dir

    def run(self):
        paths = sorted(self._dir.glob("**/*.gguf"))
        results = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(_read_one, p): p for p in paths}
            for fut in as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception:
                    pass
        # Sort by name so the table order is stable
        results.sort(key=lambda m: m.get("_name", ""))
        self.finished.emit(results)


def _estimate_tps(meta: dict, has_gpu: bool = False) -> str:
    """Rough tokens-per-second estimate — displayed as a range."""
    file_gb = meta.get("file_size_gb", 4.0)
    if has_gpu:
        # ~50 tok/s for a 4 GB model fully offloaded on a mid-range GPU
        tps = max(5, int(50 * (4.0 / max(file_gb, 0.5))))
        return f"~{tps} t/s (GPU)"
    else:
        # ~10 tok/s for a 4 GB model on an 8-core CPU
        tps = max(1, int(10 * (4.0 / max(file_gb, 0.5))))
        return f"~{tps} t/s (CPU)"


_HEADERS = ["Name", "Size", "Arch", "Layers", "Ctx", "Est. VRAM", "Est. TPS"]
_QUANT_VRAM = {
    1: 2.0,  # F16 multiplier per GB model size
    8: 1.0,  # Q8
    2: 0.5,  # Q4
}


class ModelBrowser(QWidget):
    """Panel listing all GGUF models in the configured models directory."""

    model_selected = Signal(str)   # emits file path when user double-clicks

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._models: list[dict] = []
        self._worker: _ScanWorker | None = None
        self._setup_ui()

    # ── UI setup ─────────────────────────────────────────────────────────────

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        top = QHBoxLayout()
        self._status_label = QLabel("No models scanned yet.")
        top.addWidget(self._status_label, 1)
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setFixedWidth(80)
        self._refresh_btn.clicked.connect(self.refresh)
        top.addWidget(self._refresh_btn)
        layout.addLayout(top)

        self._table = QTableWidget(0, len(_HEADERS))
        self._table.setHorizontalHeaderLabels(_HEADERS)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, len(_HEADERS)):
            self._table.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.doubleClicked.connect(self._on_double_click)
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._show_context_menu)
        layout.addWidget(self._table)

        btn_row = QHBoxLayout()
        self._load_btn = QPushButton("Load Selected")
        self._load_btn.clicked.connect(self._on_load_clicked)
        btn_row.addWidget(self._load_btn)
        btn_row.addStretch()
        self._delete_btn = QPushButton("Delete")
        self._delete_btn.clicked.connect(self._on_delete_clicked)
        btn_row.addWidget(self._delete_btn)
        layout.addLayout(btn_row)

    # ── Public API ────────────────────────────────────────────────────────────

    def refresh(self):
        """Scan models directory in background and populate table."""
        models_dir = Path(self._sm.get("models_dir", str(Path.home() / ".nexus" / "models")))
        models_dir.mkdir(parents=True, exist_ok=True)
        self._status_label.setText("Scanning…")
        self._refresh_btn.setEnabled(False)
        if self._worker:
            self._worker.quit()
        self._worker = _ScanWorker(models_dir)
        self._worker.finished.connect(self._on_scan_done)
        self._worker.start()

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_scan_done(self, models: list[dict]):
        self._models = models
        self._table.setRowCount(len(models))
        for row, meta in enumerate(models):
            file_gb = meta.get("file_size_gb", 0)
            layers = meta.get("block_count", "?")
            ctx = meta.get("context_length", 0)
            arch = meta.get("architecture", "unknown")
            vram_est = f"{file_gb * 1.1:.1f} GB"  # rough F16 estimate
            tps = _estimate_tps(meta)

            items = [
                meta.get("_name", "?"),
                f"{file_gb:.1f} GB",
                arch,
                str(layers),
                f"{ctx // 1024}K" if ctx >= 1024 else str(ctx),
                vram_est,
                tps,
            ]
            for col, text in enumerate(items):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, meta.get("_path", ""))
                self._table.setItem(row, col, item)

        count = len(models)
        self._status_label.setText(f"{count} model{'s' if count != 1 else ''} found")
        self._refresh_btn.setEnabled(True)

    def _on_double_click(self, index):
        path = self._table.item(index.row(), 0)
        if path:
            self.model_selected.emit(path.data(Qt.UserRole))

    def _on_load_clicked(self):
        row = self._table.currentRow()
        if row < 0:
            return
        item = self._table.item(row, 0)
        if item:
            self.model_selected.emit(item.data(Qt.UserRole))

    def _on_delete_clicked(self):
        row = self._table.currentRow()
        if row < 0:
            return
        item = self._table.item(row, 0)
        if not item:
            return
        path = Path(item.data(Qt.UserRole))
        name = path.name
        reply = QMessageBox.question(
            self, "Delete Model",
            f"Permanently delete {name}?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            try:
                path.unlink()
                self.refresh()
            except OSError as e:
                QMessageBox.warning(self, "Delete Failed", str(e))

    def _show_context_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        row = self._table.rowAt(pos.y())
        if row < 0:
            return
        item = self._table.item(row, 0)
        if not item:
            return
        path = item.data(Qt.UserRole)
        menu = QMenu(self)
        load_act = menu.addAction("Load Model")
        load_act.triggered.connect(lambda: self.model_selected.emit(path))
        menu.addSeparator()
        del_act = menu.addAction("Delete")
        del_act.triggered.connect(self._on_delete_clicked)
        menu.exec(self._table.viewport().mapToGlobal(pos))
