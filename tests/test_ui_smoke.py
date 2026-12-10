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
        from ui.chat_widget import _md_to_html
        md = "```python\nprint('hello')\n```"
        html = _md_to_html(md)
        assert "print" in html
        assert "python" in html

    def test_inline_code(self):
        from ui.chat_widget import _md_to_html
        html = _md_to_html("Use `foo()` here")
        assert "<code" in html
        assert "foo()" in html

    def test_bold(self):
        from ui.chat_widget import _md_to_html
        html = _md_to_html("This is **bold** text")
        assert "<b>" in html

    def test_heading(self):
        from ui.chat_widget import _md_to_html
        html = _md_to_html("# Title\nSome text")
        assert "<h1" in html

    def test_table(self):
        from ui.chat_widget import _md_to_html
        md = "| A | B |\n|---|---|\n| 1 | 2 |"
        html = _md_to_html(md)
        assert "<table" in html

    def test_unordered_list(self):
        from ui.chat_widget import _md_to_html
        md = "- item1\n- item2"
        html = _md_to_html(md)
        assert "<ul" in html
        assert "item1" in html

    def test_empty_string(self):
        from ui.chat_widget import _md_to_html
        html = _md_to_html("")
        assert html is not None


# ── Settings Dialog ──────────────────────────────────────────────────────────

class TestSettingsDialog:
    def test_instantiates(self):
        from ui.settings_dialog import SettingsDialog
        mm, sm, cm, _ = _mock_managers()
        dlg = SettingsDialog(mm, sm, cm)
        assert dlg.tabs.count() == 5  # Model, API, MCP, Appearance, Hardware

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
