from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QMenu, QFrame, QLineEdit,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction


class Sidebar(QWidget):
    new_chat_requested = Signal()
    conversation_selected = Signal(str)
    conversation_deleted = Signal(str)
    settings_requested = Signal()
    download_requested = Signal()
    branch_create_requested = Signal()
    branch_switch_requested = Signal(str)
    branch_merge_requested = Signal(str)
    branch_delete_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(240)
        self._conversations = []
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(4)

        # Logo
        logo = QLabel("⬡ Nexus")
        logo.setStyleSheet("font-size: 18px; font-weight: 700; padding: 4px 8px 12px 8px; color: #f4f4f5;")
        layout.addWidget(logo)

        # New chat
        self.btn_new = QPushButton("+ New Chat")
        self.btn_new.setProperty("class", "primary")
        self.btn_new.setFixedHeight(36)
        self.btn_new.clicked.connect(self.new_chat_requested)
        layout.addWidget(self.btn_new)

        layout.addSpacing(6)

        # Search bar
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search chats…")
        self.search_input.setFixedHeight(30)
        self.search_input.setStyleSheet(
            "border-radius: 6px; padding: 4px 10px; font-size: 12px; background: #18181b; border: 1px solid #27272a;"
        )
        self.search_input.textChanged.connect(self._filter_conversations)
        layout.addWidget(self.search_input)

        layout.addSpacing(4)

        lbl = QLabel("CHATS")
        lbl.setStyleSheet("font-size: 10px; color: #52525b; font-weight: 600; padding: 0 4px;")
        layout.addWidget(lbl)

        # Conversation list
        self.conv_list = QListWidget()
        self.conv_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.conv_list.customContextMenuRequested.connect(self._conv_context_menu)
        self.conv_list.itemClicked.connect(self._on_conv_clicked)
        layout.addWidget(self.conv_list, 1)

        # Branch section
        self.branch_section = QWidget()
        branch_layout = QVBoxLayout(self.branch_section)
        branch_layout.setContentsMargins(0, 0, 0, 0)
        branch_layout.setSpacing(2)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color: #27272a;")
        branch_layout.addWidget(sep)

        branch_header = QHBoxLayout()
        blbl = QLabel("BRANCHES")
        blbl.setStyleSheet("font-size: 10px; color: #52525b; font-weight: 600;")
        branch_header.addWidget(blbl)
        branch_header.addStretch()
        self.btn_new_branch = QPushButton("+")
        self.btn_new_branch.setFixedSize(22, 22)
        self.btn_new_branch.setToolTip("Create branch")
        self.btn_new_branch.clicked.connect(self.branch_create_requested)
        branch_header.addWidget(self.btn_new_branch)
        branch_layout.addLayout(branch_header)

        self.branch_list = QListWidget()
        self.branch_list.setMaximumHeight(120)
        self.branch_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.branch_list.customContextMenuRequested.connect(self._branch_context_menu)
        self.branch_list.itemClicked.connect(self._on_branch_clicked)
        branch_layout.addWidget(self.branch_list)

        self.branch_section.setVisible(False)
        layout.addWidget(self.branch_section)

        # Bottom row
        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        sep2.setStyleSheet("color: #27272a;")
        layout.addWidget(sep2)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 4, 0, 0)
        bottom.setSpacing(4)

        self.model_label = QLabel("No model")
        self.model_label.setStyleSheet("font-size: 11px; color: #52525b;")
        self.model_label.setWordWrap(True)
        bottom.addWidget(self.model_label, 1)

        self.btn_download = QPushButton("↓")
        self.btn_download.setFixedSize(28, 28)
        self.btn_download.setToolTip("Download model")
        self.btn_download.clicked.connect(self.download_requested)
        bottom.addWidget(self.btn_download)

        self.btn_settings = QPushButton("⚙")
        self.btn_settings.setFixedSize(28, 28)
        self.btn_settings.setToolTip("Settings")
        self.btn_settings.clicked.connect(self.settings_requested)
        bottom.addWidget(self.btn_settings)

        layout.addLayout(bottom)

    def set_model_label(self, text: str):
        self.model_label.setText(text)

    def focus_search(self):
        self.search_input.setFocus()
        self.search_input.selectAll()

    def load_conversations(self, convs: list):
        self._conversations = convs
        self._render_conversations(convs)

    def _render_conversations(self, convs: list):
        self.conv_list.clear()
        for c in convs:
            item = QListWidgetItem(c.get("title", "Chat"))
            item.setData(Qt.UserRole, c["id"])
            self.conv_list.addItem(item)

    def _filter_conversations(self, query: str):
        q = query.lower().strip()
        if not q:
            self._render_conversations(self._conversations)
            return
        filtered = [c for c in self._conversations if q in c.get("title", "").lower()]
        # Also search message content
        content_matches = []
        for c in self._conversations:
            if c in filtered:
                continue
            msgs = c.get("messages", [])
            for m in msgs:
                if q in m.get("content", "").lower():
                    content_matches.append(c)
                    break
        self._render_conversations(filtered + content_matches)

    def select_conversation(self, conv_id: str):
        for i in range(self.conv_list.count()):
            item = self.conv_list.item(i)
            if item.data(Qt.UserRole) == conv_id:
                self.conv_list.setCurrentItem(item)
                break

    def update_conversation_title(self, conv_id: str, title: str):
        for i in range(self.conv_list.count()):
            item = self.conv_list.item(i)
            if item.data(Qt.UserRole) == conv_id:
                item.setText(title)
                break

    def _on_conv_clicked(self, item):
        conv_id = item.data(Qt.UserRole)
        self.conversation_selected.emit(conv_id)

    def _conv_context_menu(self, pos):
        item = self.conv_list.itemAt(pos)
        if not item:
            return
        conv_id = item.data(Qt.UserRole)
        menu = QMenu(self)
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
            label = f"{'▶ ' if bid == current else ''}{name}"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, bid)
            self.branch_list.addItem(item)

    def _on_branch_clicked(self, item):
        bid = item.data(Qt.UserRole)
        self.branch_switch_requested.emit(bid)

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
