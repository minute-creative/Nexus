"""Production sidebar — Icon+Text navigation, projects, conversations, branches."""
from collections import defaultdict

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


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


def _vector_icon(kind: str, color: str = "#a1a1aa", size: int = 16) -> QIcon:
    """Draw crisp resolution-independent monochrome icons for navigation and folders."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    s = float(size)
    if kind == "chats":
        path = QPainterPath()
        path.addRoundedRect(QRectF(2, 2.5, s - 4, s - 6.5), 3, 3)
        p.drawPath(path)
        p.drawLine(QPointF(5, s - 4), QPointF(4, s - 1.5))
        p.drawLine(QPointF(4, s - 1.5), QPointF(8, s - 4))
    elif kind == "projects":
        p.drawRoundedRect(QRectF(2, 4.5, s - 4, s - 7), 2, 2)
        p.drawLine(QPointF(2, 4.5), QPointF(4, 2.5))
        p.drawLine(QPointF(4, 2.5), QPointF(7.5, 2.5))
        p.drawLine(QPointF(7.5, 2.5), QPointF(9, 4.5))
    elif kind == "models":
        p.drawLine(QPointF(s / 2, 2.5), QPointF(s / 2, s - 5.5))
        p.drawLine(QPointF(s / 2 - 3.5, s - 8.5), QPointF(s / 2, s - 5))
        p.drawLine(QPointF(s / 2 + 3.5, s - 8.5), QPointF(s / 2, s - 5))
        p.drawLine(QPointF(3, s - 2.5), QPointF(s - 3, s - 2.5))
    elif kind == "settings":
        c = QPointF(s / 2, s / 2)
        p.drawEllipse(c, 2.4, 2.4)
        p.drawEllipse(c, 5.2, 5.2)
    elif kind == "branch":
        p.drawLine(QPointF(4.5, 3), QPointF(4.5, s - 3))
        p.drawLine(QPointF(4.5, 8.5), QPointF(s - 4.5, 5.5))
        p.drawEllipse(QPointF(4.5, 3.5), 1.6, 1.6)
        p.drawEllipse(QPointF(s - 4.5, 5.0), 1.6, 1.6)
    p.end()
    return QIcon(pix)


class _NavButton(QPushButton):
    """Icon + text navigation button for the sidebar."""

    def __init__(self, icon_kind: str, label: str, tooltip: str, parent=None):
        super().__init__(label, parent)
        self._icon_kind = icon_kind
        self._base_label = label
        self.setProperty("class", "nav-item")
        self.setIcon(_vector_icon(icon_kind, "#a1a1aa"))
        self.setIconSize(QSize(16, 16))
        self.setToolTip(tooltip)
        self.setAccessibleName(label)
        self.setCheckable(True)
        self.setFixedHeight(34)
        self.setCursor(Qt.PointingHandCursor)

        self._badge_lbl = QLabel(self)
        self._badge_lbl.setAlignment(Qt.AlignCenter)
        self._badge_lbl.setVisible(False)
        self._badge_lbl.setStyleSheet(
            "background:#ef4444;color:#ffffff;font-size:10px;font-weight:700;"
            "border-radius:8px;padding:0 4px;"
        )

    def set_icon_color(self, color: str):
        self.setIcon(_vector_icon(self._icon_kind, color))

    def set_badge_count(self, count: int):
        if count > 0:
            self._badge_lbl.setText(str(count if count < 100 else "99+"))
            self._badge_lbl.adjustSize()
            w = max(16, self._badge_lbl.width() + 2)
            self._badge_lbl.setFixedSize(w, 16)
            self._badge_lbl.move(max(0, self.width() - w - 4), 3)
            self._badge_lbl.setVisible(True)
        else:
            self._badge_lbl.setVisible(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._badge_lbl.isVisible():
            w = self._badge_lbl.width()
            self._badge_lbl.move(max(0, self.width() - w - 4), 3)


class Sidebar(QWidget):
    new_chat_requested = Signal()
    conversation_selected = Signal(str)
    conversation_deleted = Signal(str)
    folder_changed = Signal(str, str)          # conv_id, folder_name
    settings_requested = Signal()
    settings_section_requested = Signal(str)   # section key (model, api, mcp, appearance, hardware)
    download_requested = Signal()
    branch_create_requested = Signal()
    branch_switch_requested = Signal(str)
    branch_merge_requested = Signal(str)
    branch_delete_requested = Signal(str)
    project_changed = Signal(str)              # project_id or "" for all
    project_settings_requested = Signal(str)   # project_id

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(268)
        self._conversations = []
        self._simple_mode = True
        self._setup_ui()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Icon + Text primary navigation header
        nav_box = QWidget()
        nav_box.setProperty("class", "rail")
        nav_outer = QVBoxLayout(nav_box)
        nav_outer.setContentsMargins(10, 10, 10, 8)
        nav_outer.setSpacing(8)

        # MiniKeep.ai Brand Row
        from ui.app_icon import create_pixmap
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(2, 0, 2, 2)
        brand_row.setSpacing(8)
        brand_logo = QLabel()
        brand_logo.setPixmap(create_pixmap(24))
        brand_logo.setFixedSize(24, 24)
        brand_row.addWidget(brand_logo)
        brand_name = QLabel("MiniKeep<span style='color:#8B5CF6;'>.ai</span>")
        brand_name.setTextFormat(Qt.RichText)
        brand_name.setStyleSheet("font-size: 15px; font-weight: 700; letter-spacing: -0.03em; background: transparent;")
        brand_row.addWidget(brand_name)
        brand_row.addStretch()
        nav_outer.addLayout(brand_row)

        self._btn_new_chat = QPushButton("+ New Chat")
        self._btn_new_chat.setProperty("class", "primary")
        self._btn_new_chat.setFixedHeight(34)
        self._btn_new_chat.setToolTip("Start a new conversation (Ctrl+N)")
        self._btn_new_chat.setAccessibleName("Start a new conversation")
        self._btn_new_chat.setCursor(Qt.PointingHandCursor)
        self._btn_new_chat.clicked.connect(self.new_chat_requested)
        nav_outer.addWidget(self._btn_new_chat)

        nav_grid = QGridLayout()
        nav_grid.setContentsMargins(0, 0, 0, 0)
        nav_grid.setHorizontalSpacing(6)
        nav_grid.setVerticalSpacing(6)

        self._nav_chats = _NavButton("chats", "Chats", "View conversation history")
        self._nav_chats.setChecked(True)
        self._nav_projects = _NavButton("projects", "Projects", "Shared folders, skills & files")
        self._nav_download = _NavButton("models", "Models", "Get & manage AI models")
        self._nav_settings = _NavButton("settings", "Settings", "Preferences & PC speed")

        self._nav_chats.clicked.connect(lambda: self._switch_page(0))
        self._nav_projects.clicked.connect(lambda: self._switch_page(1))
        self._nav_settings.clicked.connect(lambda: self._switch_page(2))
        self._nav_download.clicked.connect(lambda: self._switch_page(3))

        nav_grid.addWidget(self._nav_chats, 0, 0)
        nav_grid.addWidget(self._nav_projects, 0, 1)
        nav_grid.addWidget(self._nav_download, 1, 0)
        nav_grid.addWidget(self._nav_settings, 1, 1)
        nav_outer.addLayout(nav_grid)

        root.addWidget(nav_box)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        root.addWidget(sep)

        # Stacked content area
        self._pages = QStackedWidget()
        self._pages.setProperty("class", "sidebar-panel")
        self._build_chat_page()
        self._build_project_page()
        self._build_settings_page()
        self._build_download_page()
        root.addWidget(self._pages, 1)

    # ── Page 0: Chats ──

    def _build_chat_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        title = QLabel("Conversations")
        title.setProperty("class", "subheading")
        hdr.addWidget(title)
        hdr.addStretch()
        layout.addLayout(hdr)

        self.project_filter = QComboBox()
        self.project_filter.setFixedHeight(30)
        self.project_filter.setAccessibleName("Filter conversations by project")
        self.project_filter.addItem("All Conversations", "")
        self.project_filter.currentIndexChanged.connect(self._on_project_filter)
        layout.addWidget(self.project_filter)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search conversations...")
        self.search_input.setAccessibleName("Search conversations")
        self.search_input.setFixedHeight(30)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._filter_conversations)
        layout.addWidget(self.search_input)

        self._empty_convs_label = QLabel("No chats yet.\nClick + New Chat above to start.")
        self._empty_convs_label.setProperty("class", "muted")
        self._empty_convs_label.setAlignment(Qt.AlignCenter)
        self._empty_convs_label.setWordWrap(True)
        self._empty_convs_label.setVisible(False)
        layout.addWidget(self._empty_convs_label)

        self.conv_list = QListWidget()
        self.conv_list.setAccessibleName("Conversations list")
        self.conv_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.conv_list.customContextMenuRequested.connect(self._conv_context_menu)
        self.conv_list.itemClicked.connect(self._on_conv_clicked)
        layout.addWidget(self.conv_list, 1)

        # Branch / Drafts section (hidden until conversation has branches)
        self.branch_section = QWidget()
        bl = QVBoxLayout(self.branch_section)
        bl.setContentsMargins(0, 6, 0, 0)
        bl.setSpacing(4)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        bl.addWidget(sep)

        bh = QHBoxLayout()
        self._branch_heading = QLabel("DRAFTS")
        self._branch_heading.setProperty("class", "section-title")
        bh.addWidget(self._branch_heading)
        bh.addStretch()
        self.btn_new_branch = QPushButton("+")
        self.btn_new_branch.setProperty("class", "icon-btn")
        self.btn_new_branch.setFixedSize(22, 22)
        self.btn_new_branch.setToolTip("Fork into a new branch")
        self.btn_new_branch.setAccessibleName("New conversation branch")
        self.btn_new_branch.setCursor(Qt.PointingHandCursor)
        self.btn_new_branch.clicked.connect(self.branch_create_requested)
        bh.addWidget(self.btn_new_branch)
        bl.addLayout(bh)

        self.branch_list = QListWidget()
        self.branch_list.setAccessibleName("Conversation branches")
        self.branch_list.setMaximumHeight(110)
        self.branch_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.branch_list.customContextMenuRequested.connect(self._branch_context_menu)
        self.branch_list.itemClicked.connect(self._on_branch_clicked)
        bl.addWidget(self.branch_list)

        self.branch_section.setVisible(False)
        layout.addWidget(self.branch_section)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        layout.addWidget(sep2)

        self.model_label = QLabel("No model loaded")
        self.model_label.setProperty("class", "muted")
        self.model_label.setWordWrap(True)
        layout.addWidget(self.model_label)

        self._pages.addWidget(page)

    # ── Page 1: Projects ──

    def _build_project_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        hdr = QHBoxLayout()
        title = QLabel("Projects")
        title.setProperty("class", "subheading")
        hdr.addWidget(title)
        hdr.addStretch()
        self.btn_new_project = QPushButton("+ New")
        self.btn_new_project.setProperty("class", "primary")
        self.btn_new_project.setFixedHeight(28)
        self.btn_new_project.setToolTip("Create a project workspace")
        self.btn_new_project.setAccessibleName("Create new project")
        self.btn_new_project.setCursor(Qt.PointingHandCursor)
        hdr.addWidget(self.btn_new_project)
        layout.addLayout(hdr)

        desc = QLabel("Group chats with shared instructions and reference files.")
        desc.setWordWrap(True)
        desc.setProperty("class", "muted")
        layout.addWidget(desc)

        self.project_list = QListWidget()
        self.project_list.setAccessibleName("Projects list")
        self.project_list.setContextMenuPolicy(Qt.CustomContextMenu)
        layout.addWidget(self.project_list, 1)

        self._pages.addWidget(page)

    # ── Page 2: Settings quick-jump ──

    def _build_settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        title = QLabel("Settings")
        title.setProperty("class", "subheading")
        layout.addWidget(title)

        links = [
            ("AI Model & Speed", "Pick a model, speed mode, and GPU usage", "Model"),
            ("Memory", "Review and manage saved user memories", "Memory"),
            ("Appearance", "Light/dark theme, accent color, font size", "Appearance"),
            ("Hardware & Auto-Tune", "Detect GPU/RAM and optimize settings", "Hardware"),
            ("Document Library", "Manage local folders for file answers", "Files"),
            ("Tools & Connectors (MCP)", "Connect local tools and folders", "MCP"),
            ("API Server", "OpenAI-compatible local server", "API Server"),
        ]
        self._settings_link_btns: dict[str, QPushButton] = {}
        for label, tooltip, section in links:
            btn = QPushButton(label)
            btn.setProperty("class", "nav-item")
            btn.setFixedHeight(34)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tooltip)
            btn.setAccessibleName(f"Open {label} settings")
            btn.setProperty("settings_section", section)
            btn.clicked.connect(lambda _, s=section: self._emit_settings_section(s))
            self._settings_link_btns[section.lower()] = btn
            layout.addWidget(btn)

        open_all = QPushButton("Open All Settings...")
        open_all.setProperty("class", "primary")
        open_all.setFixedHeight(34)
        open_all.setCursor(Qt.PointingHandCursor)
        open_all.setAccessibleName("Open full settings dialog")
        open_all.clicked.connect(self.settings_requested.emit)
        layout.addSpacing(4)
        layout.addWidget(open_all)

        layout.addStretch()

        self.update_banner = QFrame()
        self.update_banner.setProperty("class", "banner-info")
        ub = QVBoxLayout(self.update_banner)
        ub.setContentsMargins(10, 10, 10, 10)
        ub.setSpacing(6)
        self.update_label = QLabel()
        self.update_label.setWordWrap(True)
        self.update_label.setProperty("class", "status-info")
        ub.addWidget(self.update_label)
        self.btn_update = QPushButton("Update Now")
        self.btn_update.setProperty("class", "primary")
        self.btn_update.setFixedHeight(32)
        self.btn_update.setCursor(Qt.PointingHandCursor)
        ub.addWidget(self.btn_update)
        self.update_progress = QLabel()
        self.update_progress.setProperty("class", "muted")
        self.update_progress.setVisible(False)
        ub.addWidget(self.update_progress)
        self.update_banner.setVisible(False)
        layout.addWidget(self.update_banner)

        self._pages.addWidget(page)

    def _emit_settings_section(self, section: str):
        self.settings_section_requested.emit(section)
        self.settings_requested.emit()

    # ── Page 3: Models ──

    def _build_download_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("AI Models")
        title.setProperty("class", "subheading")
        layout.addWidget(title)

        desc = QLabel(
            "Download local AI models to your PC or open an existing .gguf model file."
        )
        desc.setWordWrap(True)
        desc.setProperty("class", "muted")
        layout.addWidget(desc)

        btn_open = QPushButton("Open Model Manager")
        btn_open.setProperty("class", "primary")
        btn_open.setFixedHeight(36)
        btn_open.setAccessibleName("Open Model Manager dialog")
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

    def set_simple_mode(self, simple: bool):
        self._simple_mode = simple
        self._branch_heading.setText("DRAFTS" if simple else "BRANCHES")

    def set_badge(self, key: str, count: int):
        """Show a compact pending count badge on a named sidebar destination."""
        k = key.lower()
        if k == "memory":
            self._nav_settings.set_badge_count(count)
            mem_btn = self._settings_link_btns.get("memory")
            if mem_btn is not None:
                mem_btn.setText(f"Memory ({count} pending)" if count > 0 else "Memory")

    def set_model_label(self, text: str):
        self.model_label.setText(text)

    def focus_search(self):
        self._switch_page(0)
        self.search_input.setFocus()
        self.search_input.selectAll()

    def load_conversations(self, convs: list):
        self._conversations = convs
        self._render_conversations(convs)

    def render_conversations(self, convs: list, current: dict | None = None):
        """Compatibility alias for callers passing filtered lists + optional selection."""
        self.load_conversations(convs)
        if current and "id" in current:
            self.select_conversation(current["id"])

    def set_projects(self, projects: list):
        """Update the project filter combo and project list."""
        folder_icon = _vector_icon("projects", "#a1a1aa")
        self.project_filter.blockSignals(True)
        current_data = self.project_filter.currentData()
        self.project_filter.clear()
        self.project_filter.addItem("All Conversations", "")
        for p in projects:
            self.project_filter.addItem(folder_icon, p.name, p.id)
        for i in range(self.project_filter.count()):
            if self.project_filter.itemData(i) == current_data:
                self.project_filter.setCurrentIndex(i)
                break
        self.project_filter.blockSignals(False)

        self.project_list.clear()
        for p in projects:
            item = QListWidgetItem(folder_icon, p.name)
            item.setData(Qt.UserRole, p.id)
            item.setToolTip(
                f"{len(p.conversation_ids)} chats, "
                f"{len(p.skills)} skills, "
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
        self._empty_convs_label.setVisible(len(convs) == 0)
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

        folder_icon = _vector_icon("projects", "#8e8e9a")
        for folder_name in sorted(groups.keys()):
            header = QListWidgetItem(folder_icon, folder_name)
            header.setFlags(Qt.ItemIsEnabled)
            font = header.font()
            font.setPointSize(9)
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
        cid = item.data(Qt.UserRole)
        if cid:
            self.conversation_selected.emit(cid)

    def _conv_context_menu(self, pos):
        item = self.conv_list.itemAt(pos)
        if not item:
            return
        conv_id = item.data(Qt.UserRole)
        if not conv_id:
            return
        menu = QMenu(self)
        act_folder = QAction("Move to folder...", self)

        def _move_to_folder():
            name, ok = QInputDialog.getText(
                self, "Move to Folder", "Folder name (leave blank to remove):"
            )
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
        active_dot = _dot_icon("#60a5fa", 8)
        idle_dot = _dot_icon("#52525b", 6)
        for bid, bdata in branches.items():
            name = bdata.get("name", bid)
            item = QListWidgetItem(active_dot if bid == current else idle_dot, name)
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
