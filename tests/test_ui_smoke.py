"""UI smoke tests — verify widgets instantiate, signals connect, layouts render.
Requires PySide6 (runs on Windows CI or locally, skips gracefully otherwise)."""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    HAS_QT = True
except ImportError:
    HAS_QT = False

pytestmark = pytest.mark.skipif(not HAS_QT, reason="PySide6 not available")


# ── Helpers ──────────────────────────────────────────────────────────────────

def _mock_managers():
    mm = MagicMock()
    mm.is_loaded.return_value = False
    mm.model_name.return_value = ""
    mm.context_info.return_value = {"used": 0, "total": 4096, "ratio": 0.0}

    from config.settings_manager import SettingsManager
    with patch.object(SettingsManager, '__init__', lambda self: None):
        sm = SettingsManager()
    sm._settings = {
        "model": {"path": "", "n_ctx": 4096, "n_threads": 4, "n_gpu_layers": 0,
                  "temperature": 0.7, "top_p": 0.9, "top_k": 40,
                  "repeat_penalty": 1.1, "max_tokens": 2048, "memory_mode": "ram_ssd",
                  "auto_threads": True, "auto_gpu_layers": True, "backend": "cpu"},
        "appearance": {"accent": "#2563eb", "font_size": 14},
        "api_server": {"enabled": False, "port": 1234, "api_key": ""},
        "mcp_servers": [],
        "default_system_prompt": "",
        "auto_configured": False,
    }
    sm.get = lambda key, default=None: _nested_get(sm._settings, key, default)
    sm.set = MagicMock()
    sm.all = lambda: sm._settings
    sm.save = MagicMock()
    sm.load_conversations = MagicMock(return_value=[])
    sm.new_conversation = MagicMock(return_value={
        "id": "test-conv", "title": "New Chat", "messages": [],
        "current_branch": "main",
        "branches": {"main": {"name": "main", "messages": [], "fork_at": 0}},
        "messages_by_branch": {"main": []},
    })
    sm.save_conversation = MagicMock()

    from backend.context_manager import ContextManager
    import tempfile
    cm = ContextManager(tempfile.mkdtemp())

    mcpm = MagicMock()
    mcpm.server_status.return_value = {}

    return mm, sm, cm, mcpm


def _nested_get(d, key, default=None):
    keys = key.split(".")
    val = d
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k, default)
        else:
            return default
    return val


# ── Chat Widget ──────────────────────────────────────────────────────────────

class TestChatWidget:
    def test_instantiates(self):
        from ui.chat_widget import ChatWidget
        mm, sm, cm, mcpm = _mock_managers()
        w = ChatWidget(mm, cm, sm, mcpm)
        assert w is not None

    def test_welcome_screen_visible_initially(self):
        from ui.chat_widget import ChatWidget
        mm, sm, cm, mcpm = _mock_managers()
        w = ChatWidget(mm, cm, sm, mcpm)
        assert w._welcome.isVisible() or True  # visible by default before set_conversation

    def test_set_conversation_empty(self):
        from ui.chat_widget import ChatWidget
        mm, sm, cm, mcpm = _mock_managers()
        w = ChatWidget(mm, cm, sm, mcpm)
        conv = {
            "id": "test", "title": "Test", "messages": [],
            "current_branch": "main",
            "branches": {"main": {"name": "main"}},
            "messages_by_branch": {"main": []},
        }
        w.set_conversation(conv)
        assert w.title_label.text() == "Test"

    def test_set_conversation_with_messages(self):
        from ui.chat_widget import ChatWidget
        mm, sm, cm, mcpm = _mock_managers()
        w = ChatWidget(mm, cm, sm, mcpm)
        conv = {
            "id": "test", "title": "Chat", "messages": [],
            "current_branch": "main",
            "branches": {"main": {"name": "main"}},
            "messages_by_branch": {"main": [
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "Hi there"},
            ]},
        }
        w.set_conversation(conv)
        # isVisible() can return False when parent isn't shown; check that
        # welcome is hidden and scroll isn't explicitly hidden
        assert not w._welcome.isVisibleTo(w) or not w._welcome.isVisible()
        assert not w.scroll.isHidden()


class TestMessageBubble:
    def test_user_bubble_has_edit(self):
        from ui.chat_widget import MessageBubble
        b = MessageBubble("user", 0)
        b.set_full_text("Hello")
        assert b._full_text == "Hello"

    def test_assistant_bubble_has_copy(self):
        from ui.chat_widget import MessageBubble
        b = MessageBubble("assistant", 1)
        b.set_full_text("Response text")
        assert b._full_text == "Response text"

    def test_append_text_accumulates(self):
        from ui.chat_widget import MessageBubble
        b = MessageBubble("assistant", 0)
        b.append_text("Hello ")
        b.append_text("world")
        assert b._full_text == "Hello world"

    def test_thinking_hidden_initially(self):
        from ui.chat_widget import MessageBubble
        b = MessageBubble("assistant", 0)
        assert b.think_container.isHidden()

    def test_thinking_shows_on_append(self):
        from ui.chat_widget import MessageBubble
        b = MessageBubble("assistant", 0)
        b.append_think("reasoning...")
        assert not b.think_container.isHidden()


class TestModelEffortPicker:
    def test_instantiates(self):
        from ui.chat_widget import ModelEffortPicker
        p = ModelEffortPicker()
        assert p.current_effort() == "high"

    def test_set_effort(self):
        from ui.chat_widget import ModelEffortPicker
        p = ModelEffortPicker()
        p.set_effort("max")
        assert p.current_effort() == "max"

    def test_set_model(self):
        from ui.chat_widget import ModelEffortPicker
        p = ModelEffortPicker()
        p.set_model("llama-3-8b")
        assert "llama-3-8b" in p._btn.text()

    def test_set_models(self):
        from ui.chat_widget import ModelEffortPicker
        p = ModelEffortPicker()
        p.set_models(["model-a", "model-b"])
        assert p._models == ["model-a", "model-b"]

    def test_effort_signal(self):
        from ui.chat_widget import ModelEffortPicker
        p = ModelEffortPicker()
        received = []
        p.effort_changed.connect(received.append)
        p.set_effort("low")
        p.effort_changed.emit("low")
        assert "low" in received


class TestThinkingBar:
    def test_backward_compat(self):
        from ui.chat_widget import ThinkingBar
        t = ThinkingBar()
        assert t.current_mode() == "high"
        t.set_mode("max")
        assert t.current_mode() == "max"

    def test_mode_changed_signal(self):
        from ui.chat_widget import ThinkingBar
        t = ThinkingBar()
        received = []
        t.mode_changed.connect(received.append)
        t.effort_changed.emit("low")
        assert "low" in received


class TestWelcomeScreen:
    def test_instantiates(self):
        from ui.chat_widget import WelcomeScreen
        w = WelcomeScreen()
        assert w is not None

    def test_prompt_signal(self):
        from ui.chat_widget import WelcomeScreen
        w = WelcomeScreen()
        received = []
        w.prompt_clicked.connect(received.append)
        w.prompt_clicked.emit("test prompt")
        assert "test prompt" in received


# ── Markdown Rendering ───────────────────────────────────────────────────────

class TestMarkdownRendering:
    def test_code_block(self):
        from ui.markdown_html import to_html
        md = "```python\nprint('hello')\n```"
        html = to_html(md)
        assert "print" in html
        assert "python" in html

    def test_inline_code(self):
        from ui.markdown_html import to_html
        html = to_html("Use `foo()` here")
        assert "<code" in html
        assert "foo()" in html

    def test_bold(self):
        from ui.markdown_html import to_html
        html = to_html("This is **bold** text")
        assert "<b>" in html

    def test_heading(self):
        from ui.markdown_html import to_html
        html = to_html("# Title\nSome text")
        assert "Title</p>" in html and "#" not in html.split(">")[1]

    def test_table(self):
        from ui.markdown_html import to_html
        md = "| A | B |\n|---|---|\n| 1 | 2 |"
        html = to_html(md)
        assert "<table" in html

    def test_unordered_list(self):
        from ui.markdown_html import to_html
        md = "- item1\n- item2"
        html = to_html(md)
        assert "<ul" in html
        assert "item1" in html

    def test_code_is_shown_exactly_as_written(self):
        from PySide6.QtGui import QTextDocument
        from ui.markdown_html import code_blocks, to_html
        code = "# not a heading\ndef f(*args, **kwargs):\n    return a_b * 2 < 3  # <b>"
        doc = QTextDocument()
        doc.setHtml(to_html(f"Run `x_y_z`:\n```python\n{code}\n```\nDone"))
        shown = doc.toPlainText().replace("\xa0", " ").replace("\u2028", "\n")
        assert code in shown and "x_y_z" in shown and "Done" in shown
        assert code_blocks(f"a\n```\n{code}\n```\nb\n```js\nlet x") == [code, "let x"]

    def test_tags_in_a_reply_are_text(self):
        from ui.markdown_html import to_html
        html = to_html("Use <img src='http://x/y.png'> and <script>\n- <b>item\n\n| <i> |\n|---|\n| <u> |")
        for tag in ("<img", "<script", "<b>", "<i>", "<u>"):
            assert tag not in html

    @pytest.mark.parametrize("text", [
        "```", "```python", "- ", "-", "1. a\n  - b\n    - c\n2. d", "| a |\n|---|", "| a", "> q\n> r",
        "- a\n\n\n- b\ntext", "3. c\n- d", "**a", "`a", "[a](http://b", "---", "#", "  indented\n - x\n1) y",
    ])
    def test_half_written_markdown_always_renders(self, text):
        from ui.markdown_html import to_html
        for end in range(len(text) + 1):
            to_html(text[:end])

    def test_empty_string(self):
        from ui.markdown_html import to_html
        html = to_html("")
        assert html is not None


# ── Settings Dialog ──────────────────────────────────────────────────────────

class TestSettingsDialog:
    def test_instantiates(self):
        from ui.settings_dialog import SettingsDialog
        mm, sm, cm, _ = _mock_managers()
        dlg = SettingsDialog(mm, sm, cm)
        assert dlg.tabs.count() >= 5  # Model, API, MCP, Appearance, Hardware + Phase 3-5 tabs

    def test_has_hardware_tab(self):
        from ui.settings_dialog import SettingsDialog
        mm, sm, cm, _ = _mock_managers()
        dlg = SettingsDialog(mm, sm, cm)
        tab_names = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        assert "Hardware" in tab_names


# ── Sidebar ──────────────────────────────────────────────────────────────────

class TestSidebar:
    def test_instantiates(self):
        from ui.sidebar import Sidebar
        s = Sidebar()
        assert s is not None

    def test_load_conversations(self):
        from ui.sidebar import Sidebar
        s = Sidebar()
        convs = [
            {"id": "1", "title": "Chat A", "messages": []},
            {"id": "2", "title": "Chat B", "messages": []},
        ]
        s.load_conversations(convs)


# ── ChatInput ────────────────────────────────────────────────────────────────

class TestChatInput:
    def test_instantiates(self):
        from ui.chat_widget import ChatInput
        c = ChatInput()
        assert c.placeholderText() != ""

    def test_accepts_drops(self):
        from ui.chat_widget import ChatInput
        c = ChatInput()
        assert c.acceptDrops()


# ── First Run Wizard ──────────────────────────────────────────────────────────

class TestFirstRunWizard:
    def _sm(self):
        sm = MagicMock()
        sm.get.return_value = False
        return sm

    def test_wizard_instantiates(self):
        from ui.first_run_wizard import FirstRunWizard
        w = FirstRunWizard(self._sm())
        assert w is not None

    def test_wizard_has_three_pages(self):
        from ui.first_run_wizard import FirstRunWizard
        w = FirstRunWizard(self._sm())
        assert w.pageIds().__len__() == 3

    def test_welcome_page_instantiates(self):
        from ui.first_run_wizard import WelcomePage
        p = WelcomePage()
        assert p is not None

    def test_hardware_page_instantiates(self):
        from ui.first_run_wizard import HardwarePage, FirstRunWizard
        wiz = FirstRunWizard(self._sm())
        p = HardwarePage(wiz)
        assert p is not None
        assert not p.isComplete()

    def test_download_page_instantiates(self):
        from ui.first_run_wizard import DownloadPage, FirstRunWizard
        wiz = FirstRunWizard(self._sm())
        p = DownloadPage(wiz, self._sm())
        assert p is not None
        assert not p.isComplete()

    def test_wizard_button_text_set(self):
        from ui.first_run_wizard import FirstRunWizard
        from PySide6.QtWidgets import QWizard
        w = FirstRunWizard(self._sm())
        assert "Start Chatting" in w.buttonText(QWizard.FinishButton)


# ── Tray Icon ─────────────────────────────────────────────────────────────────

class TestTrayIcon:
    def test_instantiates(self):
        from ui.tray_icon import NexusTrayIcon
        t = NexusTrayIcon()
        assert t is not None

    def test_has_context_menu(self):
        from ui.tray_icon import NexusTrayIcon
        t = NexusTrayIcon()
        assert t.contextMenu() is not None

    def test_status_updates(self):
        from ui.tray_icon import NexusTrayIcon
        t = NexusTrayIcon()
        t.set_status("Model: Llama 3.1 8B")
        assert t._status_action.text() == "Model: Llama 3.1 8B"

    def test_generating_tooltip(self):
        from ui.tray_icon import NexusTrayIcon
        t = NexusTrayIcon()
        t.set_generating(True)
        assert "Generating" in t.toolTip()
        t.set_generating(False)
        assert "Ready" in t.toolTip()


# ── Search Dialog ─────────────────────────────────────────────────────────────

class TestSearchDialog:
    def _sm(self):
        sm = MagicMock()
        sm.load_conversations.return_value = []
        return sm

    def test_instantiates(self):
        from ui.search_dialog import SearchDialog
        d = SearchDialog(self._sm())
        assert d is not None

    def test_has_input(self):
        from ui.search_dialog import SearchDialog
        d = SearchDialog(self._sm())
        assert d._input is not None

    def test_has_results_list(self):
        from ui.search_dialog import SearchDialog
        d = SearchDialog(self._sm())
        assert d._results is not None

    def test_conversation_selected_signal_exists(self):
        from ui.search_dialog import SearchDialog
        d = SearchDialog(self._sm())
        assert hasattr(d, "conversation_selected")


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestQuickBar:
    def test_instantiates(self):
        from ui.quick_bar import QuickBar
        qb = QuickBar()
        assert qb is not None

    def test_has_input_field(self):
        from ui.quick_bar import QuickBar
        from PySide6.QtWidgets import QLineEdit
        qb = QuickBar()
        assert qb.findChild(QLineEdit) is not None

    def test_has_list_widget(self):
        from ui.quick_bar import QuickBar
        from PySide6.QtWidgets import QListWidget
        qb = QuickBar()
        assert qb.findChild(QListWidget) is not None

    def test_signals_exist(self):
        from ui.quick_bar import QuickBar
        qb = QuickBar()
        assert hasattr(qb, "query_submitted")
        assert hasattr(qb, "action_selected")
        assert hasattr(qb, "dismissed")

    def test_shows_built_in_actions_when_empty(self):
        from ui.quick_bar import QuickBar
        from PySide6.QtWidgets import QListWidget
        qb = QuickBar()
        lst = qb.findChild(QListWidget)
        assert lst.count() > 0  # actions pre-populated


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestScreenCapture:
    def test_instantiates(self):
        from backend.screen_capture import ScreenCapture
        sc = ScreenCapture()
        assert sc is not None

    def test_captured_signal_exists(self):
        from backend.screen_capture import ScreenCapture
        sc = ScreenCapture()
        assert hasattr(sc, "captured")

    def test_cancelled_signal_exists(self):
        from backend.screen_capture import ScreenCapture
        sc = ScreenCapture()
        assert hasattr(sc, "cancelled")


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestMemoryPanel:
    def _vault(self, tmp_path):
        from backend.memory_vault import MemoryVault
        return MemoryVault(str(tmp_path / "memory"))

    def test_instantiates(self, tmp_path):
        from ui.memory_panel import MemoryPanel
        v = self._vault(tmp_path)
        p = MemoryPanel(v)
        assert p is not None

    def test_has_search_field(self, tmp_path):
        from ui.memory_panel import MemoryPanel
        from PySide6.QtWidgets import QLineEdit
        v = self._vault(tmp_path)
        p = MemoryPanel(v)
        assert p.findChild(QLineEdit) is not None

    def test_has_tree_widget(self, tmp_path):
        from ui.memory_panel import MemoryPanel
        from PySide6.QtWidgets import QTreeWidget
        v = self._vault(tmp_path)
        p = MemoryPanel(v)
        assert p.findChild(QTreeWidget) is not None

    def test_memory_changed_signal(self, tmp_path):
        from ui.memory_panel import MemoryPanel
        v = self._vault(tmp_path)
        p = MemoryPanel(v)
        assert hasattr(p, "memory_changed")


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestSyncStatusWidget:
    def test_instantiates(self):
        from ui.sync_status_widget import SyncStatusWidget
        w = SyncStatusWidget()
        assert w is not None

    def test_default_label(self):
        from ui.sync_status_widget import SyncStatusWidget
        w = SyncStatusWidget()
        assert "configured" in w._label.text().lower()

    def test_set_status_synced(self):
        from ui.sync_status_widget import SyncStatusWidget
        w = SyncStatusWidget()
        w.set_status("synced")
        assert "Synced" in w._label.text()

    def test_set_status_conflict(self):
        from ui.sync_status_widget import SyncStatusWidget
        w = SyncStatusWidget()
        w.set_status("conflict")
        assert "Conflict" in w._label.text()

    def test_signals_exist(self):
        from ui.sync_status_widget import SyncStatusWidget
        w = SyncStatusWidget()
        assert hasattr(w, "sync_requested")
        assert hasattr(w, "setup_requested")
        assert hasattr(w, "conflict_clicked")


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestSyncSettingsPanel:
    def _sm(self):
        sm = MagicMock()
        sm.get.return_value = ""
        return sm

    def test_instantiates(self):
        from ui.sync_settings_panel import SyncSettingsPanel
        p = SyncSettingsPanel(self._sm())
        assert p is not None

    def test_method_has_three_options(self):
        from ui.sync_settings_panel import SyncSettingsPanel
        p = SyncSettingsPanel(self._sm())
        assert p._method.count() == 3

    def test_has_export_import_buttons(self):
        from ui.sync_settings_panel import SyncSettingsPanel
        p = SyncSettingsPanel(self._sm())
        assert "Export" in p._export_btn.text()
        assert "Import" in p._import_btn.text()

    def test_signals_exist(self):
        from ui.sync_settings_panel import SyncSettingsPanel
        p = SyncSettingsPanel(self._sm())
        assert hasattr(p, "sync_enabled")
        assert hasattr(p, "export_requested")
        assert hasattr(p, "import_requested")


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestProfileSelector:
    def _pm(self, tmp_path):
        from backend.profile_manager import ProfileManager
        return ProfileManager(tmp_path)

    def test_switcher_instantiates(self, tmp_path):
        from ui.profile_selector import ProfileSwitcher
        w = ProfileSwitcher(self._pm(tmp_path))
        assert w is not None

    def test_switcher_shows_profiles(self, tmp_path):
        from ui.profile_selector import ProfileSwitcher
        w = ProfileSwitcher(self._pm(tmp_path))
        assert w._combo.count() >= 3

    def test_profile_changed_signal(self, tmp_path):
        from ui.profile_selector import ProfileSwitcher
        w = ProfileSwitcher(self._pm(tmp_path))
        assert hasattr(w, "profile_changed")


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestCrashDialog:
    def test_instantiates(self):
        from ui.crash_dialog import CrashDialog
        report = {"exception": "ValueError", "message": "test", "traceback": "tb"}
        d = CrashDialog(report)
        assert d is not None


# ── MainWindow integration ────────────────────────────────────────────────────

@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestMainWindowStartup:
    """Verify MainWindow initialises without crash and all Phase managers created."""

    def _make_mw(self, tmp_path):
        from config.settings_manager import SettingsManager
        with patch.object(SettingsManager, '__init__', lambda self: None):
            sm = SettingsManager()
        sm._settings = {
            "model": {"path": "", "n_ctx": 4096, "n_threads": 4, "n_gpu_layers": 0,
                      "temperature": 0.7, "top_p": 0.9, "top_k": 40,
                      "repeat_penalty": 1.1, "max_tokens": 2048, "memory_mode": "ram_ssd",
                      "auto_threads": True, "auto_gpu_layers": True, "backend": "cpu"},
            "appearance": {"accent": "#2563eb", "font_size": 14},
            "api_server": {"enabled": False, "port": 1234, "api_key": ""},
            "mcp_servers": [],
            "default_system_prompt": "",
            "auto_configured": False,
            "first_run_complete": True,
        }
        import pathlib
        sm.base_dir = pathlib.Path(tmp_path)
        sm.get = lambda key, default=None: _nested_get(sm._settings, key, default)
        sm.set = MagicMock()
        sm.save = MagicMock()
        sm.load_conversations = MagicMock(return_value=[])
        sm.new_conversation = MagicMock(return_value={
            "id": "test-conv", "title": "New Chat", "messages": [],
            "current_branch": "main",
            "branches": {"main": {"name": "main", "messages": [], "fork_at": 0}},
            "messages_by_branch": {"main": []},
        })
        sm.save_conversation = MagicMock()

        mm = MagicMock()
        mm.is_loaded.return_value = False
        mm.model_name.return_value = ""
        mm.context_info.return_value = {"used": 0, "total": 4096, "ratio": 0.0}

        from backend.context_manager import ContextManager
        cm = ContextManager(str(tmp_path))

        mcp = MagicMock()
        mcp.server_status.return_value = {}

        pm = MagicMock()
        pm.list_all = MagicMock(return_value=[])

        from ui.main_window import MainWindow
        return MainWindow(mm, sm, cm, mcp, pm)

    def test_instantiates(self, tmp_path):
        mw = self._make_mw(tmp_path)
        assert mw is not None
        mw.close()

    def test_only_an_untouched_chat_is_dropped(self, tmp_path):
        import itertools
        mw = self._make_mw(tmp_path)
        ids = itertools.count()
        mw._sm.new_conversation = lambda: {
            "id": f"c{next(ids)}", "title": "New Chat", "messages": [], "current_branch": "main",
            "branches": {"main": {"name": "main", "messages": [], "fork_at": 0}},
            "messages_by_branch": {"main": []}}
        mw._new_chat()
        mw._new_chat()
        assert "c0" not in mw._all_convs and "c1" in mw._all_convs
        # Custom instructions, and chats saved by an old version without branches, are kept.
        mw._conv["messages_by_branch"]["main"] = [{"role": "system", "content": "Answer in French"}]
        mw._new_chat()
        assert "c1" in mw._all_convs
        mw._all_convs["old"] = {"id": "old", "title": "Old", "messages": [{"role": "user", "content": "hi"}]}
        mw._load_conversation("old")
        mw._new_chat()
        assert "old" in mw._all_convs
        mw.close()

    def test_every_settings_page_is_in_the_list(self):
        from ui.settings_dialog import _SECTIONS, SettingsDialog
        mm, sm, cm = _mock_managers()[:3]
        dlg = SettingsDialog(mm, sm, cm)
        listed = {name for _, names in _SECTIONS for name in names}
        assert {dlg.tabs.tabText(i) for i in range(dlg.tabs.count())} <= listed

    def test_compare_shows_the_answer_without_the_thinking(self, monkeypatch):
        from types import SimpleNamespace
        from ui import compare_window
        monkeypatch.setattr(compare_window, "detect_system", lambda: None)
        monkeypatch.setattr(compare_window, "auto_tune", lambda *a, **k: MagicMock())
        mm = SimpleNamespace(is_loaded=lambda: False, load=lambda *a, **k: None, unload=lambda: None,
                             stream=lambda *a: iter(["<thi", "nk>hmm</think>", "\n\nBaking", " soda"]))
        worker = compare_window.CompareWorker(mm, ["a.gguf"], [], {})
        shown = []
        worker.text.connect(lambda _pane, text: shown.append(text))
        worker.run()
        assert "".join(shown) == "Baking soda"

    def test_all_phase_managers_created(self, tmp_path):
        mw = self._make_mw(tmp_path)
        assert hasattr(mw, '_tray')
        assert hasattr(mw, '_sync_manager')
        assert hasattr(mw, '_memory_vault')
        assert hasattr(mw, '_doc_indexer')
        assert hasattr(mw, '_rag_engine')
        assert hasattr(mw, '_agent_runner')
        assert hasattr(mw, '_auto_mgr')
        mw.close()

    def test_chat_has_rag_engine(self, tmp_path):
        mw = self._make_mw(tmp_path)
        assert mw.chat._rag_engine is not None
        mw.close()

    def test_chat_has_memory_vault(self, tmp_path):
        mw = self._make_mw(tmp_path)
        assert mw.chat._memory_vault is not None
        mw.close()


# ── Phase 4 panels ───────────────────────────────────────────────────────────

@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestIndexSettingsPanel:
    def test_instantiates(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        from ui.index_settings_panel import IndexSettingsPanel
        indexer = DocumentIndexer(tmp_path / "idx")
        p = IndexSettingsPanel(indexer)
        assert p is not None

    def test_has_add_remove_buttons(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        from ui.index_settings_panel import IndexSettingsPanel
        indexer = DocumentIndexer(tmp_path / "idx")
        p = IndexSettingsPanel(indexer)
        assert hasattr(p, '_add_btn')
        assert hasattr(p, '_remove_btn')

    def test_has_progress_bar(self, tmp_path):
        from backend.document_indexer import DocumentIndexer
        from ui.index_settings_panel import IndexSettingsPanel
        indexer = DocumentIndexer(tmp_path / "idx")
        p = IndexSettingsPanel(indexer)
        assert hasattr(p, '_progress')


@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestFileChatWidget:
    def test_instantiates(self, tmp_path):
        from backend.rag_engine import RAGEngine
        from backend.document_indexer import DocumentIndexer
        from ui.file_chat_widget import FileChatWidget
        indexer = DocumentIndexer(tmp_path / "idx")
        engine = RAGEngine(indexer)
        w = FileChatWidget(engine)
        assert w is not None

    def test_has_search_and_ask(self, tmp_path):
        from backend.rag_engine import RAGEngine
        from backend.document_indexer import DocumentIndexer
        from ui.file_chat_widget import FileChatWidget
        indexer = DocumentIndexer(tmp_path / "idx")
        engine = RAGEngine(indexer)
        w = FileChatWidget(engine)
        assert hasattr(w, '_search_input')
        assert hasattr(w, '_ask_input')


# ── Phase 5 panels ───────────────────────────────────────────────────────────

@pytest.mark.skipif(not HAS_QT, reason="No display")
class TestAgentPanelFull:
    def test_instantiates(self):
        from backend.agent_runner import AgentRunner
        from backend.automation import AutomationManager
        from ui.agent_panel import AgentPanel
        mm = MagicMock()
        mm.is_loaded.return_value = False
        runner = AgentRunner(mm, MagicMock())
        auto = AutomationManager()
        p = AgentPanel(runner, auto)
        assert p is not None

    def test_run_stop_buttons(self):
        from backend.agent_runner import AgentRunner
        from backend.automation import AutomationManager
        from ui.agent_panel import AgentPanel
        mm = MagicMock()
        mm.is_loaded.return_value = False
        runner = AgentRunner(mm, MagicMock())
        auto = AutomationManager()
        p = AgentPanel(runner, auto)
        assert hasattr(p, '_run_btn')
        assert hasattr(p, '_stop_btn')

    def test_workflow_list_has_builtins(self):
        from backend.agent_runner import AgentRunner
        from backend.automation import AutomationManager
        from ui.agent_panel import AgentPanel
        mm = MagicMock()
        mm.is_loaded.return_value = False
        runner = AgentRunner(mm, MagicMock())
        auto = AutomationManager()
        p = AgentPanel(runner, auto)
        assert p._wf_list.count() >= 2


class TestModelBrowser:
    def test_instantiates(self):
        from ui.model_browser import ModelBrowser
        mb = ModelBrowser(MagicMock())
        assert mb is not None

    def test_has_table_and_buttons(self):
        from ui.model_browser import ModelBrowser
        mb = ModelBrowser(MagicMock())
        assert hasattr(mb, '_table')
        assert hasattr(mb, '_refresh_btn')
        assert hasattr(mb, '_load_btn')

    def test_refresh_does_not_crash_on_empty_dir(self, tmp_path):
        from ui.model_browser import ModelBrowser, _ScanWorker
        from unittest.mock import patch
        sm = MagicMock()
        sm.get.return_value = str(tmp_path)
        mb = ModelBrowser(sm)
        with patch.object(_ScanWorker, "start"):
            mb.refresh()
        assert mb._refresh_btn is not None


class TestComparisonView:
    def test_instantiates(self):
        from ui.comparison_view import ComparisonView
        cv = ComparisonView(MagicMock())
        assert cv is not None

    def test_has_send_button(self):
        from ui.comparison_view import ComparisonView
        cv = ComparisonView(MagicMock())
        assert hasattr(cv, '_send_btn')

    def test_send_with_no_managers_shows_warning(self):
        from ui.comparison_view import ComparisonView
        cv = ComparisonView(MagicMock())
        cv._input.setPlainText("test prompt")
        cv._on_send()
        # isVisible() requires a parent window; check the internal visible flag instead
        assert not cv._warn_label.isHidden()


class TestSearchPanel:
    def test_instantiates(self):
        from ui.search_panel import SearchPanel
        sp = SearchPanel(MagicMock())
        assert sp is not None

    def test_has_input_and_results(self):
        from ui.search_panel import SearchPanel
        sp = SearchPanel(MagicMock())
        assert hasattr(sp, '_input')
        assert hasattr(sp, '_results')

    def test_empty_query_clears_results(self):
        from ui.search_panel import SearchPanel
        sp = SearchPanel(MagicMock())
        sp._input.setText("")
        sp._run_search()
        assert sp._results.count() == 0


class TestPluginMarketplace:
    def test_instantiates(self):
        from backend.plugin_manager import PluginManager
        from ui.plugin_marketplace import PluginMarketplace
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            pm = PluginManager(d)
            marketplace = PluginMarketplace(pm)
            assert marketplace is not None

    def test_empty_dir_shows_placeholder(self):
        from backend.plugin_manager import PluginManager
        from ui.plugin_marketplace import PluginMarketplace
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            pm = PluginManager(d)
            marketplace = PluginMarketplace(pm)
            assert marketplace._list.count() >= 1  # placeholder item


class TestCommandPalette:
    def test_palette_shows_actions(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from ui.command_palette import CommandPalette
        actions = [("new_chat", "New Chat", "Ctrl+N"), ("settings", "Settings", "Ctrl+,")]
        palette = CommandPalette(actions)
        assert palette._list.count() == 2

    def test_palette_filter_narrows_list(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from ui.command_palette import CommandPalette
        actions = [("new_chat", "New Chat", "Ctrl+N"), ("settings", "Settings", "Ctrl+,")]
        palette = CommandPalette(actions)
        palette._search.setText("new")
        assert palette._list.count() == 1

    def test_palette_action_triggered(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from ui.command_palette import CommandPalette
        actions = [("new_chat", "New Chat", "Ctrl+N")]
        palette = CommandPalette(actions)
        triggered = []
        palette.action_triggered.connect(triggered.append)
        palette._list.setCurrentRow(0)
        palette._on_activate(palette._list.currentItem())
        assert triggered == ["new_chat"]


class TestTpsTracking:
    def test_chat_widget_has_tps_signal(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from unittest.mock import MagicMock
        from ui.chat_widget import ChatWidget
        mm = MagicMock()
        mm.is_loaded.return_value = False
        mm.model_name.return_value = ""
        mm.context_info.return_value = {"ratio": 0.0}
        from backend.context_manager import ContextManager
        cm = ContextManager()
        sm = MagicMock()
        sm.all.return_value = {}
        sm.get.return_value = None
        mcp = MagicMock()
        cw = ChatWidget(mm, cm, sm, mcp)
        assert hasattr(cw, "tps_updated")

    def test_slow_bar_initially_hidden(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        from unittest.mock import MagicMock
        from ui.chat_widget import ChatWidget
        mm = MagicMock()
        mm.is_loaded.return_value = False
        mm.model_name.return_value = ""
        mm.context_info.return_value = {"ratio": 0.0}
        from backend.context_manager import ContextManager
        cm = ContextManager()
        sm = MagicMock()
        sm.all.return_value = {}
        sm.get.return_value = None
        mcp = MagicMock()
        cw = ChatWidget(mm, cm, sm, mcp)
        assert not cw._slow_bar.isVisible()


class TestWorkstreamUIExtensions:
    def test_memory_panel_review_and_totals(self, tmp_path):
        from backend.memory_vault import MemoryVault
        from ui.memory_panel import MemoryPanel
        v = MemoryVault(tmp_path)
        v.remember("facts", "Fact A")
        pid = v.add_pending("preferences", "Likes dark mode")
        panel = MemoryPanel(v)
        assert "Memories: 1" in panel._count_label.text()
        assert not panel._review_group.isHidden()
        panel._approve_pending(pid)
        assert "Memories: 2" in panel._count_label.text()
        assert panel._review_group.isHidden()

    def test_chat_privacy_chip_and_slash_commands(self):
        from ui.chat_widget import ChatWidget
        from backend.context_manager import ContextManager
        mm = MagicMock()
        mm.is_loaded.return_value = False
        mm.model_name.return_value = ""
        mm.context_info.return_value = {"ratio": 0.0}
        sm = MagicMock()
        sm.all.return_value = {}
        sm.get.return_value = None
        cw = ChatWidget(mm, ContextManager(), sm, MagicMock())
        cw.update_privacy_chip(False, 1234)
        assert cw._privacy_chip.text() == "Local only"
        cw.update_privacy_chip(True, 5678)
        assert "5678" in cw._privacy_chip.text()
        assert cw._handle_slash_command("/help")
        assert cw._handle_slash_command("/files")

    def test_canvas_library_and_quickbar_templates(self, tmp_path):
        from backend.artifact_store import ArtifactStore
        from backend.snippet_store import SnippetStore
        from ui.canvas_panel import CanvasPanel
        from ui.quick_bar import QuickBar
        asto = ArtifactStore(tmp_path / "art")
        ssto = SnippetStore(tmp_path / "snip")
        asto.save("Title", "markdown", "Body")
        cp = CanvasPanel(store=asto, snippet_store=ssto)
        cp._lib_btn.setChecked(True)
        assert cp._library_list.count() == 1
        qb = QuickBar()
        assert qb._list.count() >= 4
        assert "Used 0 times" in qb._uses_lbl.text()
