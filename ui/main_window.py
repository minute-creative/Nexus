from pathlib import Path

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout,
    QStatusBar, QInputDialog, QMessageBox, QFileDialog,
    QMenu, QComboBox, QLabel,
)
from PySide6.QtCore import Qt, QTimer, QByteArray, Signal
from PySide6.QtGui import QKeySequence, QAction, QShortcut

from ui.sidebar import Sidebar
from ui.chat_widget import ChatWidget
from ui.settings_dialog import SettingsDialog
from ui.browser_window import BrowserWindow
from ui.download_dialog import DownloadDialog
from ui.project_panel import ProjectPanel
from ui.theme import app_stylesheet, get_system_theme
from backend.project_system import ProjectManager
from backend.auto_updater import UpdateDownloader, apply_update
from ui.first_run_wizard import FirstRunWizard
from ui.tray_icon import NexusTrayIcon
from ui.quick_bar import QuickBar
from backend.hotkey_manager import HotkeyManager
from backend.screen_capture import ScreenCapture
from backend.quick_actions import get_action, build_messages
from backend.memory_vault import MemoryVault
from backend.memory_extractor import MemoryExtractor
from backend.conversation_index import ConversationIndex
from backend.sync_manager import SyncManager
from backend.crash_reporter import has_crash_report, get_crash_report, clear_crash_report, install_hook
from backend.clipboard_monitor import ClipboardMonitor, PATTERN_LABELS, suggest_action
from backend.style_learner import StyleLearner
from backend.profile_manager import ProfileManager
from backend.windows_integration import (
    set_start_with_windows, is_start_with_windows,
    register_gguf_association, get_startup_model_path, was_launched_minimized,
)
from ui.crash_dialog import CrashDialog
from ui.profile_selector import ProfileSwitcher
from ui.memory_panel import MemoryPanel
from ui.sync_status_widget import SyncStatusWidget
from ui.command_palette import CommandPalette
from backend.document_indexer import DocumentIndexer
from backend.rag_engine import RAGEngine
from backend.agent_runner import AgentRunner
from backend.automation import AutomationManager
from backend.habit_tracker import HabitTracker
from backend.tts_engine import TTSEngine
from ui.compare_window import CompareWindow
from ui.codegen_panel import CodeGenPanel
from ui.canvas_panel import CanvasPanel
from backend.scheduler import TaskScheduler
from backend.vault_exporter import export_bundle, import_bundle, BUNDLE_EXTENSION
from ui.batch_panel import BatchPanel
from ui.scheduler_panel import SchedulerPanel
from ui.finetune_panel import FinetunePanel
from ui.model_marketplace import ModelMarketplace
from ui.branch_visualizer import BranchVisualizer
from ui.agent_panel import AgentPanel
from backend.function_registry import FunctionRegistry
from backend.team_config import TeamConfigManager
from backend import tool_executor
from backend.persona_engine import should_extract
from backend.active_window import ActiveWindowWatcher
from backend.audit_log import AuditLog
from backend.computer_use import ComputerUseRunner, ComputerUseWorker


class MainWindow(QMainWindow):
    memories_pending = Signal(int)

    def __init__(self, model_manager, settings_manager, context_manager, mcp_manager,
                 project_manager: ProjectManager):
        super().__init__()
        self._mm = model_manager
        self._sm = settings_manager
        self._cm = context_manager
        self._mcpm = mcp_manager
        self._pm = project_manager
        self._conv = None
        self._browser_window = None
        self._all_convs = {}
        self._current_project_id = ""
        self._update_info = None
        self._update_downloader = None
        self._downloaded_exe_path = None
        self._compare_window = None
        self._sidebar_mode = False
        self._normal_geometry = None
        self._web_ui_running = False
        self._active_window_watcher = None
        self._function_registry = FunctionRegistry(
            Path.home() / ".nexus" / "custom_tools.json"
        )
        self._team_config = TeamConfigManager(
            settings_manager,
            vault_path=Path.home() / ".nexus" / "vault",
        )
        self._audit_log = AuditLog(Path.home() / ".nexus" / "audit.jsonl")
        self._computer_use_worker = None

        self.setWindowTitle("MiniKeep.ai")
        self.setMinimumSize(760, 560)
        self.setAcceptDrops(True)
        self._apply_theme()
        self._build_menu()
        tool_executor.configure(self._sm)
        self._agent_runner = AgentRunner(self._mm, self._sm)
        self._auto_mgr = AutomationManager()
        self._setup_ui()
        self._restore_window_state()
        self._setup_shortcuts()
        self._load_all_conversations()
        self._refresh_projects()
        self._new_chat()

        self._tray = NexusTrayIcon(self)
        self._tray.show_requested.connect(self._show_from_tray)
        self._tray.quit_requested.connect(self._quit_app)
        self._tray.new_chat_requested.connect(self._tray_new_chat)
        self._tray.toggle_theme_requested.connect(self._toggle_theme)
        self._tray.show()

        if not self._sm.get("first_run_complete", False):
            QTimer.singleShot(200, self._show_first_run)

        QTimer.singleShot(5000, self._check_unused_models)

        self._quick_bar = QuickBar(None, settings_manager=self._sm)
        self._quick_bar.query_submitted.connect(self._on_quick_query)
        self._quick_bar.action_selected.connect(self._on_quick_action)

        self._hotkeys = HotkeyManager(self)
        self._hotkeys.quick_bar_triggered.connect(self._quick_bar.show_at_center)
        self._hotkeys.selection_triggered.connect(self._on_selection_hotkey)
        self._hotkeys.start()

        self._screen_capture = ScreenCapture()
        self._screen_capture.captured.connect(self._on_screen_captured)

        # Phase 3 — Memory + Sync
        self._memory_vault = MemoryVault()
        # Encrypt memories at rest with an OS-keychain key (zero-friction).
        # Only auto-enable when a real keychain exists — a key file beside the
        # data would give no disk-theft protection, so we leave plaintext then.
        try:
            if self._memory_vault.is_encrypted:
                self._memory_vault.auto_unlock()
            elif self._sm.get("memory.keychain_encryption", True):
                from backend import secure_key
                if secure_key.is_keychain_available():
                    self._memory_vault.use_os_keychain()
        except Exception:
            pass
        self._memory_extractor = MemoryExtractor()
        self._conv_index = ConversationIndex()
        self._sync_manager = SyncManager(self._sm, self)
        self._sync_manager.status_changed.connect(self._on_sync_status)
        self._sync_manager.status_changed.connect(self._sync_dot.set_status)
        self.chat.set_memory_vault(self._memory_vault)
        self.chat.conversation_finished.connect(self._on_conversation_finished)
        self.chat.conversation_changed.connect(self._save_chat)
        self.memories_pending.connect(lambda n: self.sidebar.set_badge("memory", n))
        self.chat.memories_pending.connect(self.memories_pending.emit)
        if hasattr(self._memory_vault, "pending_count"):
            self.sidebar.set_badge("memory", self._memory_vault.pending_count())

        # Profiles
        self._profile_mgr = ProfileManager()
        self._style_learner = StyleLearner()
        # Add profile switcher to status bar now that manager is ready
        self._profile_switcher = ProfileSwitcher(self._profile_mgr, parent=self)
        self._profile_switcher.profile_changed.connect(self._on_profile_changed)
        self.status.addPermanentWidget(self._profile_switcher)

        # Clipboard monitor (notification intelligence)
        self._clip_monitor = ClipboardMonitor(self)
        self._clip_monitor.interesting_content.connect(self._on_clipboard_interesting)
        if self._sm.get("clipboard_monitor_enabled", False):
            self._clip_monitor.start()

        # Windows integration
        install_hook()
        register_gguf_association()
        startup_model = get_startup_model_path()
        if startup_model:
            QTimer.singleShot(500, lambda: self._load_model_with_autotune(startup_model))
        if was_launched_minimized():
            QTimer.singleShot(100, self.hide)

        # Crash reporter: check on startup
        if has_crash_report():
            QTimer.singleShot(300, self._show_crash_dialog)

        # Phase 4 — Document RAG
        _store_dir = Path.home() / ".nexus" / "index"
        self._doc_indexer = DocumentIndexer(_store_dir)
        self._rag_engine = RAGEngine(self._doc_indexer)
        self.chat.set_rag_engine(self._rag_engine)

        # Phase 6 — Habit tracker + TTS
        self._habit_tracker = HabitTracker()
        self._tts = TTSEngine(self._sm, parent=self)
        self.chat.set_tts_engine(self._tts)
        QTimer.singleShot(1500, self._show_opening_prompt)

        # Scheduler
        self._task_scheduler = TaskScheduler(parent=self)
        self._task_scheduler.task_fired.connect(self._on_scheduled_task)
        self._task_scheduler.start()

    # ── First-run wizard ──────────────────────────────────────────────────────

    def _show_first_run(self):
        wizard = FirstRunWizard(self._sm, self)
        wizard.completed.connect(self._on_first_run_complete)
        wizard.exec()

    def _on_first_run_complete(self, model_path: str):
        if model_path:
            self._pending_welcome = True
            self._load_model_with_autotune(model_path)
        else:
            self._show_welcome_conversation()
        self._update_status()

    def _show_welcome_conversation(self):
        """Inject a welcome message from Nexus explaining what it can do."""
        self._new_chat()
        welcome = (
            "Hi! I'm MiniKeep.ai \u2014 your private, offline AI workstation.\n\n"
            "Everything runs locally on your device. No data leaves your machine, ever.\n\n"
            "Here's what I can do:\n"
            "\u2022 **Answer questions** \u2014 just type anything\n"
            "\u2022 **Alt+Space** \u2014 open me from anywhere on your desktop\n"
            "\u2022 **Drag a .gguf file** onto this window to load a different model\n"
            "\u2022 **Ctrl+Shift+S** \u2014 capture a screen region and ask about it\n"
            "\u2022 **Memory** \u2014 I'll remember things you tell me across conversations\n\n"
            "What would you like to explore first?"
        )
        if self._conv:
            from ui.chat_widget import MessageBubble
            bubble = MessageBubble("assistant", -1)
            bubble.set_full_text(welcome)
            self.chat._insert_bubble(bubble)
            self.chat._scroll_to_bottom()

    def _show_opening_prompt(self):
        """Show a contextual nudge from the habit tracker in the status bar."""
        prompt = self._habit_tracker.opening_prompt()
        if prompt and self._sm.get("habit_tracker.prompts_enabled", True):
            self.status.showMessage(prompt, 8000)

    # ── Theme ─────────────────────────────────────────────────────────────────

    def _apply_theme(self, _val=None):
        from PySide6.QtWidgets import QApplication

        accent = self._sm.get("appearance.accent", "#8B5CF6")
        theme = self._sm.get("appearance.theme", "dark")
        font_size = self._sm.get("appearance.font_size", 14)
        if not isinstance(font_size, int) or isinstance(font_size, bool):
            font_size = 14
        if theme == "system":
            theme = get_system_theme()
        qss = app_stylesheet(theme, accent, font_size)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qss)
        else:
            self.setStyleSheet(qss)

    def _toggle_theme(self):
        current = self._sm.get("appearance.theme", "dark")
        new_theme = "light" if current == "dark" else "dark"
        self._sm.set("appearance.theme", new_theme)
        self._apply_theme()

    def _apply_simple_mode(self, simple: bool):
        if hasattr(self, "sidebar"):
            self.sidebar.set_simple_mode(simple)
        if hasattr(self, "chat"):
            self.chat.set_simple_mode(simple)
        if hasattr(self, "_sync_dot"):
            self._sync_dot.setVisible(not simple)
        if hasattr(self, "_simple_mode_action"):
            self._simple_mode_action.setChecked(simple)

    def _on_profile_changed(self, profile_id: str):
        p = next((x for x in self._profile_mgr.all_profiles() if x.id == profile_id), None)
        if p:
            self._sm.set("persona.text", p.system_prompt)
            self.status.showMessage(f"Profile: {p.display_name()}", 2500)

    def _tray_new_chat(self):
        self._show_from_tray()
        self._new_chat()

    def _restore_window_state(self):
        geom = self._sm.get("window.geometry", "")
        if isinstance(geom, str) and geom:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geom.encode("ascii")))
            except Exception:
                pass
        state = self._sm.get("window.state", "")
        if isinstance(state, str) and state:
            try:
                self.restoreState(QByteArray.fromBase64(state.encode("ascii")))
            except Exception:
                pass

    def _save_window_state(self):
        try:
            self._sm.set("window.geometry", bytes(self.saveGeometry().toBase64()).decode("ascii"))
            self._sm.set("window.state", bytes(self.saveState().toBase64()).decode("ascii"))
        except Exception:
            pass

    # ── Search ────────────────────────────────────────────────────────────────

    def _open_search(self):
        from ui.search_dialog import SearchDialog
        dlg = SearchDialog(self._sm, self)
        dlg.conversation_selected.connect(self._on_search_result)
        dlg.show()

    def _on_search_result(self, conv_id: str):
        if conv_id in self._all_convs:
            self._load_conversation(conv_id)

    # ── Menu bar ──────────────────────────────────────────────────────────────

    def _build_menu(self):
        mb = self.menuBar()

        file_menu = mb.addMenu("File")
        self._add_action(file_menu, "New Chat", "Ctrl+N", self._new_chat)
        file_menu.addSeparator()
        self._add_action(file_menu, "Import Conversation…", "", self._import_conversation)
        self._add_action(file_menu, "Export Conversation…", "Ctrl+E",
                         lambda: self.chat._export_conversation())
        file_menu.addSeparator()
        self._add_action(file_menu, "Settings", "Ctrl+,", self._open_settings)
        file_menu.addSeparator()
        self._add_action(file_menu, "Export Vault Bundle…", "", self._export_vault_bundle)
        self._add_action(file_menu, "Import Vault Bundle…", "", self._import_vault_bundle)

        edit_menu = mb.addMenu("Edit")
        self._add_action(edit_menu, "Search Conversations", "Ctrl+K",
                         self._open_search)
        self._add_action(edit_menu, "Command Palette…", "Ctrl+/", self._open_command_palette)
        self._add_action(edit_menu, "Prompt Library…", "Ctrl+P", self._open_prompt_library)

        branch_menu = mb.addMenu("Branch")
        self._add_action(branch_menu, "New Branch…", "Ctrl+B", self._create_branch)

        project_menu = mb.addMenu("Project")
        self._add_action(project_menu, "New Project…", "", self._new_project)
        self._add_action(project_menu, "Project Settings…", "Ctrl+Shift+P", self._open_project_panel)
        project_menu.addSeparator()
        self._add_action(project_menu, "Add Chat to Project…", "", self._add_to_project)

        tools_menu = mb.addMenu("Tools")
        self._add_action(tools_menu, "Agent…", "Ctrl+Shift+A", self._open_agent_tab)
        self._add_action(tools_menu, "Agent Changes…", "", lambda: self._open_settings_tab("Agent Changes"))
        self._add_action(tools_menu, "Files & RAG…", "Ctrl+Shift+F", self._open_files_tab)
        self._add_action(tools_menu, "Memory Vault…", "Ctrl+Shift+M", self._open_memory_tab)
        self._add_action(tools_menu, "Sync Settings…", "", self._open_sync_tab)
        tools_menu.addSeparator()
        self._add_action(tools_menu, "Compare Models…", "Ctrl+Shift+C", self._open_compare)
        self._add_action(tools_menu, "Canvas…", "Ctrl+Shift+V", self._toggle_canvas)
        self._sidebar_mode_action = QAction("Sidebar Mode", self)
        self._sidebar_mode_action.setCheckable(True)
        self._sidebar_mode_action.setShortcut(QKeySequence("Ctrl+Shift+R"))
        self._sidebar_mode_action.triggered.connect(self._toggle_sidebar_mode)
        tools_menu.addAction(self._sidebar_mode_action)
        self._simple_mode_action = QAction("Simple Mode (hide technical controls)", self)
        self._simple_mode_action.setCheckable(True)
        simple_init = self._sm.get("ui.simple_mode", True)
        self._simple_mode_action.setChecked(simple_init if isinstance(simple_init, bool) else True)
        self._simple_mode_action.toggled.connect(
            lambda s: (self._sm.set("ui.simple_mode", s), self._apply_simple_mode(s))
        )
        tools_menu.addAction(self._simple_mode_action)
        tools_menu.addSeparator()
        self._add_action(tools_menu, "Batch Processor…", "", self._open_batch_tab)
        self._add_action(tools_menu, "Scheduled Tasks…", "Ctrl+Shift+T", self._open_scheduler_tab)
        self._add_action(tools_menu, "Fine-tune Model (LoRA)…", "Ctrl+Shift+L", self._open_finetune_tab)
        tools_menu.addSeparator()
        self._add_action(tools_menu, "Self-Dev Code Generator…", "Ctrl+Shift+G", self._open_codegen_panel)
        tools_menu.addSeparator()
        self._add_action(tools_menu, "Model Marketplace…", "Ctrl+Shift+W", self._open_marketplace)
        self._add_action(tools_menu, "Branch Tree…", "Ctrl+Shift+B", self._open_branch_tree)
        self._add_action(tools_menu, "Team Config…", "", self._open_team_config)
        self._web_ui_action = QAction("Local Web UI", self)
        self._web_ui_action.setCheckable(True)
        self._web_ui_action.triggered.connect(self._toggle_web_ui)
        tools_menu.addAction(self._web_ui_action)
        self._active_window_action = QAction("Active Window Context", self)
        self._active_window_action.setCheckable(True)
        self._active_window_action.triggered.connect(self._toggle_active_window)
        tools_menu.addAction(self._active_window_action)
        tools_menu.addSeparator()
        self._add_action(tools_menu, "Computer Use…", "Ctrl+Shift+U", self._open_computer_use)

    def _add_action(self, menu, text, shortcut, handler):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(handler)
        menu.addAction(a)

    # ── UI ────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Sidebar
        self.sidebar = Sidebar()
        layout.addWidget(self.sidebar)

        # Chat
        self.chat = ChatWidget(self._mm, self._cm, self._sm, self._mcpm)
        layout.addWidget(self.chat, 1)

        # Project panel (hidden by default)
        self._project_panel = ProjectPanel(self._pm)
        self._project_panel.setVisible(False)
        self._project_panel.closed.connect(lambda: self._project_panel.setVisible(False))
        self._project_panel.project_updated.connect(lambda _: self._refresh_projects())
        layout.addWidget(self._project_panel)

        # Code generator panel (hidden by default)
        self._codegen_panel = CodeGenPanel(self._mm)
        self._codegen_panel.setVisible(False)
        layout.addWidget(self._codegen_panel)

        # Canvas panel (hidden by default; shown when artifact is ready)
        self._canvas_panel = CanvasPanel()
        self._canvas_panel.setVisible(False)
        self._canvas_panel.closed.connect(lambda: self._canvas_panel.setVisible(False))
        layout.addWidget(self._canvas_panel)

        # Model marketplace panel (hidden by default)
        self._marketplace_panel = ModelMarketplace()
        self._marketplace_panel.setVisible(False)
        self._marketplace_panel.download_started.connect(self._on_marketplace_download)
        layout.addWidget(self._marketplace_panel)

        # Agent panel (hidden by default)
        self._agent_panel_widget = AgentPanel(self._agent_runner, self._auto_mgr)
        self._agent_panel_widget.setVisible(False)
        layout.addWidget(self._agent_panel_widget)

        # Status bar
        self.status = QStatusBar()
        self.setStatusBar(self.status)

        # Offline / local badge (always green when model loaded — differentiator vs cloud AI)
        self._offline_badge = QLabel("Local")
        self._offline_badge.setProperty("class", "status-ok")
        self._offline_badge.setToolTip("Model running locally — no internet required")
        self._offline_badge.setVisible(False)
        self.status.addPermanentWidget(self._offline_badge)

        # Rich model indicator: name · size · t/s
        self._model_indicator = QLabel()
        self._model_indicator.setProperty("class", "muted")
        self._model_indicator.setVisible(False)
        self.status.addPermanentWidget(self._model_indicator)

        # Model quick-switcher
        self._model_combo = QComboBox()
        self._model_combo.setFixedWidth(200)
        self._model_combo.setToolTip("Quick-switch model")
        self._model_combo.setAccessibleName("Quick switch active AI model")
        self._model_combo.currentTextChanged.connect(self._quick_switch_model)
        self.status.addPermanentWidget(self._model_combo)

        # Sync status dot in status bar (signal connected after sync_manager is created)
        self._sync_dot = SyncStatusWidget()
        self._sync_dot.setFixedWidth(90)
        self.status.addPermanentWidget(self._sync_dot)

        # Profile switcher added after profile_manager is ready (see __init__)
        self._profile_switcher = None

        self._refresh_model_combo()
        self._update_status()

        # Sidebar signals
        self._pending_settings_section = ""
        self.sidebar.new_chat_requested.connect(self._new_chat)
        self.sidebar.conversation_selected.connect(self._load_conversation)
        self.sidebar.conversation_deleted.connect(self._confirm_delete)
        self.sidebar.settings_section_requested.connect(self._set_pending_settings_section)
        self.sidebar.settings_requested.connect(self._open_settings)
        self.sidebar.download_requested.connect(self._open_download)
        self.sidebar.branch_create_requested.connect(self._create_branch)
        self.sidebar.branch_switch_requested.connect(self._switch_branch)
        self.sidebar.branch_merge_requested.connect(self._merge_branch)
        self.sidebar.branch_delete_requested.connect(self._delete_branch)
        self.chat.open_settings_requested.connect(lambda: self._open_settings_tab("Model"))
        self.chat.open_files_requested.connect(self._open_files_tab)
        self.chat.open_branches_requested.connect(self._open_branch_tree)
        self.chat.slash_command_requested.connect(self._on_slash_command)
        self._apply_simple_mode(
            self._sm.get("ui.simple_mode", True)
            if isinstance(self._sm.get("ui.simple_mode", True), bool)
            else True
        )
        self.sidebar.project_changed.connect(self._on_project_filter)
        self.sidebar.btn_new_project.clicked.connect(self._new_project)
        self.sidebar.project_list.itemDoubleClicked.connect(
            lambda item: self._open_project_panel_by_id(item.data(Qt.UserRole))
        )
        self.sidebar.btn_update.clicked.connect(self._on_update_button)
        self.sidebar.folder_changed.connect(self._on_folder_changed)

        self.chat.btn_browser.clicked.connect(self._open_browser)
        self.chat.title_changed.connect(self._on_title_changed)
        self.chat.thinking_bar.model_switch_requested.connect(self._on_picker_model_switch)
        self.chat.generation_state_changed.connect(
            lambda g: self._tray.set_generating(g) if hasattr(self, '_tray') else None)
        self.chat.tps_updated.connect(self._on_tps_updated)
        self.chat.artifact_ready.connect(self._on_artifact_ready)
        self._last_tps = 0.0
        self._sync_picker_models()

    def _setup_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+W"), self).activated.connect(self._close_current_chat)
        QShortcut(QKeySequence("Ctrl+D"), self).activated.connect(self._open_download)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self._on_escape)
        # _screen_capture and _quick_bar created after _setup_shortcuts; use lambdas with hasattr guards
        QShortcut(QKeySequence("Ctrl+Shift+S"), self).activated.connect(
            lambda: self._screen_capture.start() if hasattr(self, '_screen_capture') else None)
        QShortcut(QKeySequence("Ctrl+Space"), self).activated.connect(
            lambda: self._quick_bar.show_at_center() if hasattr(self, '_quick_bar') else None)

    # ── Status / model ────────────────────────────────────────────────────────

    def _update_status(self):
        if self._mm.is_loaded():
            name = self._mm.model_name()
            path = self._sm.get("model.path", "")
            size_str = ""
            try:
                if path:
                    gb = Path(path).stat().st_size / (1024 ** 3)
                    size_str = f" · {gb:.1f} GB"
            except Exception:
                pass
            tps_str = ""
            if hasattr(self, "_last_tps") and self._last_tps > 0:
                tps_str = f" · {self._last_tps:.0f} t/s"
            self.status.showMessage(f"Model: {name}")
            self.sidebar.set_model_label(f"● {name}")
            self.chat.thinking_bar.set_model(name)
            self._model_indicator.setText(f"{name}{size_str}{tps_str}")
            self._model_indicator.setVisible(True)
            self._offline_badge.setVisible(True)
            if hasattr(self, '_tray'):
                self._tray.set_status(f"Model: {name}")
        else:
            self.status.showMessage(
                "No AI model loaded — open Models to download or Settings to choose a file"
            )
            self.sidebar.set_model_label("No model loaded")
            self.chat.thinking_bar.set_model("")
            self._model_indicator.setVisible(False)
            self._offline_badge.setVisible(False)
            if hasattr(self, '_tray'):
                self._tray.set_status("No model loaded")
        self._refresh_model_combo()
        self._sync_picker_models()

    def _on_tps_updated(self, tps: float):
        self._last_tps = tps
        self._update_status()

    def _scan_model_paths(self) -> list:
        from backend.model_downloader import default_models_dir

        candidates = []
        home = Path.home()
        for root in [default_models_dir(), home / "nexus-models", home / "Models", Path(".")]:
            if root.is_dir():
                for p in root.glob("*.gguf"):
                    if p not in candidates:
                        candidates.append(p)
        cur = self._sm.get("model.path", "")
        if cur:
            p = Path(cur)
            if p not in candidates:
                candidates.insert(0, p)
        return candidates

    def _sync_picker_models(self):
        self.chat.thinking_bar.set_models([p.stem for p in self._scan_model_paths()])
        adapters = self._sm.get("lora_adapters", [])
        if isinstance(adapters, list):
            self.chat.thinking_bar.set_user_models(adapters)

    def _on_picker_model_switch(self, name: str):
        adapters = self._sm.get("lora_adapters", [])
        if isinstance(adapters, list):
            um = next((a for a in adapters if a.get("name") == name), None)
            if um:
                base_path = um.get("base_model_path", "")
                adapter_path = um.get("adapter_path", "")
                if base_path:
                    self._load_model_with_autotune(base_path, lora_path=adapter_path)
                    return
        match = next((p for p in self._scan_model_paths() if p.stem == name), None)
        if not match:
            return
        path = str(match)
        if path == self._sm.get("model.path", "") and not self._sm.get("model.lora_path", ""):
            return
        self._load_model_with_autotune(path)

    def _load_model_with_autotune(self, path: str, lora_path: str = ""):
        """Load a model with auto-tuned settings based on hardware + GGUF metadata."""
        # Pre-load RAM mismatch check
        try:
            import psutil
            model_gb = Path(path).stat().st_size / (1024 ** 3)
            avail_gb = psutil.virtual_memory().available / (1024 ** 3)
            if model_gb * 1.3 > avail_gb:
                msg = QMessageBox(self)
                msg.setWindowTitle("Low Memory Warning")
                msg.setIcon(QMessageBox.Warning)
                msg.setText(
                    f"<b>{Path(path).name}</b> requires ~{model_gb * 1.3:.1f} GB "
                    f"but only {avail_gb:.1f} GB is available."
                )
                msg.setInformativeText(
                    "Loading this model may cause heavy swapping and very slow generation.\n\n"
                    "Options:\n"
                    "• Load anyway (may be slow)\n"
                    "• Choose a smaller model (Q4_K_M or fewer parameters)\n"
                    "• Close other applications to free RAM"
                )
                msg.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
                msg.button(QMessageBox.Ok).setText("Load Anyway")
                msg.button(QMessageBox.Cancel).setText("Cancel")
                if msg.exec() == QMessageBox.Cancel:
                    return
        except Exception:
            pass

        # Auto-tune if enabled — run hardware detection off the main thread
        if self._sm.get("model.auto_threads", True) or self._sm.get("model.auto_gpu_layers", True):
            from PySide6.QtCore import QThread, Signal as _Signal

            self.status.showMessage("Analyzing hardware…")

            sm = self._sm
            _path = path

            class _AutoTuneWorker(QThread):
                tuned = _Signal()

                def run(self_):
                    try:
                        from backend.hardware_detector import detect_system
                        from backend.auto_tuner import auto_tune
                        hw = detect_system()
                        result = auto_tune(hw, model_name=Path(_path).stem, model_path=_path)
                        if sm.get("model.auto_threads", True):
                            sm.set("model.n_threads", result.n_threads)
                            sm.set("model.n_threads_batch", result.n_threads_batch)
                        if sm.get("model.auto_gpu_layers", True):
                            sm.set("model.n_gpu_layers", result.n_gpu_layers)
                            sm.set("model.type_k", result.type_k)
                            sm.set("model.type_v", result.type_v)
                        if sm.get("model.auto_ctx", True):
                            sm.set("model.n_ctx", result.n_ctx)
                        sm.set("model.n_batch", result.n_batch)
                        sm.set("model.flash_attn", result.flash_attn)
                        sm.set("model.use_mmap", result.use_mmap)
                        sm.set("model.shared_gpu", result.shared_gpu)
                    except Exception:
                        pass
                    self_.tuned.emit()

            self._autotune_worker = _AutoTuneWorker()
            self._autotune_worker.tuned.connect(
                lambda: self._start_model_load_worker(_path, lora_path=lora_path)
            )
            self._autotune_worker.start()
        else:
            self._start_model_load_worker(path, lora_path=lora_path)

    def _start_model_load_worker(self, path: str, lora_path: str = ""):
        """Launch LoadWorker; show progress dialog; timeout after 60 s."""
        from backend.model_manager import LoadWorker
        from PySide6.QtWidgets import QProgressDialog
        import time as _time

        prog = QProgressDialog(
            f"Loading {Path(path).name}…", "Cancel", 0, 0, self
        )
        prog.setWindowTitle("Loading Model")
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setValue(0)
        prog.show()

        worker = self._mm.load_async(
            path,
            n_ctx=self._sm.get("model.n_ctx", 8192),
            n_threads=self._sm.get("model.n_threads", 4),
            n_gpu_layers=self._sm.get("model.n_gpu_layers", 0),
            n_batch=self._sm.get("model.n_batch", 512),
            n_threads_batch=self._sm.get("model.n_threads_batch", 0),
            use_mmap=self._sm.get("model.use_mmap", True), use_mlock=False,
            shared_gpu=self._sm.get("model.shared_gpu", False),
            flash_attn=self._sm.get("model.flash_attn", False),
            type_k=self._sm.get("model.type_k", 1),
            type_v=self._sm.get("model.type_v", 1),
            lora_path=lora_path,
        )
        # Stop any previous load in flight before starting a new one
        prev = getattr(self, "_load_worker", None)
        if prev is not None and prev.isRunning():
            prev.terminate()
            prev.wait(3000)
        self._load_worker = worker  # keep reference alive

        def on_finished():
            prog.close()
            self._sm.set("model.path", path)
            self._sm.set("model.lora_path", lora_path)
            used_map = self._sm.get("model.last_used", {})
            used_map[path] = int(_time.time())
            self._sm.set("model.last_used", used_map)
            self._update_status()
            if getattr(self, "_pending_welcome", False):
                self._pending_welcome = False
                self._show_welcome_conversation()

        def on_error(msg: str):
            prog.close()
            if lora_path and "lora" in msg.lower():
                QMessageBox.warning(
                    self,
                    "Adapter Load Failed",
                    f"Could not apply custom adapter:\n{msg}\n\nLoading base model instead.",
                )
                self._start_model_load_worker(path, lora_path="")
                return
            if "OOM risk" in msg or "MemoryError" in msg:
                dlg = QMessageBox(self)
                dlg.setWindowTitle("Not Enough Memory")
                dlg.setIcon(QMessageBox.Warning)
                dlg.setText(msg)
                dlg.setInformativeText(
                    "Nexus prevented a crash by detecting low memory before loading.\n\n"
                    "Options:\n"
                    "• Reduce context window in Settings → Model\n"
                    "• Try a smaller model (Q4 or fewer parameters)\n"
                    "• Close other applications to free RAM"
                )
                dlg.exec()
            else:
                QMessageBox.warning(self, "Load Failed", msg)

        def on_cancel():
            worker.terminate()
            worker.wait(3000)
            prog.close()

        worker.finished.connect(on_finished)
        worker.error.connect(on_error)
        prog.canceled.connect(on_cancel)
        worker.start()

        # 60-second stall timeout
        def _check_timeout():
            if worker.isRunning():
                worker.terminate()
                worker.wait(3000)
                prog.close()
                QMessageBox.warning(
                    self, "Load Timeout",
                    f"{Path(path).name} took more than 60 seconds to load.\n\n"
                    "The model may be corrupt or the system is under severe memory pressure."
                )
        QTimer.singleShot(60_000, _check_timeout)

    def _refresh_model_combo(self):
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        candidates = self._scan_model_paths()
        cur = self._sm.get("model.path", "")
        self._model_combo.addItem("— select model —")
        for p in candidates:
            self._model_combo.addItem(p.stem, str(p))
        if cur:
            idx = self._model_combo.findData(cur)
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
        self._load_model_with_autotune(path)

    # ── Conversations ─────────────────────────────────────────────────────────

    def _load_all_conversations(self):
        convs = self._sm.load_conversations()
        self._all_convs = {c["id"]: c for c in convs}
        self._apply_project_filter()

    def _apply_project_filter(self):
        if self._current_project_id:
            proj = self._pm.get(self._current_project_id)
            if proj:
                filtered = [c for c in self._all_convs.values()
                            if c["id"] in proj.conversation_ids]
            else:
                filtered = list(self._all_convs.values())
        else:
            filtered = list(self._all_convs.values())
        self.sidebar.load_conversations(filtered)

    def _new_chat(self):
        if self._conv:
            self._save_current()
        conv = self._sm.new_conversation()
        # Apply system prompt (project instructions → default)
        sys_prompt = ""
        if self._current_project_id:
            proj = self._pm.get(self._current_project_id)
            if proj:
                sys_prompt = proj.system_prompt()
                self._pm.add_conversation(proj.id, conv["id"])
        if not sys_prompt:
            sys_prompt = self._sm.get("default_system_prompt", "")
        if sys_prompt:
            conv["messages_by_branch"]["main"] = [{"role": "system", "content": sys_prompt}]
            conv["branches"]["main"]["messages"] = [{"role": "system", "content": sys_prompt}]

        self._conv = conv
        self._all_convs[conv["id"]] = conv
        self._apply_project_filter()
        self.chat.set_conversation(conv)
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
        if not conv:
            return
        self._conv = conv
        self.chat.set_conversation(conv)
        self.sidebar.refresh_branches(conv)

    def _confirm_delete(self, conv_id: str):
        title = self._all_convs.get(conv_id, {}).get("title", "this chat")
        box = QMessageBox(QMessageBox.Question, "Delete chat?",
                          f'"{title}" will be deleted from this computer. This cannot be undone.',
                          QMessageBox.Cancel, self)
        box.setTextFormat(Qt.PlainText)
        delete = box.addButton("Delete", QMessageBox.DestructiveRole)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is delete:
            self._delete_conversation(conv_id)

    def _delete_conversation(self, conv_id: str):
        self._sm.delete_conversation(conv_id)
        self._all_convs.pop(conv_id, None)
        self._apply_project_filter()
        if self._conv and self._conv["id"] == conv_id:
            self._conv = None
            self._new_chat()

    def _close_current_chat(self):
        if self._conv:
            self._new_chat()

    def _on_escape(self):
        """Escape stops generation if running, otherwise clears the input."""
        if self.chat._turn:
            self.chat._stop()
        else:
            self.chat.input.clear()

    def _open_command_palette(self):
        """Ctrl+/ — searchable list of all actions."""
        actions = [
            ("new_chat",       "New Chat",                  "Ctrl+N"),
            ("search",         "Search Conversations",      "Ctrl+K"),
            ("settings",       "Settings",                  "Ctrl+,"),
            ("download",       "Download Model",            "Ctrl+D"),
            ("export_md",      "Export Conversation (MD)",  ""),
            ("export_pdf",     "Export Conversation (PDF)", ""),
            ("prompt_library", "Prompt Library",            "Ctrl+P"),
            ("new_branch",     "New Branch",                "Ctrl+B"),
            ("agent",          "Open Agent",                "Ctrl+Shift+A"),
            ("memory",         "Memory Vault",              "Ctrl+Shift+M"),
            ("model_browser",  "Model Browser",             ""),
            ("toggle_theme",   "Toggle Theme",              ""),
        ]
        palette = CommandPalette(actions, self)
        palette.action_triggered.connect(self._on_palette_action)
        palette.exec()

    def _on_palette_action(self, action_id: str):
        dispatch = {
            "new_chat":       self._new_chat,
            "search":         self._open_search,
            "settings":       self._open_settings,
            "download":       self._open_download,
            "export_md":      lambda: self.chat._export_conversation(),
            "export_pdf":     lambda: self.chat._export_conversation_pdf(),
            "prompt_library": self._open_prompt_library,
            "new_branch":     self._create_branch,
            "agent":          self._open_agent_tab,
            "memory":         self._open_memory_tab,
            "model_browser":  lambda: self._open_settings_tab("Model"),
            "toggle_theme":   self._toggle_theme,
        }
        fn = dispatch.get(action_id)
        if fn:
            fn()

    def _on_title_changed(self, title: str):
        self._save_current()
        self._apply_project_filter()
        if self._conv:
            self.sidebar.select_conversation(self._conv["id"])

    # ── Import ────────────────────────────────────────────────────────────────

    def _import_conversation(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Conversation", "",
            "Supported files (*.json *.md);;JSON (*.json);;Markdown (*.md)")
        if not path:
            return
        try:
            from backend.conversation_import import auto_import
            convs = auto_import(path)
            if not convs:
                QMessageBox.warning(self, "Import", "No conversations found.")
                return
            for conv in convs:
                self._all_convs[conv["id"]] = conv
                self._sm.save_conversation(conv)
            self._apply_project_filter()
            self._load_conversation(convs[0]["id"])
            self.status.showMessage(f"Imported {len(convs)} conversation(s)", 3000)
        except Exception as e:
            QMessageBox.warning(self, "Import Failed", str(e))

    # ── Projects ──────────────────────────────────────────────────────────────

    def _refresh_projects(self):
        self.sidebar.set_projects(self._pm.list_projects())

    def _new_project(self):
        name, ok = QInputDialog.getText(self, "New Project", "Project name:")
        if ok and name.strip():
            proj = self._pm.create(name.strip())
            self._refresh_projects()
            self._open_project_panel_by_id(proj.id)

    def _add_to_project(self):
        if not self._conv:
            return
        projects = self._pm.list_projects()
        if not projects:
            QMessageBox.information(self, "Projects", "Create a project first.")
            return
        names = [p.name for p in projects]
        name, ok = QInputDialog.getItem(self, "Add to Project", "Select:", names, 0, False)
        if ok:
            proj = next((p for p in projects if p.name == name), None)
            if proj:
                self._pm.add_conversation(proj.id, self._conv["id"])
                self._refresh_projects()
                self.status.showMessage(f"Added to '{name}'", 2000)

    def _on_project_filter(self, project_id: str):
        self._current_project_id = project_id
        self._apply_project_filter()

    def _open_project_panel(self):
        if self._current_project_id:
            self._open_project_panel_by_id(self._current_project_id)
        else:
            projects = self._pm.list_projects()
            if projects:
                self._open_project_panel_by_id(projects[0].id)
            else:
                self._new_project()

    def _open_project_panel_by_id(self, project_id: str):
        proj = self._pm.get(project_id)
        if proj:
            self._project_panel.load_project(proj)
            self._project_panel.setVisible(True)

    def _open_codegen_panel(self):
        visible = self._codegen_panel.isVisible()
        self._codegen_panel.setVisible(not visible)

    # ── Prompt library ────────────────────────────────────────────────────────

    def _open_prompt_library(self):
        from ui.prompt_library import PromptLibraryDialog
        dlg = PromptLibraryDialog(self._sm, self)
        dlg.insert_requested.connect(self.chat.input.setPlainText)
        dlg.exec()

    # ── Settings ──────────────────────────────────────────────────────────────

    def _set_pending_settings_section(self, section: str):
        self._pending_settings_section = section

    def _build_settings_dialog(self) -> SettingsDialog:
        dlg = SettingsDialog(
            self._mm,
            self._sm,
            self._cm,
            self,
            memory_vault=self._memory_vault,
            sync_manager=self._sync_manager,
            doc_indexer=self._doc_indexer,
            rag_engine=self._rag_engine,
            agent_runner=self._agent_runner,
            auto_manager=self._auto_mgr,
        )
        dlg.accent_changed.connect(self._on_accent_changed)
        dlg.theme_changed.connect(self._apply_theme)
        dlg.font_size_changed.connect(self._apply_theme)
        dlg.simple_mode_changed.connect(self._apply_simple_mode)
        dlg.model_loaded.connect(self._update_status)
        dlg.model_unloaded.connect(self._update_status)
        dlg.api_server_toggled.connect(self._on_api_toggled)
        dlg.mcp_connect_requested.connect(self._mcp_connect)
        dlg.mcp_disconnect_requested.connect(self._mcp_disconnect)
        dlg.file_query_requested.connect(lambda q, _ctx: self.chat.send_message(q))
        if hasattr(self._memory_vault, "pending_count"):
            dlg.finished.connect(
                lambda _res: self.sidebar.set_badge("memory", self._memory_vault.pending_count())
            )
        return dlg

    def _open_settings_tab(self, tab_name: str):
        """Open settings dialog pre-navigated to a specific tab."""
        dlg = self._build_settings_dialog()
        dlg.select_tab(tab_name)
        dlg.exec()

    def _open_agent_tab(self):
        self._open_settings_tab("Agent")

    def _open_files_tab(self):
        self._open_settings_tab("Files")

    def _open_memory_tab(self):
        self._open_settings_tab("Memory")

    def _open_sync_tab(self):
        self._open_settings_tab("Sync")

    def _open_compare(self):
        paths = self._scan_model_paths()
        if self._compare_window is None:
            self._compare_window = CompareWindow(self._mm, paths, self, settings_manager=self._sm)
            self._compare_window.running_changed.connect(self._on_compare_running)
        else:
            self._compare_window.set_models(paths)
        self._compare_window.show()
        self._compare_window.raise_()
        self._compare_window.activateWindow()

    def _on_compare_running(self, running: bool):
        self.chat.setEnabled(not running)
        self.status.showMessage(
            "Comparing models. The chat is paused until your model is back." if running else "", 0)
        self._update_status()

    def _toggle_sidebar_mode(self, checked: bool):
        self._sidebar_mode = checked
        if checked:
            self._normal_geometry = self.geometry()
            screen = self.screen().availableGeometry()
            self.resize(320, screen.height())
            self.move(screen.x(), screen.y())
            self.chat.setVisible(False)
        else:
            self.chat.setVisible(True)
            if self._normal_geometry:
                self.setGeometry(self._normal_geometry)

    def _on_folder_changed(self, conv_id: str, folder: str):
        if conv_id in self._all_convs:
            self._all_convs[conv_id]["folder"] = folder
            self._sm.save_conversation(self._all_convs[conv_id])
            self._apply_project_filter()
            if self._conv and self._conv.get("id") == conv_id:
                self.sidebar.select_conversation(conv_id)

    def _open_settings(self):
        section = getattr(self, "_pending_settings_section", "")
        self._pending_settings_section = ""
        dlg = self._build_settings_dialog()
        if section:
            dlg.select_tab(section)
        dlg.exec()

    def _open_download(self):
        dlg = DownloadDialog(self._sm, self)
        dlg.exec()
        new_path = self._sm.get("model.path", "")
        if new_path and not self._mm.is_loaded():
            reply = QMessageBox.question(
                self, "Load Model?", "Model downloaded. Load it now?",
                QMessageBox.Yes | QMessageBox.No)
            if reply == QMessageBox.Yes:
                self._load_model_with_autotune(new_path)

    def _on_accent_changed(self, color: str):
        self._apply_theme()
        from ui.app_icon import create_icon
        from PySide6.QtWidgets import QApplication
        icon = create_icon(color)
        self.setWindowIcon(icon)
        QApplication.instance().setWindowIcon(icon)

    def _on_api_toggled(self, enabled: bool, port: int):
        from backend import api_server
        if enabled:
            api_server.run_in_thread(port)
        else:
            api_server.stop_server()
        if hasattr(self, "chat"):
            self.chat.update_privacy_chip(enabled, port)

    def _confirm_mcp_command(self, command: str) -> bool:
        """Ask user to approve a stdio MCP command on first use."""
        reply = QMessageBox.question(
            self,
            "Allow MCP Server?",
            f"An MCP server wants to run:\n\n  <b>{command}</b>\n\n"
            "Only allow commands you trust. This approval is remembered for this session.",
            QMessageBox.Yes | QMessageBox.No,
        )
        return reply == QMessageBox.Yes

    def _mcp_connect(self, cfg: dict):
        ok = self._mcpm.connect_server(cfg, confirm_callback=self._confirm_mcp_command)
        self.status.showMessage(f"MCP: {cfg['name']} {'connected' if ok else 'failed'}", 3000)
        self.chat.update_mcp_status(self._mcpm.server_status())

    def _mcp_disconnect(self, name: str):
        self._mcpm.disconnect_server(name)
        self.chat.update_mcp_status(self._mcpm.server_status())

    # ── Auto-updater ──────────────────────────────────────────────────────────

    def _on_update_available(self, info):
        self._update_info = info
        self.sidebar.show_update_available(info.name, info.notes)

    def _on_update_button(self):
        if self._downloaded_exe_path:
            self._save_current()
            apply_update(self._downloaded_exe_path)
            return

        if not self._update_info:
            return

        self.sidebar.btn_update.setEnabled(False)
        self.sidebar.btn_update.setText("Downloading…")
        self.sidebar.set_update_progress("Starting download…")

        self._update_downloader = UpdateDownloader(
            self._update_info.download_url,
            self._update_info.exe_size,
            getattr(self._update_info, "expected_sha", ""),
        )
        self._update_downloader.progress.connect(self._on_update_progress)
        self._update_downloader.finished.connect(self._on_update_downloaded)
        self._update_downloader.error.connect(self._on_update_error)
        self._update_downloader.start()

    def _on_update_progress(self, downloaded: int, total: int):
        if total > 0:
            pct = int(downloaded * 100 / total)
            mb = downloaded / (1024 * 1024)
            total_mb = total / (1024 * 1024)
            self.sidebar.set_update_progress(f"{mb:.1f} / {total_mb:.1f} MB ({pct}%)")
        else:
            self.sidebar.set_update_progress(f"{downloaded / (1024*1024):.1f} MB")

    def _on_update_downloaded(self, path: str):
        self._downloaded_exe_path = path
        self.sidebar.btn_update.setEnabled(True)
        self.sidebar.set_update_done("Download complete — click to restart")
        self.sidebar.btn_update.setText("Restart to Apply")

    def _on_update_error(self, msg: str):
        self.sidebar.btn_update.setEnabled(True)
        self.sidebar.btn_update.setText("Retry Update")
        self.sidebar.set_update_progress(f"Error: {msg}")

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

        from PySide6.QtCore import QThread, Signal as _Signal

        cm = self._cm
        conv = self._conv
        mm = self._mm
        sm_all = self._sm.all()

        class _MergeWorker(QThread):
            done = _Signal(bool)

            def run(self_):
                try:
                    result = cm.merge_branch(conv, source_branch, mm, sm_all)
                    self_.done.emit(result)
                except Exception:
                    self_.done.emit(False)

        def _on_merge_done(ok: bool):
            if ok:
                self._save_current()
                self.chat.set_conversation(self._conv)

        self._merge_worker = _MergeWorker()
        self._merge_worker.done.connect(_on_merge_done)
        self._merge_worker.start()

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
            self._browser_window.snapshot_to_chat.connect(
                lambda t: self.chat.input.setPlainText(f"[Browser snapshot]\n{t}"))
        self._browser_window.show()
        self._browser_window.raise_()

    # ── Tray & close ─────────────────────────────────────────────────────────

    def _show_from_tray(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _quit_app(self):
        self._save_window_state()
        self._save_current()
        self._mcpm.disconnect_all()
        self._hotkeys.stop()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().quit()

    # ── Auto-delete unused models ─────────────────────────────────────────────

    def _check_unused_models(self):
        """Prompt to delete models unused for 30+ days. Runs once at startup."""
        import time as _time
        DAYS_30 = 30 * 24 * 3600
        now = int(_time.time())
        used_map = self._sm.get("model.last_used", {})
        current = self._sm.get("model.path", "")
        stale = []
        for path, last_used in used_map.items():
            if path == current:
                continue
            if not Path(path).exists():
                continue
            if now - last_used > DAYS_30:
                try:
                    gb = Path(path).stat().st_size / (1024 ** 3)
                    stale.append((path, gb))
                except Exception:
                    pass
        if not stale:
            return
        total_gb = sum(gb for _, gb in stale)
        names = "\n".join(f"  • {Path(p).name} ({gb:.1f} GB)" for p, gb in stale)
        msg = QMessageBox(self)
        msg.setWindowTitle("Free Up Disk Space?")
        msg.setIcon(QMessageBox.Question)
        msg.setText(
            f"These models haven't been used in 30+ days and are using "
            f"{total_gb:.1f} GB of disk space:"
        )
        msg.setInformativeText(names)
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.button(QMessageBox.Yes).setText(f"Delete ({total_gb:.1f} GB)")
        msg.button(QMessageBox.No).setText("Keep All")
        if msg.exec() == QMessageBox.Yes:
            for path, _ in stale:
                try:
                    Path(path).unlink()
                    del used_map[path]
                except Exception:
                    pass
            self._sm.set("model.last_used", used_map)
            self._refresh_model_combo()

    # ── Drag-and-drop ─────────────────────────────────────────────────────────

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith('.gguf'):
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith('.gguf'):
                reply = QMessageBox.question(self, "Load Model",
                    f"Load {Path(path).name}?",
                    QMessageBox.Yes | QMessageBox.No)
                if reply == QMessageBox.Yes:
                    self._load_model_with_autotune(path)
                break

    # ── Crash / clipboard / profiles ─────────────────────────────────────────

    def _show_crash_dialog(self):
        report = get_crash_report()
        if report:
            dlg = CrashDialog(report, self)
            dlg.exec()
            clear_crash_report()

    def _on_clipboard_interesting(self, pattern: str, preview: str):
        label = PATTERN_LABELS.get(pattern, "content")
        action = suggest_action(pattern)
        self._tray.showMessage(
            f"Nexus noticed a {label}",
            action,
            timeout=4000,
        )

    # ── Memory & sync ────────────────────────────────────────────────────────

    def _save_chat(self, conv: dict):
        """Save one chat after every change. A deleted chat stays deleted."""
        if conv.get("id") not in self._all_convs:
            return
        try:
            self._sm.save_conversation(conv)
        except OSError as e:
            self.status.showMessage(f"This chat could not be saved to disk: {e}")

    def _on_conversation_finished(self, messages: list, conv_id: str):
        """Run style learning + memory extraction + habit tracking after each generation."""
        self._style_learner.observe(messages)
        question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        if isinstance(question, str) and should_extract(question):
            self._extract_memories_async(messages, conv_id)
        self._habit_tracker.record_session(messages)
        if conv_id in self._all_convs:
            self._index_conversation(self._all_convs[conv_id])

    def _on_sync_status(self, status: str):
        """Forward sync status to tray tooltip."""
        self._tray.set_status(f"Sync: {status}")

    def _extract_memories_async(self, messages: list, conv_id: str):
        """Run memory extraction in a background QThread and queue for user approval."""
        from PySide6.QtCore import QThread

        mm = self._mm
        extractor = self._memory_extractor
        vault = self._memory_vault

        class _MemExtractWorker(QThread):
            done = Signal(int)

            def run(self_):
                try:
                    facts = extractor.extract(messages, mm)
                    for item in facts:
                        cat = item.get("category", "facts")
                        fact = item.get("fact", "")
                        if hasattr(vault, "add_pending"):
                            vault.add_pending(cat, fact, conv_id)
                        else:
                            vault.remember(cat, fact)
                    if hasattr(vault, "pending_count"):
                        self_.done.emit(vault.pending_count())
                except Exception:
                    pass

        self._mem_extract_worker = _MemExtractWorker(self)
        self._mem_extract_worker.done.connect(self.memories_pending.emit)
        self._mem_extract_worker.start()

    def _index_conversation(self, conv: dict):
        """Store a lightweight keyword summary for the conversation."""
        QTimer.singleShot(500, lambda: self._conv_index.index_conversation(conv))

    # ── Quick bar / hotkeys ───────────────────────────────────────────────────

    def _on_quick_query(self, text: str):
        """Open a new chat with the given question pre-submitted."""
        self._show_from_tray()
        self._new_chat()
        self.chat.send_message(text)

    def _on_quick_action(self, action_id: str, clipboard_text: str):
        """Run a quick action against clipboard text in a new chat with action system prompt."""
        action = get_action(action_id)
        if not action or not clipboard_text:
            return
        self._show_from_tray()
        self._new_chat()
        # Inject action system prompt into the conversation
        if self._conv and action.system_prompt:
            self._conv["messages_by_branch"]["main"] = [
                {"role": "system", "content": action.system_prompt}
            ]
            self._conv["branches"]["main"]["messages"] = [
                {"role": "system", "content": action.system_prompt}
            ]
            self.chat.set_conversation(self._conv)
        messages = build_messages(action, clipboard_text)
        self.chat.send_message(messages[-1]["content"])

    def _on_selection_hotkey(self):
        """Ctrl+Shift+N: show quick bar pre-loaded with clipboard text."""
        clip = __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.clipboard().text().strip()
        if clip:
            self._quick_bar.show_with_selection(clip)
        else:
            self._quick_bar.show_at_center()

    def _start_screen_capture(self):
        self._screen_capture.start()

    def _on_screen_captured(self, pixmap):
        """OCR the captured region and open a quick bar pre-filled with the text."""
        from backend.ocr_engine import ocr_image
        text = ocr_image(pixmap)
        if text.strip():
            self._quick_bar.show_with_selection(text.strip())
        else:
            QMessageBox.information(self, "Screen Capture",
                "No text found in the selected region.")


    # ── High-power features ───────────────────────────────────────────────────

    def _on_scheduled_task(self, task_id: str, prompt: str):
        self._new_chat()
        self.chat.send_message(prompt)

    def _open_batch_tab(self):
        from PySide6.QtCore import Qt as _Qt
        panel = BatchPanel(self._mm, parent=self)
        panel.setWindowTitle("Batch Processor — MiniKeep.ai")
        panel.setMinimumSize(700, 600)
        panel.setAttribute(_Qt.WA_DeleteOnClose)
        panel.show()
        self._batch_panel = panel

    def _open_scheduler_tab(self):
        from PySide6.QtCore import Qt as _Qt
        panel = SchedulerPanel(self._task_scheduler, parent=self)
        panel.run_now_requested.connect(lambda p: (self._new_chat(), self.chat.send_message(p)))
        panel.setWindowTitle("Scheduled Tasks — MiniKeep.ai")
        panel.setMinimumSize(600, 500)
        panel.setAttribute(_Qt.WA_DeleteOnClose)
        panel.show()
        self._scheduler_panel = panel

    def _open_finetune_tab(self):
        from PySide6.QtCore import Qt as _Qt
        panel = FinetunePanel(self._mm, self._cm, parent=self, settings_manager=self._sm)
        panel.adapter_registered.connect(lambda _entry: self._sync_picker_models())
        panel.setWindowTitle("LoRA Fine-tuning — MiniKeep.ai")
        panel.setMinimumSize(680, 600)
        panel.setAttribute(_Qt.WA_DeleteOnClose)
        panel.show()
        self._finetune_panel = panel

    def _export_vault_bundle(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Vault Bundle",
            "nexus-bundle" + BUNDLE_EXTENSION,
            f"Nexus Bundle (*{BUNDLE_EXTENSION})",
        )
        if not path:
            return
        vault_path = Path.home() / ".nexus" / "memory"
        prompts_path = Path.home() / ".nexus" / "prompts.json"
        try:
            count = export_bundle(vault_path, prompts_path, Path(path))
            QMessageBox.information(self, "Export Complete", f"Exported {count} files to bundle.")
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))

    def _import_vault_bundle(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Vault Bundle", "",
            f"Nexus Bundle (*{BUNDLE_EXTENSION});;All files (*)",
        )
        if not path:
            return
        vault_path = Path.home() / ".nexus" / "memory"
        prompts_path = Path.home() / ".nexus" / "prompts.json"
        try:
            result = import_bundle(Path(path), vault_path, prompts_path, merge=True)
            msg = f"Imported {result['memory_files']} memory files."
            if result["prompts"]:
                msg += " Prompts merged."
            QMessageBox.information(self, "Import Complete", msg)
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))

    def _on_artifact_ready(self, artifact_type: str, content: str):
        """Auto-open canvas panel when the model outputs an artifact block."""
        self._canvas_panel.load_artifact(artifact_type, content)
        self._canvas_panel.setVisible(True)

    def _toggle_canvas(self):
        self._canvas_panel.setVisible(not self._canvas_panel.isVisible())

    # ── New feature handlers ──────────────────────────────────────────────────

    def _open_marketplace(self):
        self._marketplace_panel.setVisible(not self._marketplace_panel.isVisible())

    def _on_marketplace_download(self, repo: str, _name: str = ""):
        from ui.download_dialog import DownloadDialog
        dlg = DownloadDialog(self._sm, self, initial_repo=repo)
        dlg.exec()

    def _open_branch_tree(self):
        from ui.branch_visualizer import BranchVisualizer
        conv = self._conv
        if conv is None:
            QMessageBox.information(self, "Branch Tree", "No active conversation.")
            return
        accent = self._sm.get("appearance.accent", "#8B5CF6")
        theme = self._sm.get("appearance.theme", "dark")
        if theme == "system":
            theme = get_system_theme()
        dlg = BranchVisualizer(parent=self, theme_mode=theme, accent=accent)
        dlg.load_conversation(conv)
        dlg.switch_requested.connect(self._switch_branch)
        dlg.create_requested.connect(self._create_branch)
        dlg.setWindowTitle("Conversation Drafts")
        dlg.resize(600, 420)
        dlg.show()

    def _open_team_config(self):
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFileDialog
        dlg = QDialog(self)
        dlg.setWindowTitle("Team Config")
        dlg.setMinimumWidth(380)
        layout = QVBoxLayout(dlg)
        layout.addWidget(QLabel("Export or import a team configuration bundle (.nexus_bundle)."))
        btns = QHBoxLayout()
        exp_btn = QPushButton("Export Bundle…")
        imp_btn = QPushButton("Import Bundle…")
        btns.addWidget(exp_btn)
        btns.addWidget(imp_btn)
        layout.addLayout(btns)

        def do_export():
            path, _ = QFileDialog.getSaveFileName(dlg, "Export Bundle", "", "Nexus Bundle (*.nexus_bundle)")
            if path:
                result = self._team_config.export_bundle(Path(path))
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.information(dlg, "Exported", f"Bundle saved.\nModels: {result['model_configs']}\nVault entries: {result['vault_entries']}")

        def do_import():
            path, _ = QFileDialog.getOpenFileName(dlg, "Import Bundle", "", "Nexus Bundle (*.nexus_bundle)")
            if path:
                result = self._team_config.import_bundle(Path(path))
                from PySide6.QtWidgets import QMessageBox
                if "error" in result:
                    QMessageBox.warning(dlg, "Import Error", result["error"])
                else:
                    QMessageBox.information(dlg, "Imported", f"Settings applied: {result.get('settings_applied', 0)}\nVault entries: {result.get('vault_entries_imported', 0)}")

        exp_btn.clicked.connect(do_export)
        imp_btn.clicked.connect(do_import)
        dlg.exec()

    def _toggle_web_ui(self, checked: bool):
        if checked and not self._web_ui_running:
            # Imported lazily: web_ui_server pulls in fastapi/uvicorn, which the
            # app should not require just to construct the main window.
            from backend.web_ui_server import run_in_thread as run_web_ui, init as web_ui_init
            port = self._sm.get("web_ui_port", 7891)
            lan = self._sm.get("web_ui.lan_enabled", False)
            host = "0.0.0.0" if lan else "127.0.0.1"
            token = self._sm.get("api_server.api_key", "")
            web_ui_init(self._mm, self._sm)
            run_web_ui(host=host, port=port)
            self._web_ui_running = True
            from PySide6.QtWidgets import QMessageBox
            if lan:
                ip = self._lan_ip()
                QMessageBox.information(
                    self, "Local Web UI (LAN)",
                    f"Web UI running on your network at:\n\nhttp://{ip}:{port}\n\n"
                    f"On another device, enter this access token when prompted:\n{token}\n\n"
                    "Only devices with this token can connect. To expose it over the "
                    "internet, use a private VPN like Tailscale — never port-forward.")
            else:
                QMessageBox.information(
                    self, "Local Web UI",
                    f"Web UI running at http://localhost:{port} (this machine only).\n\n"
                    "Enable LAN access in Settings to use it from your phone or tablet. "
                    f"Access token:\n{token}")
        elif not checked:
            self._web_ui_running = False
            # uvicorn daemon thread stops when app exits; can't stop mid-run without server ref

    def _lan_ip(self) -> str:
        import socket
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "localhost"

    def _toggle_active_window(self, checked: bool):
        if checked:
            if self._active_window_watcher is None:
                self._active_window_watcher = ActiveWindowWatcher(
                    interval=2.0,
                    on_change=self._on_active_window_changed,
                )
            self._active_window_watcher.start()
        else:
            if self._active_window_watcher:
                self._active_window_watcher.stop()

    def _on_slash_command(self, cmd: str, arg: str):
        if cmd == "new":
            self._new_chat()
        elif cmd == "branch" and self._conv:
            name = arg.strip()
            if not name:
                self._create_branch()
                return
            messages = self._cm.get_branch_messages(self._conv)
            bid = self._cm.create_branch(self._conv, name, len(messages))
            self._cm.switch_branch(self._conv, bid)
            self._save_current()
            self.chat.set_conversation(self._conv)
            self.sidebar.refresh_branches(self._conv)

    def _on_active_window_changed(self, ctx):
        fragment = ctx.to_prompt_fragment()
        if fragment:
            self._sm.set("_active_window_context", fragment)
        if not self._sm.get("proactive_suggestions", False):
            return
        app_name = getattr(ctx, "app_name", "") or getattr(ctx, "process_name", "")
        if not app_name or app_name == getattr(self, "_last_proactive_app", ""):
            return
        self._last_proactive_app = app_name
        from backend.win_notifications import send_toast
        send_toast("MiniKeep.ai", f"Working in {app_name}? Press Alt+Space for quick AI help.")

    def _open_computer_use(self):
        from PySide6.QtWidgets import (
            QDialog, QVBoxLayout, QHBoxLayout, QLabel,
            QPlainTextEdit, QPushButton, QListWidget, QListWidgetItem,
        )
        dlg = QDialog(self)
        dlg.setWindowTitle("Computer Use")
        dlg.setMinimumSize(520, 400)
        layout = QVBoxLayout(dlg)

        layout.addWidget(QLabel("Task for the AI to perform on your computer:"))
        task_edit = QPlainTextEdit()
        task_edit.setPlaceholderText('e.g. "Open Notepad and type Hello"')
        task_edit.setMaximumHeight(80)
        layout.addWidget(task_edit)

        note = QLabel("⚠ The AI will control your mouse and keyboard. Watch carefully.")
        note.setStyleSheet("color:#f59e0b;font-size:12px;")
        layout.addWidget(note)

        step_list = QListWidget()
        layout.addWidget(step_list)

        btn_row = QHBoxLayout()
        run_btn = QPushButton("Run")
        stop_btn = QPushButton("Stop")
        stop_btn.setEnabled(False)
        btn_row.addWidget(run_btn)
        btn_row.addWidget(stop_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        def on_step(d: dict):
            item = QListWidgetItem(f"Step {d['step']}: {d['action']} {d['args']}")
            if not d['success']:
                item.setForeground(__import__('PySide6.QtGui', fromlist=['QColor']).QColor("#ef4444"))
            step_list.addItem(item)
            step_list.scrollToBottom()

        def on_finished(completed: bool, msg: str):
            run_btn.setEnabled(True)
            stop_btn.setEnabled(False)
            step_list.addItem("✓ Done" if completed else "— Stopped")

        def start():
            task = task_edit.toPlainText().strip()
            if not task:
                return
            runner = ComputerUseRunner(self._mm, self._sm)
            self._computer_use_worker = ComputerUseWorker(runner, task)
            self._computer_use_worker.step_done.connect(on_step)
            self._computer_use_worker.finished.connect(on_finished)
            run_btn.setEnabled(False)
            stop_btn.setEnabled(True)
            step_list.clear()
            self._computer_use_worker.start()

        def stop():
            if self._computer_use_worker:
                self._computer_use_worker.stop()

        run_btn.clicked.connect(start)
        stop_btn.clicked.connect(stop)
        dlg.exec()

    def log_interaction(self, conv_id: str, branch_id: str, role: str,
                        content: str, model_name: str = "",
                        prompt_tokens: int = 0, completion_tokens: int = 0):
        """Call this after each send/receive to write to the audit log."""
        if self._sm.get("audit_log_enabled", True):
            self._audit_log.log_message(
                conversation_id=conv_id,
                branch_id=branch_id,
                role=role,
                content=content,
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

    def closeEvent(self, event):
        self._save_window_state()
        if self._sm.get("minimize_to_tray", True):
            event.ignore()
            self.hide()
            from PySide6.QtWidgets import QSystemTrayIcon
            self._tray.showMessage(
                "MiniKeep.ai", "Running in background. Click the tray icon to reopen.",
                QSystemTrayIcon.Information, 2000)
        else:
            self._save_current()
            if self._compare_window:
                self._compare_window.wait()
            self._mcpm.disconnect_all()
            super().closeEvent(event)
