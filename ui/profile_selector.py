"""Profile switcher — compact toolbar widget + full management dialog."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class ProfileSwitcher(QWidget):
    """Compact combo-box that lets the user switch profiles instantly."""

    profile_changed = Signal(str)   # profile_id

    def __init__(self, profile_manager, parent=None):
        super().__init__(parent)
        self._pm = profile_manager
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        layout.addWidget(QLabel("Profile:"))
        self._combo = QComboBox()
        self._combo.setMinimumWidth(130)
        self._combo.currentIndexChanged.connect(self._on_changed)
        layout.addWidget(self._combo)

        manage_btn = QPushButton("Edit")
        manage_btn.setProperty("class", "ghost")
        manage_btn.setAccessibleName("Manage profiles")
        manage_btn.setToolTip("Manage profiles")
        manage_btn.clicked.connect(self._open_manager)
        layout.addWidget(manage_btn)

        self._refresh()

    def _refresh(self):
        self._combo.blockSignals(True)
        self._combo.clear()
        active = self._pm.active().id
        for p in self._pm.all_profiles():
            self._combo.addItem(p.display_name(), p.id)
            if p.id == active:
                self._combo.setCurrentIndex(self._combo.count() - 1)
        self._combo.blockSignals(False)

    def _on_changed(self, _idx: int):
        pid = self._combo.currentData()
        if pid:
            self._pm.switch(pid)
            self.profile_changed.emit(pid)

    def _open_manager(self):
        dlg = ProfileManagerDialog(self._pm, self)
        if dlg.exec() == QDialog.Accepted:
            self._refresh()


class ProfileManagerDialog(QDialog):
    """Create, edit, and delete profiles."""

    def __init__(self, profile_manager, parent=None):
        super().__init__(parent)
        self._pm = profile_manager
        self.setWindowTitle("Manage Profiles")
        self.setMinimumWidth(480)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._on_select)
        layout.addWidget(self._list)

        # Edit area
        edit_layout = QVBoxLayout()
        edit_layout.addWidget(QLabel("System Prompt:"))
        self._prompt = QTextEdit()
        self._prompt.setMaximumHeight(100)
        self._prompt.setPlaceholderText("Leave blank for default behaviour")
        edit_layout.addWidget(self._prompt)

        btn_row = QHBoxLayout()
        new_btn = QPushButton("New Profile")
        new_btn.clicked.connect(self._new_profile)
        delete_btn = QPushButton("Delete")
        delete_btn.clicked.connect(self._delete_profile)
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self._save_profile)
        btn_row.addWidget(new_btn)
        btn_row.addWidget(delete_btn)
        btn_row.addStretch()
        btn_row.addWidget(save_btn)
        edit_layout.addLayout(btn_row)
        layout.addLayout(edit_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.accept)
        layout.addWidget(buttons)

        self._refresh_list()

    def _refresh_list(self):
        self._list.clear()
        for p in self._pm.all_profiles():
            item = QListWidgetItem(p.display_name())
            item.setData(1000, p.id)
            self._list.addItem(item)

    def _on_select(self, row: int):
        if row < 0:
            return
        pid = self._list.item(row).data(1000)
        p = next((x for x in self._pm.all_profiles() if x.id == pid), None)
        if p:
            self._prompt.setPlainText(p.system_prompt)

    def _new_profile(self):
        name, ok = QInputDialog.getText(self, "New Profile", "Profile name:")
        if ok and name.strip():
            pid = name.strip().lower().replace(" ", "_")
            self._pm.create(pid, name.strip())
            self._refresh_list()

    def _delete_profile(self):
        item = self._list.currentItem()
        if not item:
            return
        pid = item.data(1000)
        if not self._pm.delete(pid):
            QMessageBox.information(self, "Delete Profile",
                                    "Built-in profiles cannot be deleted.")
            return
        self._refresh_list()

    def _save_profile(self):
        item = self._list.currentItem()
        if not item:
            return
        pid = item.data(1000)
        p = next((x for x in self._pm.all_profiles() if x.id == pid), None)
        if p:
            p.system_prompt = self._prompt.toPlainText()
            self._pm.update(p)
