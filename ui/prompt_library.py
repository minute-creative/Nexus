"""Prompt template library — save, load, and insert reusable prompts."""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QListWidget,
    QListWidgetItem, QTextEdit, QLineEdit, QLabel, QMessageBox,
    QSplitter, QWidget, QInputDialog,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont


class PromptLibraryDialog(QDialog):
    insert_requested = Signal(str)  # emitted with the prompt text

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        self.setWindowTitle("Prompt Library")
        self.resize(700, 480)
        self._build_ui()
        self._load_templates()

    # ------------------------------------------------------------------ build
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)

        splitter = QSplitter(Qt.Horizontal)

        # Left — list
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)

        search = QLineEdit(placeholderText="Search templates…")
        search.textChanged.connect(self._filter)
        lv.addWidget(search)

        self._list = QListWidget()
        self._list.currentItemChanged.connect(self._on_select)
        lv.addWidget(self._list)

        btn_row = QHBoxLayout()
        self._btn_new = QPushButton("+ New")
        self._btn_new.clicked.connect(self._new_template)
        self._btn_del = QPushButton("Delete")
        self._btn_del.clicked.connect(self._delete_template)
        btn_row.addWidget(self._btn_new)
        btn_row.addWidget(self._btn_del)
        lv.addLayout(btn_row)
        splitter.addWidget(left)

        # Right — editor
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)

        self._title_edit = QLineEdit(placeholderText="Template name")
        self._title_edit.setFont(QFont("Segoe UI", 11))
        rv.addWidget(self._title_edit)

        self._body = QTextEdit()
        self._body.setPlaceholderText(
            "Write your prompt here.\n\nUse {{variable}} for placeholders."
        )
        rv.addWidget(self._body)

        actions = QHBoxLayout()
        self._btn_save = QPushButton("Save")
        self._btn_save.clicked.connect(self._save_template)
        btn_insert = QPushButton("Insert into chat →")
        btn_insert.clicked.connect(self._insert)
        btn_insert.setProperty("accent", True)
        actions.addWidget(self._btn_save)
        actions.addStretch()
        actions.addWidget(btn_insert)
        rv.addLayout(actions)
        splitter.addWidget(right)

        splitter.setSizes([220, 460])
        root.addWidget(splitter)

        self._search_text = ""

    # ------------------------------------------------------------------ data
    def _templates(self) -> list:
        return self.sm.get("prompt_templates") or []

    def _save_all(self, templates):
        self.sm.set("prompt_templates", templates)

    def _load_templates(self):
        self._list.clear()
        q = self._search_text.lower()
        for t in self._templates():
            if q and q not in t["title"].lower() and q not in t["body"].lower():
                continue
            item = QListWidgetItem(t["title"])
            item.setData(Qt.UserRole, t["id"])
            self._list.addItem(item)

    def _filter(self, text: str):
        self._search_text = text
        self._load_templates()

    def _on_select(self, item):
        if not item:
            return
        tid = item.data(Qt.UserRole)
        for t in self._templates():
            if t["id"] == tid:
                self._title_edit.setText(t["title"])
                self._body.setPlainText(t["body"])
                break

    # ---------------------------------------------------------------- actions
    def _new_template(self):
        import uuid
        templates = self._templates()
        new = {"id": str(uuid.uuid4()), "title": "Untitled", "body": ""}
        templates.append(new)
        self._save_all(templates)
        self._load_templates()
        # select last
        self._list.setCurrentRow(self._list.count() - 1)
        self._title_edit.setFocus()
        self._title_edit.selectAll()

    def _save_template(self):
        item = self._list.currentItem()
        if not item:
            return
        tid = item.data(Qt.UserRole)
        templates = self._templates()
        for t in templates:
            if t["id"] == tid:
                t["title"] = self._title_edit.text().strip() or "Untitled"
                t["body"] = self._body.toPlainText()
                break
        self._save_all(templates)
        item.setText(self._title_edit.text().strip() or "Untitled")

    def _delete_template(self):
        item = self._list.currentItem()
        if not item:
            return
        tid = item.data(Qt.UserRole)
        reply = QMessageBox.question(self, "Delete", "Delete this template?",
                                     QMessageBox.Yes | QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        templates = [t for t in self._templates() if t["id"] != tid]
        self._save_all(templates)
        self._load_templates()
        self._title_edit.clear()
        self._body.clear()

    def _insert(self):
        text = self._body.toPlainText()
        if text.strip():
            self.insert_requested.emit(text)
            self.accept()
