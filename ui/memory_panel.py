"""Memory browser panel — review pending facts, browse and edit approved memories."""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class MemoryPanel(QWidget):
    """Panel for reviewing pending extracted memories and browsing/editing the vault."""

    memory_changed = Signal()

    def __init__(self, memory_vault, parent=None, settings_manager=None):
        super().__init__(parent)
        self._mv = memory_vault
        self._sm = settings_manager
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Header
        header = QHBoxLayout()
        title = QLabel("Memory")
        title.setProperty("class", "heading")
        header.addWidget(title)
        header.addStretch()

        self._count_label = QLabel("Memories: 0")
        self._count_label.setProperty("class", "muted")
        header.addWidget(self._count_label)
        layout.addLayout(header)

        if self._sm is not None:
            self._ctx_toggle = QCheckBox("Use memory in chat")
            self._ctx_toggle.setAccessibleName("Toggle using saved memories in chat")
            val = self._sm.get("memory_in_context", True)
            self._ctx_toggle.setChecked(val if isinstance(val, bool) else True)
            self._ctx_toggle.toggled.connect(lambda c: self._sm.set("memory_in_context", c))
            layout.addWidget(self._ctx_toggle)

        # Pending review section (hidden when empty)
        self._review_group = QGroupBox("Review (0)")
        self._review_box = QVBoxLayout(self._review_group)
        self._review_box.setContentsMargins(8, 8, 8, 8)
        self._review_box.setSpacing(6)
        self._review_group.setVisible(False)
        layout.addWidget(self._review_group)

        # Search
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search memories...")
        self._search.setAccessibleName("Search saved memories")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._refresh)
        layout.addWidget(self._search)

        # Tree
        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setAccessibleName("Memories grouped by category")
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._tree.itemDoubleClicked.connect(self._on_edit)
        layout.addWidget(self._tree, 1)

        # Footer buttons
        footer = QHBoxLayout()
        open_btn = QPushButton("Open Vault Folder")
        open_btn.clicked.connect(self._open_vault_folder)
        clear_btn = QPushButton("Clear All Memory")
        clear_btn.setProperty("class", "danger")
        clear_btn.clicked.connect(self._on_clear_all)
        footer.addWidget(open_btn)
        footer.addWidget(clear_btn)
        footer.addStretch()
        layout.addLayout(footer)

        self._refresh_review()
        self._refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_review()

    def _clear_layout(self, lyt):
        while lyt.count():
            item = lyt.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _refresh_review(self):
        self._clear_layout(self._review_box)
        if not hasattr(self._mv, "list_pending"):
            self._review_group.setVisible(False)
            return
        pending = self._mv.list_pending()
        if not pending:
            self._review_group.setVisible(False)
            return

        self._review_group.setTitle(f"Review ({len(pending)})")
        self._review_group.setVisible(True)
        for entry in pending:
            row = QHBoxLayout()
            row.setSpacing(6)
            cat = entry.get("category", "facts")
            fact = entry.get("fact", "")
            pid = entry.get("id", "")
            lbl = QLabel(f"[{cat}] {fact}")
            lbl.setWordWrap(True)
            row.addWidget(lbl, 1)

            btn_ok = QPushButton("Approve")
            btn_ok.setProperty("class", "primary")
            btn_ok.setFixedHeight(26)
            btn_ok.clicked.connect(lambda _=False, p=pid: self._approve_pending(p))
            row.addWidget(btn_ok)

            btn_no = QPushButton("Reject")
            btn_no.setProperty("class", "ghost")
            btn_no.setFixedHeight(26)
            btn_no.clicked.connect(lambda _=False, p=pid: self._reject_pending(p))
            row.addWidget(btn_no)
            self._review_box.addLayout(row)

    def _approve_pending(self, pending_id: str):
        if hasattr(self._mv, "approve") and self._mv.approve(pending_id):
            self._refresh_review()
            self._refresh()
            self.memory_changed.emit()

    def _reject_pending(self, pending_id: str):
        if hasattr(self._mv, "reject") and self._mv.reject(pending_id):
            self._refresh_review()
            self._refresh()
            self.memory_changed.emit()

    def _refresh(self):
        self._tree.clear()
        query = self._search.text().lower().strip()
        memories = self._mv.all_memories()
        total = sum(len(v) for v in memories.values())
        self._count_label.setText(f"Memories: {total}")

        for category, facts in sorted(memories.items()):
            filtered = [f for f in facts if not query or query in f.lower()]
            if not filtered:
                continue
            cat_item = QTreeWidgetItem([f"{category.capitalize()} ({len(filtered)})"])
            cat_item.setExpanded(True)
            self._tree.addTopLevelItem(cat_item)
            for fact in filtered:
                fact_item = QTreeWidgetItem([fact])
                fact_item.setData(0, Qt.UserRole, (category, fact))
                cat_item.addChild(fact_item)

    def _on_context_menu(self, pos):
        item = self._tree.itemAt(pos)
        if not item or item.data(0, Qt.UserRole) is None:
            return
        menu = QMenu(self)
        edit_action = menu.addAction("Edit...")
        delete_action = menu.addAction("Delete")
        action = menu.exec(self._tree.viewport().mapToGlobal(pos))
        if action == edit_action:
            self._on_edit(item, 0)
        elif action == delete_action:
            self._on_delete(item)

    def _on_edit(self, item: QTreeWidgetItem, _col: int):
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        category, old_fact = data
        new_fact, ok = QInputDialog.getText(
            self, "Edit Memory", "Edit this memory:", text=old_fact
        )
        if ok and new_fact.strip() and new_fact.strip() != old_fact:
            self._mv.forget(old_fact)
            self._mv.remember(category, new_fact.strip())
            self._refresh()
            self.memory_changed.emit()

    def _on_delete(self, item: QTreeWidgetItem):
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        _, fact = data
        reply = QMessageBox.question(
            self,
            "Delete Memory",
            f"Delete this memory?\n\n{fact}",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self._mv.forget(fact)
            self._refresh()
            self.memory_changed.emit()

    def _on_clear_all(self):
        reply = QMessageBox.question(
            self,
            "Clear All Memory",
            "Delete ALL memories? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self._mv.wipe()
            self._refresh()
            self.memory_changed.emit()

    def _open_vault_folder(self):
        path = self._mv.path
        if sys.platform == "win32":
            os.startfile(str(path))
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", str(path)])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", str(path)])
