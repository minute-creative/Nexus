"""Project configuration panel — instructions, skills, files, connectors."""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTextEdit, QLineEdit, QListWidget, QListWidgetItem,
    QFileDialog, QInputDialog, QScrollArea, QFrame, QMessageBox,
)
from PySide6.QtCore import Qt, Signal

from backend.project_system import Project, ProjectManager


class ProjectPanel(QWidget):
    """Right-side panel for editing a project's configuration."""
    closed = Signal()
    project_updated = Signal(str)  # project_id

    def __init__(self, project_manager: ProjectManager, parent=None):
        super().__init__(parent)
        self._pm = project_manager
        self._project: Project | None = None
        self.setFixedWidth(340)
        self.setStyleSheet("background: #0d0d0f; border-left: 1px solid #1f1f23;")
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        self._title = QLabel("Project")
        self._title.setStyleSheet("font-size: 15px; font-weight: 600;")
        hdr.addWidget(self._title)
        hdr.addStretch()
        btn_close = QPushButton("✕")
        btn_close.setFixedSize(28, 28)
        btn_close.setStyleSheet("border:none;background:transparent;color:#71717a;font-size:16px")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.closed.emit)
        hdr.addWidget(btn_close)
        layout.addLayout(hdr)

        # Scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border:none")
        inner = QWidget()
        self._inner = QVBoxLayout(inner)
        self._inner.setContentsMargins(0, 0, 0, 0)
        self._inner.setSpacing(14)

        # Name
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("Project name")
        self._name_edit.setStyleSheet("font-size:14px;font-weight:600")
        self._name_edit.textChanged.connect(self._save)
        self._inner.addWidget(self._name_edit)

        # Instructions
        lbl_inst = QLabel("PROJECT INSTRUCTIONS")
        lbl_inst.setStyleSheet("font-size:10px;color:#52525b;font-weight:600")
        self._inner.addWidget(lbl_inst)
        self._instructions = QTextEdit()
        self._instructions.setPlaceholderText(
            "Tell the model how to behave in this project.\n"
            "These instructions are prepended to every chat in the project."
        )
        self._instructions.setMaximumHeight(160)
        self._instructions.textChanged.connect(self._save)
        self._inner.addWidget(self._instructions)

        # Skills
        self._add_section("SKILLS", "Skills are reusable prompt snippets.",
                          "_skills_list", "_btn_add_skill", self._add_skill)

        # Files
        self._add_section("FILES", "Reference documents attached to every chat.",
                          "_files_list", "_btn_add_file", self._add_file)

        # Connectors
        self._add_section("CONNECTORS", "MCP servers connected to this project.",
                          "_connectors_list", "_btn_add_connector", self._add_connector)

        # Plugins
        self._add_section("PLUGINS", "Custom tool integrations.",
                          "_plugins_list", "_btn_add_plugin", self._add_plugin)

        self._inner.addStretch()

        # Delete project
        btn_del = QPushButton("Delete Project")
        btn_del.setProperty("class", "danger")
        btn_del.setFixedHeight(32)
        btn_del.setCursor(Qt.PointingHandCursor)
        btn_del.clicked.connect(self._delete_project)
        self._inner.addWidget(btn_del)

        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

    def _add_section(self, title: str, desc: str, list_attr: str, btn_attr: str, add_fn):
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color:#1f1f23")
        self._inner.addWidget(sep)

        lbl = QLabel(title)
        lbl.setStyleSheet("font-size:10px;color:#52525b;font-weight:600")
        self._inner.addWidget(lbl)

        d = QLabel(desc)
        d.setWordWrap(True)
        d.setStyleSheet("font-size:11px;color:#71717a")
        self._inner.addWidget(d)

        lst = QListWidget()
        lst.setMaximumHeight(100)
        setattr(self, list_attr, lst)
        self._inner.addWidget(lst)

        btn = QPushButton("+ Add")
        btn.setFixedHeight(28)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(add_fn)
        setattr(self, btn_attr, btn)
        self._inner.addWidget(btn)

    # ── Load / Save ──

    def load_project(self, project: Project):
        self._project = project
        self._title.setText(project.name)
        self._name_edit.blockSignals(True)
        self._name_edit.setText(project.name)
        self._name_edit.blockSignals(False)

        self._instructions.blockSignals(True)
        self._instructions.setPlainText(project.instructions)
        self._instructions.blockSignals(False)

        self._skills_list.clear()
        for s in project.skills:
            item = QListWidgetItem(s.get("name", "Skill"))
            item.setData(Qt.UserRole, s.get("id"))
            self._skills_list.addItem(item)

        self._files_list.clear()
        for f in project.files:
            self._files_list.addItem(f)

        self._connectors_list.clear()
        for c in project.connectors:
            self._connectors_list.addItem(c.get("name", "Connector"))

        self._plugins_list.clear()
        for p in project.plugins:
            self._plugins_list.addItem(p.get("name", "Plugin"))

    def _save(self):
        if not self._project:
            return
        self._project.name = self._name_edit.text().strip() or "Untitled"
        self._project.instructions = self._instructions.toPlainText()
        self._title.setText(self._project.name)
        self._pm.update(self._project)
        self.project_updated.emit(self._project.id)

    # ── Actions ──

    def _add_skill(self):
        if not self._project:
            return
        name, ok = QInputDialog.getText(self, "New Skill", "Skill name:")
        if not ok or not name.strip():
            return
        prompt, ok2 = QInputDialog.getMultiLineText(
            self, "Skill Prompt", f"Prompt for '{name}':", "")
        if ok2:
            self._pm.add_skill(self._project.id, name.strip(), prompt)
            self.load_project(self._pm.get(self._project.id))

    def _add_file(self):
        if not self._project:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Add File")
        if path:
            self._pm.add_file(self._project.id, path)
            self.load_project(self._pm.get(self._project.id))

    def _add_connector(self):
        if not self._project:
            return
        name, ok = QInputDialog.getText(self, "Add Connector", "Connector name:")
        if ok and name.strip():
            self._pm.add_connector(self._project.id, {"name": name.strip()})
            self.load_project(self._pm.get(self._project.id))

    def _add_plugin(self):
        if not self._project:
            return
        name, ok = QInputDialog.getText(self, "Add Plugin", "Plugin name:")
        if ok and name.strip():
            self._pm.add_plugin(self._project.id, {"name": name.strip()})
            self.load_project(self._pm.get(self._project.id))

    def _delete_project(self):
        if not self._project:
            return
        reply = QMessageBox.question(
            self, "Delete Project",
            f"Delete project '{self._project.name}'?\nConversations will not be deleted.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            pid = self._project.id
            self._pm.delete(pid)
            self._project = None
            self.closed.emit()
            self.project_updated.emit(pid)
