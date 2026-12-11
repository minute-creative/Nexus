"""Production sidebar — project selector, conversation list, branches, navigation tabs."""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QMenu, QFrame, QLineEdit,
    QComboBox, QStackedWidget, QScrollArea, QToolButton, QInputDialog,
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QAction, QFont, QIcon, QPixmap, QPainter, QColor


def _dot_icon(color: str, size: int = 10) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    p.drawEllipse(0, 0, size, size)
    p.end()
    return QIcon(pix)


class _NavButton(QPushButton):
    """Icon-only navigation button for the sidebar rail."""
    def __init__(self, text: str, tooltip: str, parent=None):
        super().__init__(text, parent)
        self.setFixedSize(36, 36)
        self.setToolTip(tooltip)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            QPushButton {
                font-size: 16px; border-radius: 8px; border: none;
                background: transparent; color: #71717a;
            }
            QPushButton:hover { background: #1a1a1f; color: #f4f4f5; }
            QPushButton:checked { background: #1e1e28; color: #f4f4f5; }
        """)


class Sidebar(QWidget):
    new_chat_requested = Signal()
    conversation_selected = Signal(str)
    conversation_deleted = Signal(str)
    folder_changed = Signal(str, str)   # conv_id, folder_name
    settings_requested = Signal()
    download_requested = Signal()
    branch_create_requested = Signal()
    branch_switch_requested = Signal(str)
    branch_merge_requested = Signal(str)
    branch_delete_requested = Signal(str)
    project_changed = Signal(str)       # project_id or "" for all
    project_settings_requested = Signal(str)  # project_id

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(260)
        self._conversations = []
        self._setup_ui()

    def _setup_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Left rail (icons) ──
        rail = QWidget()
        rail.setFixedWidth(44)
        rail.setStyleSheet("background: #08080a; border-right: 1px solid #1f1f23;")
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(4, 10, 4, 10)
        rail_layout.setSpacing(4)

        self._nav_chats = _NavButton("💬", "Chats")
        self._nav_chats.setChecked(True)
        self._nav_projects = _NavButton("📁", "Projects")
        self._nav_settings = _NavButton("⚙", "Settings")
        self._nav_download = _NavButton("↓", "Download Model")

        self._nav_chats.clicked.connect(lambda: self._switch_page(0))
        self._nav_projects.clicked.connect(lambda: self._switch_page(1))
        self._nav_settings.clicked.connect(lambda: self._switch_page(2))
        self._nav_download.clicked.connect(lambda: self._switch_page(3))

        rail_layout.addWidget(self._nav_chats)
        rail_layout.addWidget(self._nav_projects)
        rail_layout.addStretch()
        rail_layout.addWidget(self._nav_download)
        rail_layout.addWidget(self._nav_settings)

        root.addWidget(rail)

        # ── Right panel (stacked) ──
        self._pages = QStackedWidget()
        self._pages.setStyleSheet("background: #0a0a0c;")
        self._build_chat_page()
        self._build_project_page()
        self._build_settings_page()
        self._build_download_page()
        root.addWidget(self._pages, 1)

    # ── Page 0: Chats ──

    def _build_chat_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 10, 8, 8)
        layout.setSpacing(4)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("Chats")
        title.setStyleSheet("font-size: 14px; font-weight: 600; padding: 2px 4px;")
        hdr.addWidget(title)
        hdr.addStretch()
        btn_new = QPushButton("+")
        btn_new.setFixedSize(26, 26)
        btn_new.setToolTip("New Chat  (Ctrl+N)")
        btn_new.setStyleSheet("""
            QPushButton{font-size:16px;font-weight:700;border-radius:6px;
            background:#2563eb;color:white;border:none}
            QPushButton:hover{background:#3b82f6}
        """)
        btn_new.setCursor(Qt.PointingHandCursor)
        btn_new.clicked.connect(self.new_chat_requested)
        hdr.addWidget(btn_new)
        layout.addLayout(hdr)

        # Project filter
        self.project_filter = QComboBox()
        self.project_filter.setFixedHeight(28)
        self.project_filter.setStyleSheet(
            "font-size: 11px; border-radius: 4px; padding: 2px 8px; "
            "background: #111113; border: 1px solid #1f1f23;"
        )
        self.project_filter.addItem("All Conversations", "")
        self.project_filter.currentIndexChanged.connect(self._on_project_filter)
        layout.addWidget(self.project_filter)

        # Search
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search…")
        self.search_input.setFixedHeight(28)
        self.search_input.setStyleSheet(
            "border-radius: 6px; padding: 4px 10px; font-size: 12px; "
            "background: #111113; border: 1px solid #1f1f23;"
        )
        self.search_input.textChanged.connect(self._filter_conversations)
        layout.addWidget(self.search_input)

        layout.addSpacing(2)

        # Conversation list
        self.conv_list = QListWidget()
        self.conv_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.conv_list.customContextMenuRequested.connect(self._conv_context_menu)
        self.conv_list.itemClicked.connect(self._on_conv_clicked)
        layout.addWidget(self.conv_list, 1)

        # Branch section
        self.branch_section = QWidget()
        bl = QVBoxLayout(self.branch_section)
        bl.setContentsMargins(0, 4, 0, 0)
        bl.setSpacing(2)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color: #1f1f23;")
        bl.addWidget(sep)

        bh = QHBoxLayout()
        blbl = QLabel("BRANCHES")
        blbl.setStyleSheet("font-size: 10px; color: #52525b; font-weight: 600;")
        bh.addWidget(blbl)
        bh.addStretch()
        self.btn_new_branch = QPushButton("+")
        self.btn_new_branch.setFixedSize(20, 20)
        self.btn_new_branch.setStyleSheet("font-size:14px;border:none;background:transparent;color:#52525b")
        self.btn_new_branch.setCursor(Qt.PointingHandCursor)
        self.btn_new_branch.clicked.connect(self.branch_create_requested)
        bh.addWidget(self.btn_new_branch)
        bl.addLayout(bh)

        self.branch_list = QListWidget()
        self.branch_list.setMaximumHeight(110)
        self.branch_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.branch_list.customContextMenuRequested.connect(self._branch_context_menu)
        self.branch_list.itemClicked.connect(self._on_branch_clicked)
        bl.addWidget(self.branch_list)

        self.branch_section.setVisible(False)
        layout.addWidget(self.branch_section)

        # Model status
        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        sep2.setStyleSheet("color: #1f1f23;")
        layout.addWidget(sep2)

        self.model_label = QLabel("No model")
        self.model_label.setStyleSheet("font-size: 11px; color: #52525b; padding: 4px 4px 0;")
        self.model_label.setWordWrap(True)
        layout.addWidget(self.model_label)

        self._pages.addWidget(page)

    # ── Page 1: Projects ──

    def _build_project_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 10, 8, 8)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        title = QLabel("Projects")
        title.setStyleSheet("font-size: 14px; font-weight: 600; padding: 2px 4px;")
        hdr.addWidget(title)
        hdr.addStretch()
        self.btn_new_project = QPushButton("+")
        self.btn_new_project.setFixedSize(26, 26)
        self.btn_new_project.setToolTip("New Project")
        self.btn_new_project.setStyleSheet("""
            QPushButton{font-size:16px;font-weight:700;border-radius:6px;
            background:#2563eb;color:white;border:none}
            QPushButton:hover{background:#3b82f6}
        """)
        self.btn_new_project.setCursor(Qt.PointingHandCursor)
        hdr.addWidget(self.btn_new_project)
        layout.addLayout(hdr)

        desc = QLabel("Projects group your chats with shared instructions, skills, and file context.")
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 12px; color: #71717a; padding: 0 4px;")
        layout.addWidget(desc)

        layout.addSpacing(4)

        self.project_list = QListWidget()
        self.project_list.setContextMenuPolicy(Qt.CustomContextMenu)
        layout.addWidget(self.project_list, 1)

        self._pages.addWidget(page)

    # ── Page 2: Settings (compact) ──

    def _build_settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 10, 8, 8)
        layout.setSpacing(6)

        title = QLabel("Settings")
        title.setStyleSheet("font-size: 14px; font-weight: 600; padding: 2px 4px;")
        layout.addWidget(title)

        # Quick links
        for label, tooltip, slot_name in [
            ("Model & Inference", "Load model, threads, GPU, memory mode", "model"),
            ("API Server", "OpenAI-compatible local API", "api"),
            ("MCP Servers", "Connect to MCP tools", "mcp"),
            ("Appearance", "Theme, accent color, font", "appearance"),
            ("System & Hardware", "Auto-configure, KV cache", "system"),
        ]:
            btn = QPushButton(f"  {label}")
            btn.setFixedHeight(36)
            btn.setStyleSheet("""
                QPushButton{text-align:left;padding-left:12px;border-radius:6px;
                background:transparent;color:#a1a1aa;font-size:13px;border:none}
                QPushButton:hover{background:#1a1a1f;color:#f4f4f5}
            """)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tooltip)
            btn.setProperty("settings_section", slot_name)
            btn.clicked.connect(lambda _, s=slot_name: self.settings_requested.emit())
            layout.addWidget(btn)

        layout.addStretch()

        # Update status (populated by MainWindow)
        self.update_banner = QWidget()
        ub = QVBoxLayout(self.update_banner)
        ub.setContentsMargins(8, 8, 8, 8)
        self.update_label = QLabel()
        self.update_label.setWordWrap(True)
        self.update_label.setStyleSheet("font-size: 12px; color: #60a5fa;")
        ub.addWidget(self.update_label)
        self.btn_update = QPushButton("Update Now")
        self.btn_update.setProperty("class", "primary")
        self.btn_update.setFixedHeight(32)
        self.btn_update.setCursor(Qt.PointingHandCursor)
        ub.addWidget(self.btn_update)
        self.update_progress = QLabel()
        self.update_progress.setStyleSheet("font-size: 11px; color: #71717a;")
        self.update_progress.setVisible(False)
        ub.addWidget(self.update_progress)
        self.update_banner.setVisible(False)
        layout.addWidget(self.update_banner)

        self._pages.addWidget(page)

    # ── Page 3: Download (placeholder, opens dialog) ──

    def _build_download_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 10, 8, 8)
        layout.setSpacing(6)

        title = QLabel("Models")
        title.setStyleSheet("font-size: 14px; font-weight: 600; padding: 2px 4px;")
        layout.addWidget(title)

        desc = QLabel("Download GGUF models from HuggingFace, import local files, or add a custom URL.")
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 12px; color: #71717a; padding: 0 4px;")
        layout.addWidget(desc)

        layout.addSpacing(8)

        btn_open = QPushButton("Open Model Manager")
        btn_open.setProperty("class", "primary")
        btn_open.setFixedHeight(36)
        btn_open.setCursor(Qt.PointingHandCursor)
        btn_open.clicked.connect(self.download_requested)
        layout.addWidget(btn_open)

        layout.addStretch()
        self._pages.addWidget(page)

    # ── Navigation ──

    def _switch_page(self, idx: int):
        nav_buttons = [self._nav_chats, self._nav_projects, self._nav_settings, self._nav_download]
        for i, btn in enumerate(nav_buttons):
            btn.setChecked(i == idx)
        self._pages.setCurrentIndex(idx)

    # ── Public API ──

    def set_model_label(self, text: str):
        self.model_label.setText(text)

    def focus_search(self):
        self._switch_page(0)
        self.search_input.setFocus()
        self.search_input.selectAll()

    def load_conversations(self, convs: list):
        self._conversations = convs
        self._render_conversations(convs)

    def set_projects(self, projects: list):
        """Update the project filter combo and project list."""
        self.project_filter.blockSignals(True)
        current_data = self.project_filter.currentData()
        self.project_filter.clear()
        self.project_filter.addItem("All Conversations", "")
        for p in projects:
            self.project_filter.addItem(f"📁 {p.name}", p.id)
        # Restore selection
        for i in range(self.project_filter.count()):
            if self.project_filter.itemData(i) == current_data:
                self.project_filter.setCurrentIndex(i)
                break
        self.project_filter.blockSignals(False)

        # Update project list page
        self.project_list.clear()
        for p in projects:
            item = QListWidgetItem(f"📁  {p.name}")
            item.setData(Qt.UserRole, p.id)
            item.setToolTip(
                f"{len(p.conversation_ids)} chats · "
                f"{len(p.skills)} skills · "
                f"{len(p.files)} files"
            )
            self.project_list.addItem(item)

    def show_update_available(self, name: str, notes: str):
        self.update_label.setText(f"Update available: {name}")
        self.update_banner.setVisible(True)

    def set_update_progress(self, text: str):
        self.update_progress.setText(text)
        self.update_progress.setVisible(True)

    def set_update_done(self, text: str = "Ready to restart"):
        self.btn_update.setText("Restart to Apply")
        self.update_progress.setText(text)

    def _render_conversations(self, convs: list):
        self.conv_list.clear()
        from collections import defaultdict
        groups: dict[str, list] = defaultdict(list)
        for c in convs:
            groups[c.get("folder", "")].append(c)

        def _add_convs(conv_list):
            for c in conv_list:
                title = c.get("title", "Chat")
                msgs = c.get("messages_by_branch", {}).get(c.get("current_branch", "main"), [])
                msg_count = len([m for m in msgs if m.get("role") in ("user", "assistant")])
                item = QListWidgetItem(title)
                item.setData(Qt.UserRole, c["id"])
                item.setToolTip(f"{msg_count} messages")
                self.conv_list.addItem(item)

        unfiled = groups.pop("", [])
        _add_convs(unfiled)

        for folder_name in sorted(groups.keys()):
            header = QListWidgetItem(f"📁  {folder_name}")
            header.setFlags(Qt.ItemIsEnabled)
            header.setForeground(QColor("#52525b"))
            font = header.font()
            font.setPointSize(10)
            font.setBold(True)
            header.setFont(font)
            self.conv_list.addItem(header)
            _add_convs(groups[folder_name])

    def _filter_conversations(self, query: str):
        q = query.lower().strip()
        if not q:
            self._render_conversations(self._conversations)
            return
        filtered = [c for c in self._conversations if q in c.get("title", "").lower()]
        content_matches = []
        for c in self._conversations:
            if c in filtered:
                continue
            for branch_msgs in c.get("messages_by_branch", {}).values():
                found = False
                for m in branch_msgs:
                    content = m.get("content", "")
                    if isinstance(content, str) and q in content.lower():
                        content_matches.append(c)
                        found = True
                        break
                if found:
                    break
        self._render_conversations(filtered + content_matches)

    def _on_project_filter(self, idx: int):
        pid = self.project_filter.itemData(idx) or ""
        self.project_changed.emit(pid)

    def select_conversation(self, conv_id: str):
        for i in range(self.conv_list.count()):
            item = self.conv_list.item(i)
            if item.data(Qt.UserRole) == conv_id:
                self.conv_list.setCurrentItem(item)
                break

    def _on_conv_clicked(self, item):
        self.conversation_selected.emit(item.data(Qt.UserRole))

    def _conv_context_menu(self, pos):
        item = self.conv_list.itemAt(pos)
        if not item:
            return
        conv_id = item.data(Qt.UserRole)
        if not conv_id:
            return  # folder header
        menu = QMenu(self)
        act_folder = QAction("Move to folder…", self)
        def _move_to_folder():
            name, ok = QInputDialog.getText(self, "Move to Folder", "Folder name (leave blank to remove):")
            if ok:
                self.folder_changed.emit(conv_id, name.strip())
        act_folder.triggered.connect(_move_to_folder)
        menu.addAction(act_folder)
        menu.addSeparator()
        act_del = QAction("Delete", self)
        act_del.triggered.connect(lambda: self.conversation_deleted.emit(conv_id))
        menu.addAction(act_del)
        menu.exec(self.conv_list.mapToGlobal(pos))

    def refresh_branches(self, conv: dict):
        if not conv:
            self.branch_section.setVisible(False)
            return
        branches = conv.get("branches", {})
        current = conv.get("current_branch", "main")
        if len(branches) <= 1:
            self.branch_section.setVisible(False)
            return
        self.branch_section.setVisible(True)
        self.branch_list.clear()
        for bid, bdata in branches.items():
            name = bdata.get("name", bid)
            prefix = "● " if bid == current else "  "
            item = QListWidgetItem(f"{prefix}{name}")
            item.setData(Qt.UserRole, bid)
            if bid == current:
                item.setForeground(QColor("#60a5fa"))
            self.branch_list.addItem(item)

    def _on_branch_clicked(self, item):
        self.branch_switch_requested.emit(item.data(Qt.UserRole))

    def _branch_context_menu(self, pos):
        item = self.branch_list.itemAt(pos)
        if not item:
            return
        bid = item.data(Qt.UserRole)
        if bid == "main":
            return
        menu = QMenu(self)
        act_merge = QAction("Merge into current", self)
        act_merge.triggered.connect(lambda: self.branch_merge_requested.emit(bid))
        menu.addAction(act_merge)
        act_del = QAction("Delete branch", self)
        act_del.triggered.connect(lambda: self.branch_delete_requested.emit(bid))
        menu.addAction(act_del)
        menu.exec(self.branch_list.mapToGlobal(pos))
