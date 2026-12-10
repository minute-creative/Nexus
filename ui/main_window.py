from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout,
    QStatusBar, QInputDialog, QMessageBox, QFileDialog,
    QMenuBar, QMenu, QComboBox, QLabel, QHBoxLayout,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QAction

from ui.sidebar import Sidebar
from ui.chat_widget import ChatWidget
from ui.settings_dialog import SettingsDialog
from ui.browser_window import BrowserWindow
from ui.download_dialog import DownloadDialog
from ui.theme import stylesheet


class MainWindow(QMainWindow):
    def __init__(self, model_manager, settings_manager, context_manager, mcp_manager):
        super().__init__()
        self._mm = model_manager
        self._sm = settings_manager
        self._cm = context_manager
        self._mcpm = mcp_manager
        self._conv = None
        self._browser_window = None
        self._all_convs = {}

        self.setWindowTitle("Nexus")
        self.setMinimumSize(1000, 680)
        self._apply_theme()
        self._build_menu()
        self._setup_ui()
        self._setup_shortcuts()
        self._load_all_conversations()
        self._new_chat()

    # ── Theme ─────────────────────────────────────────────────────────────────

    def _apply_theme(self):
        accent = self._sm.get("appearance.accent", "#2563eb")
        self.setStyleSheet(stylesheet(accent))

    # ── Menu bar ──────────────────────────────────────────────────────────────

    def _build_menu(self):
        mb = self.menuBar()
        mb.setStyleSheet("background:#0d0d0f;border:none")

        # File
        file_menu = mb.addMenu("File")
        a_new = QAction("New Chat", self)
        a_new.setShortcut(QKeySequence("Ctrl+N"))
        a_new.triggered.connect(self._new_chat)
        file_menu.addAction(a_new)

        file_menu.addSeparator()

        a_import = QAction("Import Conversation…", self)
        a_import.triggered.connect(self._import_conversation)
        file_menu.addAction(a_import)

        a_export = QAction("Export Conversation…", self)
        a_export.setShortcut(QKeySequence("Ctrl+E"))
        a_export.triggered.connect(lambda: self.chat._export_conversation())
        file_menu.addAction(a_export)

        file_menu.addSeparator()

        a_settings = QAction("Settings", self)
        a_settings.setShortcut(QKeySequence("Ctrl+,"))
        a_settings.triggered.connect(self._open_settings)
        file_menu.addAction(a_settings)

        # Edit
        edit_menu = mb.addMenu("Edit")
        a_search = QAction("Search Conversations", self)
        a_search.setShortcut(QKeySequence("Ctrl+F"))
        a_search.triggered.connect(lambda: self.sidebar.focus_search())
        edit_menu.addAction(a_search)

        a_prompts = QAction("Prompt Library…", self)
        a_prompts.setShortcut(QKeySequence("Ctrl+P"))
        a_prompts.triggered.connect(self._open_prompt_library)
        edit_menu.addAction(a_prompts)

        # Branches
        branch_menu = mb.addMenu("Branch")
        a_new_branch = QAction("New Branch…", self)
        a_new_branch.setShortcut(QKeySequence("Ctrl+B"))
        a_new_branch.triggered.connect(self._create_branch)
        branch_menu.addAction(a_new_branch)

        # Workspaces
        ws_menu = mb.addMenu("Workspace")
        a_new_ws = QAction("New Workspace…", self)
        a_new_ws.triggered.connect(self._new_workspace)
        ws_menu.addAction(a_new_ws)

        a_add_to_ws = QAction("Add Chat to Workspace…", self)
        a_add_to_ws.triggered.connect(self._add_to_workspace)
        ws_menu.addAction(a_add_to_ws)

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar()
        layout.addWidget(self.sidebar)

        self.chat = ChatWidget(self._mm, self._cm, self._sm, self._mcpm)
        layout.addWidget(self.chat, 1)

        self.status = QStatusBar()
        self.setStatusBar(self.status)

        # Model quick-switcher in status bar
        self._model_combo = QComboBox()
        self._model_combo.setFixedWidth(200)
        self._model_combo.setToolTip("Quick-switch model")
        self._model_combo.setStyleSheet("font-size:11px")
        self._model_combo.currentTextChanged.connect(self._quick_switch_model)
        self.status.addPermanentWidget(self._model_combo)
        self._refresh_model_combo()

        self._update_status()

        self.sidebar.new_chat_requested.connect(self._new_chat)
        self.sidebar.conversation_selected.connect(self._load_conversation)
        self.sidebar.conversation_deleted.connect(self._delete_conversation)
        self.sidebar.settings_requested.connect(self._open_settings)
        self.sidebar.download_requested.connect(self._open_download)
        self.sidebar.branch_create_requested.connect(self._create_branch)
        self.sidebar.branch_switch_requested.connect(self._switch_branch)
        self.sidebar.branch_merge_requested.connect(self._merge_branch)
        self.sidebar.branch_delete_requested.connect(self._delete_branch)

        self.chat.btn_browser.clicked.connect(self._open_browser)
        self.chat.title_changed.connect(self._on_title_changed)

    def _setup_shortcuts(self):
        from PySide6.QtGui import QShortcut
        # Ctrl+W closes/deletes current chat
        sc_del = QShortcut(QKeySequence("Ctrl+W"), self)
        sc_del.activated.connect(self._close_current_chat)
        # Ctrl+D downloads a model
        sc_dl = QShortcut(QKeySequence("Ctrl+D"), self)
        sc_dl.activated.connect(self._open_download)

    # ── Status / model combo ──────────────────────────────────────────────────

    def _update_status(self):
        if self._mm.is_loaded():
            name = self._mm.model_name()
            self.status.showMessage(f"Model: {name}")
            self.sidebar.set_model_label(name)
        else:
            self.status.showMessage("No model loaded — click ↓ to download or ⚙ to load")
            self.sidebar.set_model_label("No model")
        self._refresh_model_combo()

    def _refresh_model_combo(self):
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        import glob, os
        from pathlib import Path

        # Collect .gguf files from common locations
        candidates = []
        home = Path.home()
        for root in [home / ".nexus" / "models", home / "Models", Path(".")]:
            if root.is_dir():
                candidates.extend(root.glob("*.gguf"))
        # Also add currently loaded model
        cur_path = self._sm.get("model.path", "")
        if cur_path:
            p = Path(cur_path)
            if p not in candidates:
                candidates.insert(0, p)

        self._model_combo.addItem("— select model —")
        for p in candidates:
            self._model_combo.addItem(p.stem, str(p))

        if cur_path:
            idx = self._model_combo.findData(cur_path)
            if idx >= 0:
                self._model_combo.setCurrentIndex(idx)
        self._model_combo.blockSignals(False)

    def _quick_switch_model(self, text: str):
        if text == "— select model —":
            return
        idx = self._model_combo.currentIndex()
        path = self._model_combo.itemData(idx)
        if not path or path == self._sm.get("model.path", ""):
            return
        try:
            if self._mm.is_loaded():
                self._mm.unload()
            self._mm.load(
                path,
                n_ctx=self._sm.get("model.n_ctx", 8192),
                n_threads=self._sm.get("model.n_threads", 4),
                n_gpu_layers=self._sm.get("model.n_gpu_layers", 0),
                use_mmap=True,
                use_mlock=False,
            )
            self._sm.set("model.path", path)
            self._update_status()
            self.status.showMessage(f"Switched to {Path(path).stem}", 3000)
        except Exception as e:
            QMessageBox.warning(self, "Load Failed", str(e))

    # ── Conversations ─────────────────────────────────────────────────────────

    def _load_all_conversations(self):
        convs = self._sm.load_conversations()
        self._all_convs = {c["id"]: c for c in convs}
        self.sidebar.load_conversations(convs)

    def _new_chat(self):
        if self._conv:
            self._save_current()
        conv = self._sm.new_conversation()
        # Apply default system prompt
        default_sys = self._sm.get("default_system_prompt", "")
        if default_sys:
            conv["messages_by_branch"]["main"] = [{"role": "system", "content": default_sys}]
            conv["branches"]["main"]["messages"] = [{"role": "system", "content": default_sys}]
        self._conv = conv
        self._all_convs[conv["id"]] = conv
        self.chat.set_conversation(conv)
        convs = [conv] + [c for c in self._all_convs.values() if c["id"] != conv["id"]]
        self.sidebar.load_conversations(convs)
        self.sidebar.select_conversation(conv["id"])
        self.sidebar.refresh_branches(conv)

    def _save_current(self):
        if self._conv:
            self._sm.save_conversation(self._conv)

    def _load_conversation(self, conv_id: str):
        if self._conv and self._conv["id"] == conv_id:
            return
        if self._conv:
            self._save_current()
            self.chat.save_kv_before_switch()
        conv = self._all_convs.get(conv_id)
        if conv is None:
            return
        self._conv = conv
        self.chat.set_conversation(conv)
        self.sidebar.refresh_branches(conv)

    def _delete_conversation(self, conv_id: str):
        self._sm.delete_conversation(conv_id)
        self._all_convs.pop(conv_id, None)
        self.sidebar.load_conversations(list(self._all_convs.values()))
        if self._conv and self._conv["id"] == conv_id:
            self._conv = None
            self._new_chat()

    def _close_current_chat(self):
        if self._conv:
            self._delete_conversation(self._conv["id"])

    def _on_title_changed(self, title: str):
        self._save_current()
        # Refresh sidebar list
        self.sidebar.load_conversations(list(self._all_convs.values()))
        if self._conv:
            self.sidebar.select_conversation(self._conv["id"])

    # ── Import ────────────────────────────────────────────────────────────────

    def _import_conversation(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Conversation", "",
            "Supported files (*.json *.md);;JSON (*.json);;Markdown (*.md)"
        )
        if not path:
            return
        try:
            from backend.conversation_import import auto_import
            convs = auto_import(path)
            if not convs:
                QMessageBox.warning(self, "Import", "No conversations found in that file.")
                return
            for conv in convs:
                self._all_convs[conv["id"]] = conv
                self._sm.save_conversation(conv)
            self.sidebar.load_conversations(list(self._all_convs.values()))
            # Load the first imported conversation
            self._load_conversation(convs[0]["id"])
            self.status.showMessage(f"Imported {len(convs)} conversation(s)", 3000)
        except Exception as e:
            QMessageBox.warning(self, "Import Failed", str(e))

    # ── Prompt library ────────────────────────────────────────────────────────

    def _open_prompt_library(self):
        from ui.prompt_library import PromptLibraryDialog
        dlg = PromptLibraryDialog(self._sm, self)
        dlg.insert_requested.connect(self.chat.input.setPlainText)
        dlg.exec()

    # ── Workspaces ────────────────────────────────────────────────────────────

    def _new_workspace(self):
        name, ok = QInputDialog.getText(self, "New Workspace", "Workspace name:")
        if ok and name.strip():
            ws = self._sm.new_workspace(name.strip())
            self.status.showMessage(f"Workspace '{ws['name']}' created", 2000)

    def _add_to_workspace(self):
        if not self._conv:
            return
        workspaces = self._sm.get_workspaces()
        if not workspaces:
            QMessageBox.information(self, "Workspaces", "No workspaces yet. Create one first.")
            return
        names = [ws["name"] for ws in workspaces]
        name, ok = QInputDialog.getItem(self, "Add to Workspace", "Select workspace:", names, 0, False)
        if ok and name:
            ws = next((w for w in workspaces if w["name"] == name), None)
            if ws:
                self._sm.add_conversation_to_workspace(ws["id"], self._conv["id"])
                self.status.showMessage(f"Added to '{name}'", 2000)

    # ── Settings ──────────────────────────────────────────────────────────────

    def _open_settings(self):
        dlg = SettingsDialog(self._mm, self._sm, self._cm, self)
        dlg.accent_changed.connect(self._on_accent_changed)
        dlg.model_loaded.connect(self._update_status)
        dlg.model_unloaded.connect(self._update_status)
        dlg.api_server_toggled.connect(self._on_api_toggled)
        dlg.mcp_connect_requested.connect(self._mcp_connect)
        dlg.mcp_disconnect_requested.connect(self._mcp_disconnect)
        dlg.exec()

    def _open_download(self):
        dlg = DownloadDialog(self._sm, self)
        dlg.exec()
        new_path = self._sm.get("model.path", "")
        if new_path and not self._mm.is_loaded():
            reply = QMessageBox.question(
                self, "Load Model?",
                "Model downloaded. Load it now?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                try:
                    self._mm.load(
                        new_path,
                        n_ctx=self._sm.get("model.n_ctx", 8192),
                        n_threads=self._sm.get("model.n_threads", 4),
                        n_gpu_layers=self._sm.get("model.n_gpu_layers", 0),
                        use_mmap=True,
                        use_mlock=False,
                    )
                    self._update_status()
                    self._refresh_model_combo()
                except Exception as e:
                    QMessageBox.warning(self, "Load Failed", str(e))

    def _on_accent_changed(self, color: str):
        self.setStyleSheet(stylesheet(color))

    def _on_api_toggled(self, enabled: bool, port: int):
        from backend import api_server
        if enabled:
            api_server.run_in_thread(port)
            self.status.showMessage(f"API server restarted on port {port}", 3000)

    def _mcp_connect(self, cfg: dict):
        ok = self._mcpm.connect_server(cfg)
        self.status.showMessage(f"MCP: {cfg['name']} {'connected' if ok else 'failed'}", 3000)
        self.chat.update_mcp_status(self._mcpm.server_status())

    def _mcp_disconnect(self, name: str):
        self._mcpm.disconnect_server(name)
        self.chat.update_mcp_status(self._mcpm.server_status())

    # ── Branches ──────────────────────────────────────────────────────────────

    def _create_branch(self):
        if not self._conv:
            return
        name, ok = QInputDialog.getText(self, "New Branch", "Branch name:")
        if not ok or not name.strip():
            return
        messages = self._cm.get_branch_messages(self._conv)
        bid = self._cm.create_branch(self._conv, name.strip(), len(messages))
        self._cm.switch_branch(self._conv, bid)
        self._save_current()
        self.chat.set_conversation(self._conv)
        self.sidebar.refresh_branches(self._conv)
        self.status.showMessage(f"Branch '{name}' created", 2000)

    def _switch_branch(self, branch_id: str):
        if not self._conv:
            return
        self.chat.save_kv_before_switch()
        self._cm.switch_branch(self._conv, branch_id)
        self._save_current()
        self.chat.set_conversation(self._conv)
        self.sidebar.refresh_branches(self._conv)

    def _merge_branch(self, source_branch: str):
        if not self._conv:
            return
        if not self._mm.is_loaded():
            QMessageBox.warning(self, "No Model", "Load a model to merge branches.")
            return
        ok = self._cm.merge_branch(self._conv, source_branch, self._mm, self._sm.all())
        if ok:
            self._save_current()
            self.chat.set_conversation(self._conv)
            self.status.showMessage("Branch merged", 2000)

    def _delete_branch(self, branch_id: str):
        if not self._conv:
            return
        self._cm.delete_branch(self._conv, branch_id)
        self._save_current()
        self.chat.set_conversation(self._conv)
        self.sidebar.refresh_branches(self._conv)

    # ── Browser ───────────────────────────────────────────────────────────────

    def _open_browser(self):
        if self._browser_window is None:
            self._browser_window = BrowserWindow(self._mm, self._sm, self)
            self._browser_window.snapshot_to_chat.connect(self._inject_browser_snapshot)
        self._browser_window.show()
        self._browser_window.raise_()

    def _inject_browser_snapshot(self, text: str):
        self.chat.input.setPlainText(f"[Browser snapshot]\n{text}")

    # ── Update banner ─────────────────────────────────────────────────────────

    def _show_update_banner(self, name: str, url: str, notes: str):
        from PySide6.QtWidgets import QDesktopServices
        from PySide6.QtCore import QUrl
        reply = QMessageBox.information(
            self, "Update Available",
            f"New version: {name}\n\n{notes}\n\nOpen download page?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl(url))

    def closeEvent(self, event):
        self._save_current()
        self._mcpm.disconnect_all()
        super().closeEvent(event)
