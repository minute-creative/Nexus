"""Plugin marketplace UI — browse installed plugins and manage them."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QMessageBox, QFrame,
)


class PluginMarketplace(QWidget):
    """Panel for managing installed plugins."""

    def __init__(self, plugin_manager, parent=None):
        super().__init__(parent)
        self._pm = plugin_manager
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Plugins")
        title.setStyleSheet("font-size: 15px; font-weight: bold; color: #f4f4f5;")
        header.addWidget(title)
        header.addStretch()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setFixedWidth(70)
        refresh_btn.clicked.connect(self._refresh)
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        layout.addWidget(QLabel(
            "Plugins are loaded from ~/.nexus/plugins/. Each plugin is a folder\n"
            "containing plugin.json and main.py."
        ))

        self._list = QListWidget()
        self._list.setStyleSheet(
            "QListWidget { background: #18181b; border: 1px solid #3f3f46; border-radius: 6px; }"
            "QListWidget::item { padding: 10px; border-bottom: 1px solid #27272a; color: #f4f4f5; }"
            "QListWidget::item:selected { background: #2563eb; }"
        )
        self._list.currentRowChanged.connect(self._on_selection_changed)
        layout.addWidget(self._list, 1)

        btn_row = QHBoxLayout()
        self._load_btn = QPushButton("Load")
        self._load_btn.setEnabled(False)
        self._load_btn.clicked.connect(self._on_load)
        btn_row.addWidget(self._load_btn)
        self._unload_btn = QPushButton("Unload")
        self._unload_btn.setEnabled(False)
        self._unload_btn.clicked.connect(self._on_unload)
        btn_row.addWidget(self._unload_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Detail pane
        self._detail = QFrame()
        self._detail.setStyleSheet(
            "background: #27272a; border-radius: 6px; padding: 8px;"
        )
        detail_layout = QVBoxLayout(self._detail)
        detail_layout.setContentsMargins(8, 8, 8, 8)
        self._detail_name = QLabel("")
        self._detail_name.setStyleSheet("font-weight: bold; color: #f4f4f5;")
        self._detail_desc = QLabel("")
        self._detail_desc.setWordWrap(True)
        self._detail_desc.setStyleSheet("color: #a1a1aa;")
        self._detail_warn = QLabel("")
        self._detail_warn.setStyleSheet("color: #f59e0b;")
        self._detail_warn.setVisible(False)
        detail_layout.addWidget(self._detail_name)
        detail_layout.addWidget(self._detail_desc)
        detail_layout.addWidget(self._detail_warn)
        layout.addWidget(self._detail)

        self._refresh()

    def _refresh(self):
        self._list.clear()
        discovered = self._pm.discover()
        loaded = set(self._pm.list_loaded())

        for name in discovered:
            manifest = self._pm.get_manifest(name) or {}
            status = "● Loaded" if name in loaded else "○ Not loaded"
            label = f"{manifest.get('name', name)}  {status}"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, name)
            item.setForeground(
                Qt.green if name in loaded else Qt.gray
            )
            self._list.addItem(item)

        if not discovered:
            placeholder = QListWidgetItem("No plugins found in ~/.nexus/plugins/")
            placeholder.setFlags(placeholder.flags() & ~Qt.ItemIsSelectable)
            placeholder.setForeground(Qt.gray)
            self._list.addItem(placeholder)

    def _on_selection_changed(self, row: int):
        item = self._list.item(row)
        if not item:
            self._load_btn.setEnabled(False)
            self._unload_btn.setEnabled(False)
            return
        name = item.data(Qt.UserRole)
        if not name:
            return
        manifest = self._pm.get_manifest(name) or {}
        loaded = name in self._pm.list_loaded()
        self._load_btn.setEnabled(not loaded)
        self._unload_btn.setEnabled(loaded)
        self._detail_name.setText(
            f"{manifest.get('name', name)} v{manifest.get('version', '?')}"
            f"  by {manifest.get('author', 'unknown')}"
        )
        self._detail_desc.setText(manifest.get("description", ""))
        if self._pm.wants_network(name):
            self._detail_warn.setText("⚠ This plugin requests internet access.")
            self._detail_warn.setVisible(True)
        else:
            self._detail_warn.setVisible(False)

    def _on_load(self):
        item = self._list.currentItem()
        if not item:
            return
        name = item.data(Qt.UserRole)
        if not name:
            return
        if self._pm.wants_network(name):
            reply = QMessageBox.question(
                self, "Plugin Network Access",
                f"Plugin '{name}' requests internet access. Load anyway?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
        ok = self._pm.load(name)
        if ok:
            QMessageBox.information(self, "Plugin Loaded", f"'{name}' loaded successfully.")
        else:
            QMessageBox.warning(self, "Load Failed",
                                f"Could not load plugin '{name}'. Check the console for errors.")
        self._refresh()

    def _on_unload(self):
        item = self._list.currentItem()
        if not item:
            return
        name = item.data(Qt.UserRole)
        if name:
            self._pm.unload(name)
            self._refresh()
