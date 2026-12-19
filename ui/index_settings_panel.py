"""Index Settings Panel — manage document index folders and re-index."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class IndexSettingsPanel(QWidget):
    index_started = Signal(str)
    index_cleared = Signal()

    def __init__(self, indexer, settings_manager=None, parent=None):
        super().__init__(parent)
        self._indexer = indexer
        self._sm = settings_manager
        self._worker = None
        self._queue: list[Path] = []
        self._setup_ui()
        self._load_saved_folders()
        self._refresh_stats()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        stats_group = QGroupBox("Document Library Summary")
        stats_layout = QHBoxLayout(stats_group)
        self._stats_label = QLabel("Loading...")
        self._stats_label.setWordWrap(True)
        stats_layout.addWidget(self._stats_label, 1)
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.clicked.connect(self._refresh_stats)
        stats_layout.addWidget(self._refresh_btn)
        layout.addWidget(stats_group)

        folders_group = QGroupBox("Watched Folders")
        folders_layout = QVBoxLayout(folders_group)
        self._folders = QListWidget()
        self._folders.setAccessibleName("Watched document folders")
        self._folders.setMaximumHeight(130)
        folders_layout.addWidget(self._folders)
        btn_row = QHBoxLayout()
        self._add_btn = QPushButton("Add Folder...")
        self._add_btn.clicked.connect(self._add_folder)
        self._remove_btn = QPushButton("Remove Selected")
        self._remove_btn.clicked.connect(self._remove_folder)
        btn_row.addWidget(self._add_btn)
        btn_row.addWidget(self._remove_btn)
        folders_layout.addLayout(btn_row)
        layout.addWidget(folders_group)

        index_group = QGroupBox("Indexing")
        index_layout = QVBoxLayout(index_group)
        self._progress = QProgressBar()
        self._progress.setVisible(False)
        self._progress_label = QLabel("")
        self._progress_label.setProperty("class", "muted")
        self._progress_label.setVisible(False)
        index_layout.addWidget(self._progress)
        index_layout.addWidget(self._progress_label)
        action_row = QHBoxLayout()
        self._index_btn = QPushButton("Update Index")
        self._index_btn.setProperty("class", "primary")
        self._index_btn.clicked.connect(self._start_index)
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._stop_index)
        clear_btn = QPushButton("Clear Index")
        clear_btn.clicked.connect(self._clear_index)
        action_row.addWidget(self._index_btn)
        action_row.addWidget(self._stop_btn)
        action_row.addWidget(clear_btn)
        index_layout.addLayout(action_row)
        layout.addWidget(index_group)

        layout.addStretch()

    def _load_saved_folders(self):
        if not self._sm:
            return
        saved = self._sm.get("rag.folders", [])
        if isinstance(saved, list):
            for f in saved:
                if f:
                    self._folders.addItem(str(f))

    def _save_folders(self):
        if not self._sm:
            return
        folders = [self._folders.item(i).text() for i in range(self._folders.count())]
        self._sm.set("rag.folders", folders)

    def _refresh_stats(self):
        if not self._indexer:
            self._stats_label.setText("Document library not initialized yet.")
            return
        stats = self._indexer.stats()
        text = f"{stats['documents']} documents, {stats['chunks']} sections"
        if stats["outdated_files"]:
            text += (f"\n{stats['outdated_files']} files were read by an older version or before "
                     "search by meaning was added. Press Update Index to read them again.")
        self._stats_label.setText(text)

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Add Folder to Document Library")
        if folder:
            existing = {self._folders.item(i).text() for i in range(self._folders.count())}
            if folder not in existing:
                self._folders.addItem(folder)
                self._save_folders()

    def _remove_folder(self):
        row = self._folders.currentRow()
        if row >= 0:
            folder = self._folders.takeItem(row).text()
            self._save_folders()
            if self._indexer:
                self._indexer.remove_folder(Path(folder))
                self._refresh_stats()

    def _start_index(self):
        folders = [Path(self._folders.item(i).text()) for i in range(self._folders.count())]
        if not folders:
            QMessageBox.information(self, "Documents", "Add at least one folder first.")
            return
        self._queue = folders[1:]
        folder = folders[0]
        self.index_started.emit(str(folder))
        self._run_index_worker(folder)

    def _run_index_worker(self, folder: Path):
        try:
            from backend.document_indexer import IndexWorker
            self._worker = IndexWorker(self._indexer, folder, self)
            self._worker.progress.connect(self._on_progress)
            self._worker.finished.connect(self._on_finished)
            self._worker.error.connect(self._on_error)
            self._worker.start()
            self._progress.setVisible(True)
            self._progress_label.setVisible(True)
            self._progress.setValue(0)
            self._index_btn.setEnabled(False)
            self._stop_btn.setEnabled(True)
        except Exception as e:
            QMessageBox.critical(self, "Index Error", str(e))

    def _stop_index(self):
        self._queue.clear()
        if self._worker:
            self._worker.stop()

    def _clear_index(self):
        reply = QMessageBox.question(
            self, "Clear Index",
            "Remove all indexed documents from search? Your original files are never touched.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._indexer.clear_index()
            self._refresh_stats()
            self.index_cleared.emit()

    def _on_progress(self, current: int, total: int, name: str):
        if total > 0:
            self._progress.setMaximum(total)
            self._progress.setValue(current)
        self._progress_label.setText(f"Reading: {name}")

    def _on_finished(self, stats: dict):
        if self._queue:
            next_folder = self._queue.pop(0)
            self.index_started.emit(str(next_folder))
            self._run_index_worker(next_folder)
            return
        self._progress.setVisible(False)
        self._progress_label.setVisible(False)
        self._index_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._refresh_stats()
        QMessageBox.information(
            self, "Library Updated",
            f"Added {stats['added']} files, skipped {stats['skipped']}, "
            f"failed {stats['failed']}."
        )

    def _on_error(self, msg: str):
        self._queue.clear()
        self._progress.setVisible(False)
        self._progress_label.setVisible(False)
        self._index_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        QMessageBox.critical(self, "Index Error", msg)
