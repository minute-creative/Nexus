"""Memory browser panel — shows all memories grouped by category."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class MemoryPanel(QWidget):
    """Sidebar panel for browsing, editing, and deleting memories."""

    memory_changed = Signal()

    def __init__(self, memory_vault, parent=None):
        super().__init__(parent)
        self._mv = memory_vault
        self._setup_ui()

    # ── Setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # Header
        header = QHBoxLayout()
        header.addWidget(QLabel("🧠 Memory"))
        header.addStretch()
        settings_btn = QPushButton("⚙")
        settings_btn.setFixedSize(24, 24)
        settings_btn.setFlat(True)
        settings_btn.setToolTip("Memory settings")
        settings_btn.clicked.connect(self._on_settings)
        header.addWidget(settings_btn)
        layout.addLayout(header)

        # Search
        self._search = QLineEdit()
        self._search.setPlaceholderText("🔍 Search memories…")
        self._search.textChanged.connect(self._refresh)
        layout.addWidget(self._search)

        # Tree
        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._tree.itemDoubleClicked.connect(self._on_edit)
        layout.addWidget(self._tree, 1)

        # Footer buttons
        footer = QHBoxLayout()
        open_btn = QPushButton("Open Vault Folder")
        open_btn.clicked.connect(self._open_vault_folder)
        clear_btn = QPushButton("Clear All Memory")
        clear_btn.clicked.connect(self._on_clear_all)
        footer.addWidget(open_btn)
        footer.addWidget(clear_btn)
        layout.addLayout(footer)

        self._refresh()

    # ── Data ───────────────────────────────────────────────────────────────

    def _refresh(self):
        self._tree.clear()
        query = self._search.text().lower().strip()
        memories = self._mv.all_memories()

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

    # ── Slots ──────────────────────────────────────────────────────────────

    def _on_context_menu(self, pos):
        item = self._tree.itemAt(pos)
        if not item or item.data(0, Qt.UserRole) is None:
            return
        menu = QMenu(self)
        edit_action = menu.addAction("Edit…")
        delete_action = menu.addAction("Delete")
        action = menu.exec(self._tree.viewport().mapToGlobal(pos))
        if action == edit_action:
            self._on_edit(item, 0)
        elif action == delete_action:
            self._on_delete(item)

    def _on_edit(self, item: QTreeWidgetItem, col: int):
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
            self, "Delete Memory",
            f"Delete this memory?\n\n{fact}",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self._mv.forget(fact)
            self._refresh()
            self.memory_changed.emit()

    def _on_clear_all(self):
        reply = QMessageBox.question(
            self, "Clear All Memory",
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
            import os
            os.startfile(str(path))
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", str(path)])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", str(path)])

    def _on_settings(self):
        pass  # Hook for future memory settings dialog
