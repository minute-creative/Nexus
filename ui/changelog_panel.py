"""Agent changes: what was changed, what was done, why, with undo, and folder access."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from backend import agent_changelog, file_access

_MAX_DIFF_LINES = 400
_ACCESS_LABELS = {
    file_access.EDIT: "Can read and change",
    file_access.READ: "Can only read",
    file_access.BLOCKED: "No access",
}


class ChangelogPanel(QWidget):
    """Left: tasks, newest first. Right: the files, the reasons and the exact lines."""

    def __init__(self, changelog: agent_changelog.AgentChangelog | None = None, parent=None):
        super().__init__(parent)
        self._log = changelog or agent_changelog.shared()
        self._entries: list[dict] = []
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search by task, file or reason")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self.refresh)
        top.addWidget(self._search, 1)
        self._export_btn = QPushButton("Export")
        self._export_btn.setProperty("class", "chip")
        self._export_btn.clicked.connect(self._export)
        top.addWidget(self._export_btn)
        layout.addLayout(top)

        self._message = QLabel()
        self._message.setProperty("class", "muted")
        self._message.setTextFormat(Qt.PlainText)
        self._message.setWordWrap(True)
        layout.addWidget(self._message)

        splitter = QSplitter(Qt.Horizontal)
        self._list = QListWidget()
        self._list.setAccessibleName("Agent tasks")
        self._list.setWordWrap(True)
        self._list.currentRowChanged.connect(self._show_entry)
        splitter.addWidget(self._list)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self._detail = QPlainTextEdit()
        self._detail.setReadOnly(True)
        self._detail.setProperty("class", "mono")
        self._detail.setAccessibleName("What changed and why")
        rl.addWidget(self._detail)
        self._undo_btn = QPushButton("Undo this task")
        self._undo_btn.clicked.connect(self._toggle_undo)
        rl.addWidget(self._undo_btn, 0, Qt.AlignLeft)
        splitter.addWidget(right)
        splitter.setSizes([240, 460])
        layout.addWidget(splitter, 1)

    def refresh(self):
        row = self._list.currentRow()
        keep = self._entries[row]["id"] if 0 <= row < len(self._entries) else None
        query = self._search.text()
        self._entries = self._log.entries(query)
        self._list.blockSignals(True)
        self._list.clear()
        for e in self._entries:
            when = datetime.fromisoformat(e["ts"]).strftime("%d %b, %H:%M")
            count = len({f["path"] for f in e["files"]})
            state = ", undone" if self._is_undone(e) else ""
            self._list.addItem(QListWidgetItem(
                f"{e['request'][:120]}\n{when}, {count} file{'' if count == 1 else 's'}{state}"))
        self._list.blockSignals(False)
        self._export_btn.setEnabled(bool(self._entries))
        if not self._entries:
            self._message.setText(
                "Nothing matches your search." if query.strip()
                else "The agent has not changed any files yet. Changes will be listed here with the reason.")
            self._detail.clear()
            self._undo_btn.setVisible(False)
            return
        self._message.setText("")
        self._list.setCurrentRow(next((i for i, e in enumerate(self._entries) if e["id"] == keep), 0))

    @staticmethod
    def _is_undone(entry: dict) -> bool:
        return all(f["undone"] for f in entry["files"])

    def _show_entry(self, row: int):
        if not 0 <= row < len(self._entries):
            return
        entry = self._entries[row]
        self._undo_btn.setVisible(True)
        self._undo_btn.setText("Redo this task" if self._is_undone(entry) else "Undo this task")
        self._detail.clear()
        self._write(f"Asked: {entry['request']}\n")
        if entry["done"]:
            self._write(f"Done: {entry['done']}\n")
        if entry["status"] not in ("done", "running"):
            self._write(f"This task ended early ({entry['status']}).\n")
        left = _MAX_DIFF_LINES
        for f in entry["files"]:
            self._write(f"\n{f['action']}: {f['path']} (+{f['added']} -{f['removed']})\n")
            self._write(f"Why: {f['why'] or 'The agent gave no reason.'}\n")
            lines = self._log.diff(f["id"])
            for line in lines[:left]:
                colour = {"+": "#22c55e", "-": "#ef4444"}.get(line[:1], "")
                self._write(f"  {line}\n", colour)
            if len(lines) > left:
                self._write(f"  ... {len(lines) - left} more lines not shown\n")
            left = max(0, left - len(lines))
        self._detail.moveCursor(QTextCursor.Start)

    def _write(self, text: str, colour: str = ""):
        cursor = QTextCursor(self._detail.document())
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        if colour:
            fmt.setForeground(QColor(colour))
        cursor.insertText(text, fmt)

    def _toggle_undo(self):
        entry = self._entries[self._list.currentRow()]
        redo = self._is_undone(entry)
        try:
            count = (self._log.redo_task if redo else self._log.undo_task)(entry["id"])
        except agent_changelog.ChangedSince as e:
            self._message.setText(
                f"Nothing was changed. {e} was edited after the agent worked on it, "
                "so going back would lose those edits.")
            return
        except OSError as e:
            self._message.setText(f"Nothing was changed. The files could not be written: {e}")
            return
        self.refresh()
        self._message.setText(
            f"{'Redone' if redo else 'Undone'}: {count} file{'' if count == 1 else 's'} put back.")

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export changelog", "agent-changelog.md", "Markdown (*.md)")
        if not path:
            return
        try:
            Path(path).write_text(self._log.as_markdown(self._entries), encoding="utf-8")
            self._message.setText(f"Saved to {path}")
        except OSError as e:
            self._message.setText(f"Could not save the changelog: {e}")


class FoldersPanel(QGroupBox):
    """Which folders the agent may read or change. Everything else is off limits."""

    def __init__(self, settings_manager, parent=None):
        super().__init__("Folders MiniKeep can use", parent)
        self._sm = settings_manager
        self._layout = QVBoxLayout(self)
        note = QLabel("The agent cannot open anything outside these folders.")
        note.setProperty("class", "muted")
        self._layout.addWidget(note)
        self._rows = QVBoxLayout()
        self._layout.addLayout(self._rows)
        add = QPushButton("Add folder")
        add.setProperty("class", "chip")
        add.clicked.connect(self._add)
        self._layout.addWidget(add, 0, Qt.AlignLeft)
        self._draw()

    def _draw(self):
        while self._rows.count():
            self._rows.takeAt(0).widget().deleteLater()
        for index, folder in enumerate(file_access.get_folders(self._sm)):
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            path = Path(folder["path"])
            # "Documents" is easier to read than the full path, which the tooltip still shows.
            short = path.relative_to(Path.home()) if path.is_relative_to(Path.home()) else path
            label = QLabel(str(short))
            label.setToolTip(folder["path"])
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            line.addWidget(label, 1)
            access = QComboBox()
            access.setAccessibleName(f"Access to {folder['path']}")
            for level in file_access.ACCESS_LEVELS:
                access.addItem(_ACCESS_LABELS[level], level)
            access.setCurrentIndex(access.findData(folder["access"]))
            access.currentIndexChanged.connect(
                lambda _i, n=index, box=access: self._set_access(n, box.currentData()))
            line.addWidget(access)
            remove = QPushButton("Remove")
            remove.setProperty("class", "ghost")
            remove.setAccessibleName(f"Remove {folder['path']}")
            remove.clicked.connect(lambda _c=False, n=index: self._remove(n))
            line.addWidget(remove)
            self._rows.addWidget(row)

    def _set_access(self, index: int, access: str):
        folders = file_access.get_folders(self._sm)
        folders[index]["access"] = access
        file_access.set_folders(folders, self._sm)

    def _remove(self, index: int):
        folders = file_access.get_folders(self._sm)
        del folders[index]
        file_access.set_folders(folders, self._sm)
        self._draw()

    def _add(self):
        path = QFileDialog.getExistingDirectory(self, "Add folder")
        if path:
            self.add_folder(path)

    def add_folder(self, path: str):
        folders = file_access.get_folders(self._sm)
        path = str(Path(path))
        if any(Path(f["path"]) == Path(path) for f in folders):
            return
        if file_access.is_protected(path):
            QMessageBox.information(
                self, "Folder not added",
                "This folder holds system files, passwords or MiniKeep's own data, so the agent cannot use it.")
            return
        # A new folder starts read only: changing files is a second, separate choice.
        folders.append({"path": path, "access": file_access.READ})
        file_access.set_folders(folders, self._sm)
        self._draw()
