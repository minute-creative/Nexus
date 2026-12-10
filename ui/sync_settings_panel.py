"""Full sync settings page — git repo URL, devices, export/import."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class SyncSettingsPanel(QWidget):
    sync_enabled     = Signal(str)   # repo URL
    sync_disabled    = Signal()
    export_requested = Signal()
    import_requested = Signal()
    test_connection  = Signal(str)   # repo URL

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._setup_ui()
        self._load_settings()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # ── Method ──────────────────────────────────────────────────────────
        method_group = QGroupBox("Sync Method")
        method_layout = QVBoxLayout(method_group)
        self._method = QComboBox()
        self._method.addItems([
            "Git Repository (GitHub / GitLab)",
            "Cloud Folder (Dropbox / OneDrive / Google Drive)",
            "Manual Export/Import Only",
        ])
        method_layout.addWidget(self._method)

        repo_row = QHBoxLayout()
        self._repo_input = QLineEdit()
        self._repo_input.setPlaceholderText("https://github.com/username/nexus-vault.git")
        self._connect_btn = QPushButton("Connect")
        self._connect_btn.clicked.connect(self._on_connect)
        self._test_btn = QPushButton("Test")
        self._test_btn.clicked.connect(self._on_test)
        repo_row.addWidget(self._repo_input, 1)
        repo_row.addWidget(self._test_btn)
        repo_row.addWidget(self._connect_btn)
        method_layout.addLayout(repo_row)
        layout.addWidget(method_group)

        # ── Devices ─────────────────────────────────────────────────────────
        devices_group = QGroupBox("Connected Devices")
        devices_layout = QVBoxLayout(devices_group)
        self._devices_list = QListWidget()
        self._devices_list.setMaximumHeight(120)
        devices_layout.addWidget(self._devices_list)
        layout.addWidget(devices_group)

        # ── Interval ────────────────────────────────────────────────────────
        interval_group = QGroupBox("Sync Interval")
        interval_layout = QHBoxLayout(interval_group)
        interval_layout.addWidget(QLabel("Auto-sync every:"))
        self._interval = QComboBox()
        self._interval.addItems([
            "1 minute", "5 minutes", "15 minutes", "30 minutes", "1 hour", "Manual only"
        ])
        self._interval.setCurrentIndex(1)  # 5 minutes default
        interval_layout.addWidget(self._interval, 1)
        layout.addWidget(interval_group)

        # ── Export / Import ─────────────────────────────────────────────────
        transfer_row = QHBoxLayout()
        self._export_btn = QPushButton("Export Vault (.zip)")
        self._import_btn = QPushButton("Import Vault")
        self._export_btn.clicked.connect(self.export_requested.emit)
        self._import_btn.clicked.connect(self.import_requested.emit)
        transfer_row.addWidget(self._export_btn)
        transfer_row.addWidget(self._import_btn)
        layout.addLayout(transfer_row)

        layout.addStretch()

    def _load_settings(self):
        url = self._sm.get("sync.remote_url", "")
        if url:
            self._repo_input.setText(url)

    def _on_connect(self):
        url = self._repo_input.text().strip()
        if url:
            self._sm.set("sync.remote_url", url)
            self.sync_enabled.emit(url)

    def _on_test(self):
        url = self._repo_input.text().strip()
        if url:
            self.test_connection.emit(url)

    def set_devices(self, devices: list[dict]):
        """Populate device list. Each dict: {name, is_this_device, last_sync}."""
        self._devices_list.clear()
        for d in devices:
            label = d.get("name", "Unknown device")
            if d.get("is_this_device"):
                label += "  (this device)"
            elif d.get("last_sync"):
                label += f"  (last sync: {d['last_sync']})"
            self._devices_list.addItem(f"💻  {label}")
