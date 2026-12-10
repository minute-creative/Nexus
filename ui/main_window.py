from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout,
    QStatusBar, QInputDialog, QMessageBox,
)
from PySide6.QtCore import Qt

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
        self._setup_ui()
        self._load_all_conversations()
        self._new_chat()

    def _apply_theme(self):
        accent = self._sm.get("appearance.accent", "#2563eb")
        self.setStyleSheet(stylesheet(accent))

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

    def _update_status(self):
        if self._mm.is_loaded():
            name = self._mm.model_name()
            self.status.showMessage(f"Model: {name}")
            self.sidebar.set_model_label(name)
        else:
            self.status.showMessage("No model loaded — click ↓ to download or ⚙ to load")
            self.sidebar.set_model_label("No model")

    def _load_all_conversations(self):
        convs = self._sm.load_conversations()
        self._all_convs = {c["id"]: c for c in convs}
        self.sidebar.load_conversations(convs)

    def _new_chat(self):
        if self._conv:
            self._save_current()
        conv = self._sm.new_conversation()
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
        # If a model was downloaded, offer to load it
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
        msg = f"MCP: {cfg['name']} {'connected' if ok else 'failed'}"
        self.status.showMessage(msg, 3000)
        self.chat.update_mcp_status(self._mcpm.server_status())

    def _mcp_disconnect(self, name: str):
        self._mcpm.disconnect_server(name)
        self.chat.update_mcp_status(self._mcpm.server_status())

    # Branch operations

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

    def _open_browser(self):
        if self._browser_window is None:
            self._browser_window = BrowserWindow(self._mm, self._sm, self)
            self._browser_window.snapshot_to_chat.connect(self._inject_browser_snapshot)
        self._browser_window.show()
        self._browser_window.raise_()

    def _inject_browser_snapshot(self, text: str):
        self.chat.input.setPlainText(f"[Browser snapshot]\n{text}")

    def _show_update_banner(self, name: str, url: str, notes: str):
        from PySide6.QtWidgets import QDesktopServices
        from PySide6.QtCore import QUrl
        reply = QMessageBox.information(
            self,
            "Update Available",
            f"New version: {name}\n\n{notes}\n\nOpen download page?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl(url))

    def closeEvent(self, event):
        self._save_current()
        self._mcpm.disconnect_all()
        super().closeEvent(event)
