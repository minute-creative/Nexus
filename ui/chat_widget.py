"""Main chat surface: welcome screen, markdown stream, async KV/inference, composer."""
import base64
import json
import os
import re
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QThread,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QKeyEvent,
    QKeySequence,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from backend.context_manager import ContextManager, for_template
from backend.model_manager import InferenceWorker, THINKING_MODES, apply_thinking_mode, split_thinking
from backend.persona_engine import inject_into_messages
from backend.transcriber import SUPPORTED_EXTS, TranscribeWorker
from backend.win_notifications import send_toast, should_notify

# ── Syntax highlighting (single-pass tokenizer) ──────────────────────────────

_CLR = {
    "keyword": "#c792ea",
    "string": "#c3e88d",
    "comment": "#6b7280",
    "number": "#f78c6c",
}

_KW_MAP = {
    "python": (
        "def", "class", "import", "from", "return", "if", "elif", "else",
        "for", "while", "try", "except", "finally", "with", "as", "pass",
        "break", "continue", "lambda", "yield", "async", "await", "True",
        "False", "None", "and", "or", "not", "in", "is",
    ),
    "javascript": (
        "function", "const", "let", "var", "return", "if", "else", "for",
        "while", "try", "catch", "finally", "class", "import", "export",
        "from", "async", "await", "new", "this", "typeof", "instanceof",
        "true", "false", "null", "undefined",
    ),
    "typescript": (
        "function", "const", "let", "var", "return", "if", "else", "for",
        "while", "try", "catch", "finally", "class", "import", "export",
        "from", "async", "await", "new", "this", "typeof", "interface",
        "type", "enum", "true", "false", "null", "undefined",
    ),
    "bash": (
        "if", "then", "else", "fi", "for", "do", "done", "while", "case",
        "esac", "function", "return", "echo", "export", "source", "cd",
        "ls", "mkdir", "rm", "cp", "mv",
    ),
}

_KW_SETS = {k: set(v) for k, v in _KW_MAP.items()}
_RE_TOKEN_HASH = re.compile(
    r'(?P<comment>#[^\n]*)'
    r'|(?P<dstr>"(?:[^"\\]|\\.)*")'
    r"|(?P<sstr>'(?:[^'\\]|\\.)*')"
    r'|(?P<num>\b\d+(?:\.\d+)?\b)'
    r'|(?P<ident>\b[A-Za-z_][A-Za-z0-9_]*\b)'
)
_RE_TOKEN_SLASH = re.compile(
    r'(?P<block_comment>/\*.*?\*/)'
    r'|(?P<comment>//[^\n]*)'
    r'|(?P<dstr>"(?:[^"\\]|\\.)*")'
    r"|(?P<sstr>'(?:[^'\\]|\\.)*')"
    r'|(?P<num>\b\d+(?:\.\d+)?\b)'
    r'|(?P<ident>\b[A-Za-z_][A-Za-z0-9_]*\b)',
    re.DOTALL,
)
_RE_TOKEN_GENERIC = re.compile(
    r'(?P<dstr>"(?:[^"\\]|\\.)*")'
    r"|(?P<sstr>'(?:[^'\\]|\\.)*')"
    r'|(?P<num>\b\d+(?:\.\d+)?\b)'
    r'|(?P<ident>\b[A-Za-z_][A-Za-z0-9_]*\b)'
)


def _highlight(code: str, lang: str) -> str:
    lang = lang.lower().strip()
    h = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    kw_set = _KW_SETS.get(lang, set())
    if lang in ("python", "bash", ""):
        pat = _RE_TOKEN_HASH
    elif lang in ("javascript", "typescript", "java", "c", "cpp", "go", "rust"):
        pat = _RE_TOKEN_SLASH
    else:
        pat = _RE_TOKEN_GENERIC

    def _repl(m):
        kind = m.lastgroup
        txt = m.group(0)
        if kind in ("comment", "block_comment"):
            return f'<span style="color:{_CLR["comment"]}">{txt}</span>'
        if kind in ("dstr", "sstr"):
            return f'<span style="color:{_CLR["string"]}">{txt}</span>'
        if kind == "num":
            return f'<span style="color:{_CLR["number"]}">{txt}</span>'
        if kind == "ident" and txt in kw_set:
            return f'<span style="color:{_CLR["keyword"]};font-weight:bold">{txt}</span>'
        return txt

    h = pat.sub(_repl, h)
    return h.replace("\n", "<br>").replace("  ", "&nbsp;&nbsp;")


_RE_CODE_BLOCK = re.compile(r"```(\w*)\n(.*?)```", re.DOTALL)
_RE_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_RE_BOLD_ITALIC = re.compile(r"\*\*\*(.+?)\*\*\*")
_RE_BOLD = re.compile(r"\*\*(.+?)\*\*")
_RE_ITALIC = re.compile(r"\*(.+?)\*")
_RE_H3 = re.compile(r"^#{3}\s+(.+)$", re.MULTILINE)
_RE_H2 = re.compile(r"^#{2}\s+(.+)$", re.MULTILINE)
_RE_H1 = re.compile(r"^#{1}\s+(.+)$", re.MULTILINE)
_RE_HR = re.compile(r"^---$", re.MULTILINE)
_RE_TABLE = re.compile(r"(\|.+\|\n)+")
_RE_TABLE_SEP = re.compile(r"^\|[-| ]+\|$")
_RE_UL = re.compile(r"((?:^[-*]\s+.+$\n?)+)", re.MULTILINE)
_RE_UL_ITEMS = re.compile(r"^[-*]\s+(.+)$", re.MULTILINE)
_RE_OL = re.compile(r"((?:^\d+\.\s+.+$\n?)+)", re.MULTILINE)
_RE_OL_ITEMS = re.compile(r"^\d+\.\s+(.+)$", re.MULTILINE)
_RE_DOUBLE_NL = re.compile(r"\n{2,}")


def _md_to_html(text: str) -> str:
    def _code_block(m):
        lang, code = m.group(1) or "", m.group(2)
        hl = _highlight(code, lang)
        lb = f'<span style="color:#9CA0B6;font-size:11px;font-weight:600">{lang or "code"}</span>'
        return (
            '<div style="background:#07080D;border:1px solid #212332;border-radius:10px;margin:8px 0;padding:0">'
            f'<div style="background:#181A25;padding:5px 12px;border-bottom:1px solid #212332">{lb}</div>'
            '<pre style="margin:0;padding:12px;font-family:\'Cascadia Code\',Consolas,monospace;font-size:13px;'
            f'line-height:1.5;overflow-x:auto;white-space:pre-wrap">{hl}</pre></div>'
        )

    text = _RE_CODE_BLOCK.sub(_code_block, text)
    text = _RE_INLINE_CODE.sub(
        r'<code style="background:#181A25;border:1px solid #212332;border-radius:4px;'
        r'padding:1px 5px;font-family:Consolas,monospace;font-size:12px;color:#67E8F9">\1</code>',
        text,
    )
    text = _RE_BOLD_ITALIC.sub(r"<b><em>\1</em></b>", text)
    text = _RE_BOLD.sub(r"<b>\1</b>", text)
    text = _RE_ITALIC.sub(r"<em>\1</em>", text)
    text = _RE_H3.sub(r'<h3 style="margin:12px 0 4px">\1</h3>', text)
    text = _RE_H2.sub(r'<h2 style="margin:14px 0 6px">\1</h2>', text)
    text = _RE_H1.sub(r'<h1 style="margin:16px 0 8px">\1</h1>', text)
    text = _RE_HR.sub('<hr style="border:none;border-top:1px solid #212332;margin:12px 0">', text)

    def _table(m):
        rows = m.group(0).strip().split("\n")
        html = '<table style="border-collapse:collapse;width:100%;margin:8px 0">'
        for i, row in enumerate(rows):
            if _RE_TABLE_SEP.match(row.strip()):
                continue
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            tag = "th" if i == 0 else "td"
            st = "background:#181A25;font-weight:600" if i == 0 else "background:#0B0B10"
            style = f'style="border:1px solid #212332;padding:6px 12px;text-align:left;{st}"'
            html += "<tr>" + "".join(f"<{tag} {style}>{c}</{tag}>" for c in cells) + "</tr>"
        return html + "</table>"

    text = _RE_TABLE.sub(_table, text)

    def _ul(m):
        items = _RE_UL_ITEMS.findall(m.group(0))
        return (
            '<ul style="margin:4px 0;padding-left:20px">'
            + "".join(f'<li style="margin:2px 0">{i}</li>' for i in items)
            + "</ul>"
        )

    text = _RE_UL.sub(_ul, text)

    def _ol(m):
        items = _RE_OL_ITEMS.findall(m.group(0))
        return (
            '<ol style="margin:4px 0;padding-left:20px">'
            + "".join(f'<li style="margin:2px 0">{i}</li>' for i in items)
            + "</ol>"
        )

    text = _RE_OL.sub(_ol, text)
    text = _RE_DOUBLE_NL.sub("</p><p>", text)
    text = text.replace("\n", "<br>")
    return f'<p style="margin:0;line-height:1.6">{text}</p>'


# ── Effort / model popover ───────────────────────────────────────────────────

_EFFORT_LEVELS = [
    ("low", "Quick", "Fastest answers"),
    ("medium", "Balanced", "Good speed and depth"),
    ("high", "Thorough", "Recommended default depth"),
    ("max", "Deep", "Maximum thinking depth"),
]


class _PopoverMenu(QFrame):
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setProperty("class", "popover")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(shadow)

    def focusOutEvent(self, event):
        self.close()
        self.closed.emit()
        super().focusOutEvent(event)


class _PickerOption(QPushButton):
    def __init__(self, label: str, desc: str = "", checked: bool = False, parent=None):
        super().__init__(parent)
        self.setProperty("class", "nav-item")
        self.setFixedHeight(38)
        self.setCursor(Qt.PointingHandCursor)
        self._label = label
        self._desc = desc
        self._checked = checked
        self._update_text()

    def _update_text(self):
        check = "  [Active]" if self._checked else ""
        self.setText(f"{self._label}{check}")
        if self._desc:
            self.setToolTip(self._desc)

    def set_checked(self, checked: bool):
        self._checked = checked
        self._update_text()


class ModelEffortPopover(_PopoverMenu):
    model_selected = Signal(str)
    effort_selected = Signal(str)

    def __init__(
        self,
        models: list,
        current_model: str,
        current_effort: str,
        parent=None,
        user_models: list[dict] | None = None,
    ):
        super().__init__(parent)
        self.setFixedWidth(310)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 12, 10, 12)
        layout.setSpacing(4)

        if models:
            lbl = QLabel("AI MODEL")
            lbl.setProperty("class", "section-title")
            layout.addWidget(lbl)
            for m in models:
                btn = _PickerOption(m, checked=(m == current_model))
                btn.clicked.connect(lambda _, name=m: self._pick_model(name))
                layout.addWidget(btn)

            sep = QFrame()
            sep.setFrameShape(QFrame.HLine)
            layout.addWidget(sep)

        if user_models:
            lbl_u = QLabel("YOUR MODELS")
            lbl_u.setProperty("class", "section-title")
            layout.addWidget(lbl_u)
            for um in user_models:
                uname = um.get("name", "")
                if not uname:
                    continue
                btn = _PickerOption(uname, checked=(uname == current_model))
                btn.clicked.connect(lambda _, name=uname: self._pick_model(name))
                layout.addWidget(btn)

            sep_u = QFrame()
            sep_u.setFrameShape(QFrame.HLine)
            layout.addWidget(sep_u)

        lbl_e = QLabel("RESPONSE DEPTH")
        lbl_e.setProperty("class", "section-title")
        layout.addWidget(lbl_e)

        desc = QLabel("Deeper thinking gives more careful answers but takes slightly longer.")
        desc.setProperty("class", "muted")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self._effort_btns = {}
        for key, label, tip in _EFFORT_LEVELS:
            btn = _PickerOption(label, tip, checked=(key == current_effort))
            btn.clicked.connect(lambda _, k=key: self._pick_effort(k))
            self._effort_btns[key] = btn
            layout.addWidget(btn)

    def _pick_model(self, name: str):
        self.model_selected.emit(name)
        self.close()

    def _pick_effort(self, key: str):
        for k, btn in self._effort_btns.items():
            btn.set_checked(k == key)
        self.effort_selected.emit(key)
        self.close()


class ModelEffortPicker(QWidget):
    effort_changed = Signal(str)
    model_switch_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_effort = "high"
        self._current_model = ""
        self._models = []
        self._user_models: list[dict] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._btn = QPushButton()
        self._btn.setProperty("class", "chip")
        self._btn.setCursor(Qt.PointingHandCursor)
        self._btn.setFixedHeight(32)
        self._btn.setAccessibleName("Choose AI model and response depth")
        self._btn.clicked.connect(self._show_popover)
        layout.addWidget(self._btn)
        layout.addStretch()
        self._update_label()

    def _update_label(self):
        model = self._current_model or "No model"
        effort_names = {
            "low": "Quick",
            "medium": "Balanced",
            "high": "Thorough",
            "max": "Deep",
        }
        eff = effort_names.get(self._current_effort, "Thorough")
        self._btn.setText(f"{model}  |  Depth: {eff}")

    def set_model(self, name: str):
        self._current_model = name
        self._update_label()

    def set_models(self, models: list):
        self._models = models

    def set_user_models(self, adapters: list[dict]):
        self._user_models = list(adapters) if isinstance(adapters, list) else []

    def current_effort(self) -> str:
        return self._current_effort

    def set_effort(self, effort: str):
        self._current_effort = effort
        self._update_label()

    def _show_popover(self):
        pop = ModelEffortPopover(
            self._models,
            self._current_model,
            self._current_effort,
            self,
            user_models=self._user_models,
        )
        pop.model_selected.connect(self._on_model_selected)
        pop.effort_selected.connect(self._on_effort_selected)
        pos = self._btn.mapToGlobal(QPoint(0, -pop.sizeHint().height() - 4))
        pop.move(pos)
        pop.show()

    def _on_model_selected(self, name: str):
        self._current_model = name
        self._update_label()
        self.model_switch_requested.emit(name)

    def _on_effort_selected(self, key: str):
        self._current_effort = key
        self._update_label()
        self.effort_changed.emit(key)


class ThinkingBar(ModelEffortPicker):
    mode_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.effort_changed.connect(self.mode_changed.emit)
        self.set_effort("high")

    def current_mode(self) -> str:
        return self.current_effort()

    def set_mode(self, mode: str):
        self.set_effort(mode)


# ── MCP tool approval dialog ─────────────────────────────────────────────────

class ToolApprovalDialog(QDialog):
    def __init__(self, server: str, tool: str, args: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tool Permission")
        self.resize(480, 300)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        v.addWidget(QLabel(f"Tool provider <b>{server}</b> wants to run: <code>{tool}</code>"))
        body = QTextEdit()
        body.setReadOnly(True)
        body.setPlainText(json.dumps(args, indent=2))
        body.setProperty("class", "mono")
        v.addWidget(body)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("Allow")
        btns.button(QDialogButtonBox.Cancel).setText("Deny")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        v.addWidget(btns)


# ── System prompt dialog ──────────────────────────────────────────────────────

class SystemPromptDialog(QDialog):
    def __init__(self, current: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chat Instructions")
        self.resize(500, 320)
        v = QVBoxLayout(self)
        v.setSpacing(8)
        v.addWidget(QLabel("Custom instructions for this conversation:"))
        self._edit = QTextEdit()
        self._edit.setPlainText(current)
        self._edit.setPlaceholderText("Leave blank for default instructions...")
        v.addWidget(self._edit)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        v.addWidget(btns)

    def value(self) -> str:
        return self._edit.toPlainText().strip()


# ── Message bubble ────────────────────────────────────────────────────────────

class MessageBubble(QFrame):
    edit_requested = Signal(str, int)
    regenerate_requested = Signal(int)
    speak_requested = Signal(str)
    transform_requested = Signal(str, str)

    def __init__(self, role: str, msg_index: int = -1, parent=None):
        super().__init__(parent)
        self.role = role
        self.msg_index = msg_index
        self._text_parts: list[str] = []
        self._think_parts: list[str] = []
        self._pending_render = False
        self._pending_think_render = False
        self._setup_ui()

    @property
    def _full_text(self) -> str:
        return "".join(self._text_parts)

    @_full_text.setter
    def _full_text(self, value: str):
        self._text_parts = [value] if value else []

    @property
    def _think_text(self) -> str:
        return "".join(self._think_parts)

    def _setup_ui(self):
        self.setProperty("class", "turn-row")
        self.think_container = QWidget()
        self.think_container.setVisible(False)
        self.btn_think = QPushButton("> Show reasoning")
        self.think_browser = QTextBrowser()
        self.img_label = QLabel()
        self.img_label.setVisible(False)
        self._syncing_height = False
        self.content = QTextBrowser()
        self.content.setOpenExternalLinks(True)
        self.content.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content.setStyleSheet("background:transparent;border:none;")
        self.content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.content.document().documentLayout().documentSizeChanged.connect(self._sync_doc_height)

        if self.role == "user":
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 4, 0, 4)
            outer.setSpacing(4)

            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addStretch(1)

            card = QFrame()
            card.setProperty("class", "bubble-user")
            card.setMaximumWidth(640)
            card.setMinimumWidth(140)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 11, 16, 11)
            cl.setSpacing(6)
            cl.addWidget(self.img_label)
            cl.addWidget(self.content)
            row.addWidget(card)
            outer.addLayout(row)

            meta = QHBoxLayout()
            meta.setContentsMargins(0, 0, 4, 0)
            meta.setSpacing(6)
            meta.addStretch(1)
            role_label = QLabel("You")
            role_label.setProperty("class", "muted")
            meta.addWidget(role_label)
            btn_edit = QPushButton("Edit")
            btn_edit.setProperty("class", "ghost")
            btn_edit.setFixedHeight(22)
            btn_edit.setAccessibleName("Edit this message")
            btn_edit.setCursor(Qt.PointingHandCursor)
            btn_edit.clicked.connect(lambda: self.edit_requested.emit(self._full_text, self.msg_index))
            meta.addWidget(btn_edit)
            outer.addLayout(meta)
            return

        # Assistant turn: left G4 Capsule avatar + prose column + bottom action bar
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 8, 0, 8)
        outer.setSpacing(12)

        from ui.app_icon import create_pixmap
        avatar_col = QVBoxLayout()
        avatar_col.setContentsMargins(0, 2, 0, 0)
        avatar = QLabel()
        avatar.setPixmap(create_pixmap(28))
        avatar.setFixedSize(28, 28)
        avatar.setStyleSheet("background:transparent;")
        avatar_col.addWidget(avatar)
        avatar_col.addStretch(1)
        outer.addLayout(avatar_col)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        role_label = QLabel("MiniKeep.ai")
        role_label.setProperty("class", "role-ai")
        hdr.addWidget(role_label)
        hdr.addStretch()
        col.addLayout(hdr)

        # Collapsible thinking notes
        tl = QVBoxLayout(self.think_container)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(4)
        self.btn_think.setProperty("class", "think-toggle")
        self.btn_think.setCheckable(True)
        self.btn_think.setAccessibleName("Toggle assistant reasoning notes")
        self.btn_think.setCursor(Qt.PointingHandCursor)
        self.btn_think.clicked.connect(self._toggle_think)
        tl.addWidget(self.btn_think)

        self.think_browser.setProperty("class", "think-box")
        self.think_browser.setVisible(False)
        self.think_browser.setMaximumHeight(200)
        tl.addWidget(self.think_browser)
        col.addWidget(self.think_container)

        col.addWidget(self.img_label)
        col.addWidget(self.content)

        self.note = QLabel()
        self.note.setProperty("class", "muted")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.PlainText)
        self.note.setVisible(False)
        col.addWidget(self.note)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 2, 0, 0)
        actions.setSpacing(4)

        btn_copy = QPushButton("Copy")
        btn_copy.setProperty("class", "ghost")
        btn_copy.setFixedHeight(24)
        btn_copy.setAccessibleName("Copy reply text")
        btn_copy.setCursor(Qt.PointingHandCursor)
        btn_copy.clicked.connect(self._copy)
        actions.addWidget(btn_copy)

        btn_regen = QPushButton("Retry")
        btn_regen.setProperty("class", "ghost")
        btn_regen.setFixedHeight(24)
        btn_regen.setAccessibleName("Regenerate reply")
        btn_regen.setCursor(Qt.PointingHandCursor)
        btn_regen.clicked.connect(lambda: self.regenerate_requested.emit(self.msg_index))
        actions.addWidget(btn_regen)

        self.btn_speak = QPushButton("Read")
        self.btn_speak.setProperty("class", "ghost")
        self.btn_speak.setFixedHeight(24)
        self.btn_speak.setToolTip("Read aloud")
        self.btn_speak.setAccessibleName("Read reply aloud")
        self.btn_speak.setCursor(Qt.PointingHandCursor)
        self.btn_speak.clicked.connect(lambda: self.speak_requested.emit(self._full_text))
        actions.addWidget(self.btn_speak)

        for action_key, action_label in [
            ("shorter", "Shorter"),
            ("longer", "More detail"),
            ("continue", "Continue"),
        ]:
            btn = QPushButton(action_label)
            btn.setProperty("class", "ghost")
            btn.setFixedHeight(24)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda checked=False, k=action_key: self.transform_requested.emit(k, self._full_text)
            )
            actions.addWidget(btn)
        actions.addStretch(1)
        col.addLayout(actions)
        outer.addLayout(col, 1)

    def _sync_doc_height(self, _size=None):
        if getattr(self, "_syncing_height", False):
            return
        self._syncing_height = True
        try:
            doc = self.content.document()
            if self.role == "user":
                ideal = doc.idealWidth() + 18
                target_w = min(600, max(120, int(ideal)))
                if self.content.minimumWidth() != target_w:
                    self.content.setFixedWidth(target_w)
            h = int(doc.size().height()) + 8
            self.content.setFixedHeight(max(26, h))
        finally:
            self._syncing_height = False

    def _toggle_think(self, checked: bool):
        self.think_browser.setVisible(checked)
        self.btn_think.setText("v Hide reasoning" if checked else "> Show reasoning")

    def _copy(self):
        QApplication.clipboard().setText(self._full_text)

    def _ensure_render_timer(self):
        if not hasattr(self, "_render_timer"):
            self._render_timer = QTimer(self)
            self._render_timer.setInterval(50)
            self._render_timer.timeout.connect(self._flush_render)

    def set_full_text(self, text: str):
        self._text_parts = [text] if text else []
        self.content.setHtml(_md_to_html(self._full_text))

    def append_text(self, token: str):
        self._text_parts.append(token)
        self._pending_render = True
        self._ensure_render_timer()
        if not self._render_timer.isActive():
            self._render_timer.start()

    def flush_render(self):
        self._flush_render()

    def _flush_render(self):
        if self._pending_render:
            self.content.setHtml(_md_to_html(self._full_text))
            self._pending_render = False
        if self._pending_think_render:
            self.think_browser.setPlainText(self._think_text)
            self._pending_think_render = False
        if hasattr(self, "_render_timer"):
            self._render_timer.stop()

    def append_think(self, token: str):
        self._think_parts.append(token)
        self.think_container.setVisible(True)
        self._pending_think_render = True
        self._ensure_render_timer()
        if not self._render_timer.isActive():
            self._render_timer.start()

    def set_think_text(self, text: str):
        if not text:
            return
        self._think_parts = [text]
        self.think_container.setVisible(True)
        self.think_browser.setPlainText(text)

    def set_sources(self, names: list[str]):
        """Name the files that went into this reply."""
        if names:
            self.note.setText("Files read for this answer: " + ", ".join(names))
            self.note.setVisible(True)

    def mark_interrupted(self):
        before = self.note.text()
        self.note.setText((before + "\n" if before else "") + "This reply was cut off by an error. Use Retry to ask again.")
        self.note.setVisible(True)

    def set_image(self, path: str):
        pix = QPixmap(path)
        if not pix.isNull():
            pix = pix.scaledToWidth(360, Qt.SmoothTransformation)
            self.img_label.setPixmap(pix)
            self.img_label.setVisible(True)

    def set_image_bytes(self, data: bytes):
        pix = QPixmap()
        if pix.loadFromData(data):
            pix = pix.scaledToWidth(360, Qt.SmoothTransformation)
            self.img_label.setPixmap(pix)
            self.img_label.setVisible(True)


_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


# ── Background workers ────────────────────────────────────────────────────────

class AutoTitleWorker(QThread):
    title_ready = Signal(str)

    def __init__(self, model_manager, messages, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._messages = messages

    def run(self):
        try:
            snippet = [m for m in self._messages[:6] if m.get("role") in ("user", "assistant")]
            prompt = [
                {
                    "role": "system",
                    "content": "You are a title generator. Reply with ONLY a short title of 3-6 words. No punctuation at the end. No quotes.",
                },
            ] + snippet + [
                {"role": "user", "content": "Title for this conversation (3-6 words, no punctuation):"}
            ]
            gen = {"max_tokens": 16, "temperature": 0.3, "top_p": 0.9, "top_k": 20, "repeat_penalty": 1.0}
            prompt = apply_thinking_mode(for_template(prompt), "low", self._mm.model_name())
            result = self._mm.complete_background(prompt, gen)
            # A reasoning model can spend the whole limit thinking and never reach a title.
            title = split_thinking(result)[0].strip('"').strip("'").rstrip(".")[:60]
        except Exception:
            title = ""
        self.title_ready.emit(title or self._first_words())

    def _first_words(self) -> str:
        first = next((m["content"] for m in self._messages if m.get("role") == "user"), "")
        return first[:50].strip().split("\n")[0] if isinstance(first, str) else ""


class _PrepareTurnWorker(QThread):
    """Encodes image attachments, compresses context, and loads KV off the UI thread."""

    ready = Signal(list, list, bool, list)  # prompt, history with the question, compressed, files read
    notice = Signal(str)

    def __init__(
        self,
        mm,
        cm: ContextManager,
        sm,
        conv_id: str,
        branch: str,
        history: list,
        user_text: str,
        pending_image: str | None,
        memory_vault=None,
        rag_engine=None,
        user_msg: dict | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._user_msg = user_msg
        self._mm = mm
        self._cm = cm
        self._sm = sm
        self._conv_id = conv_id
        self._branch = branch
        self._history = list(history)
        self._user_text = user_text
        self._pending_image = pending_image
        self._memory_vault = memory_vault
        self._rag_engine = rag_engine

    def run(self):
        text = self._user_text
        if self._user_msg is not None:
            user_msg = self._user_msg
        elif self._pending_image:
            try:
                p = Path(self._pending_image)
                ext = p.suffix.lower().lstrip(".")
                mime = {
                    "jpg": "image/jpeg",
                    "jpeg": "image/jpeg",
                    "png": "image/png",
                    "gif": "image/gif",
                    "webp": "image/webp",
                }.get(ext, "image/png")
                b64 = base64.b64encode(p.read_bytes()).decode()
            except Exception:
                mime, b64 = "image/png", ""
            display = text or "What is in this image?"
            user_msg = {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                    {"type": "text", "text": display},
                ],
            }
        else:
            user_msg = {"role": "user", "content": text}

        base_history = self._history + [user_msg]
        prompt_msgs = list(base_history)
        compressed = False
        try:
            if self._cm.should_compress(self._mm, messages=prompt_msgs):
                shorter = self._cm.compress(
                    prompt_msgs, self._mm, self._sm.all(), key=(self._conv_id, self._branch))
                compressed = len(shorter) < len(prompt_msgs)
                prompt_msgs = shorter
        except Exception as e:
            self.notice.emit(f"Older messages could not be summarized: {e}")

        # Inject persona / memory / RAG transiently for prompt only (not persisted into history)
        persona = self._sm.get("persona.text", "")
        persona = persona.strip() if isinstance(persona, str) else ""
        if persona:
            if prompt_msgs and prompt_msgs[0].get("role") == "system":
                prompt_msgs[0] = dict(prompt_msgs[0])
                prompt_msgs[0]["content"] = persona + "\n\n" + prompt_msgs[0]["content"]
            else:
                prompt_msgs = [{"role": "system", "content": persona}] + prompt_msgs

        mem_enabled = self._sm.get("memory_in_context", True)
        if not isinstance(mem_enabled, bool):
            mem_enabled = True
        if self._memory_vault and mem_enabled:
            base_sys = (
                prompt_msgs[0]["content"]
                if prompt_msgs and prompt_msgs[0].get("role") == "system"
                else ""
            )
            before_len = len(base_sys)
            prompt_msgs = inject_into_messages(prompt_msgs, self._memory_vault, text, base_sys)
            after_sys = prompt_msgs[0]["content"] if prompt_msgs and prompt_msgs[0].get("role") == "system" else ""
            if len(after_sys) == before_len and hasattr(self._memory_vault, "build_context"):
                ctx = self._memory_vault.build_context(800)
                if ctx:
                    if prompt_msgs and prompt_msgs[0].get("role") == "system":
                        prompt_msgs[0] = dict(prompt_msgs[0])
                        prompt_msgs[0]["content"] = ctx + "\n\n" + prompt_msgs[0]["content"]
                    else:
                        prompt_msgs = [{"role": "system", "content": ctx}] + prompt_msgs

        sources: list[str] = []
        if self._rag_engine:
            try:
                prompt_msgs = self._rag_engine.build_messages(text, prompt_msgs)
                found = getattr(self._rag_engine, "last_sources", [])
                sources = list(found) if isinstance(found, list) else []
            except Exception as e:
                self.notice.emit(f"Your files could not be searched, so this answer does not use them: {e}")

        try:
            self._cm.load_kv(self._mm, self._conv_id, self._branch)
        except Exception:
            pass

        self.ready.emit(for_template(prompt_msgs), base_history, compressed, sources)


class _Turn:
    """One reply in progress. It stays with its own chat and branch if the user moves away."""

    def __init__(self, conv: dict, branch: str, question: str):
        self.conv = conv
        self.branch = branch
        self.question = question
        self.history: list = []
        self.sources: list[str] = []
        self.text: list[str] = []
        self.think: list[str] = []
        self.bubble: MessageBubble | None = None
        self.stopped = False


class _SaveKVWorker(QThread):
    def __init__(self, cm: ContextManager, mm, conv_id: str, branch: str, parent=None):
        super().__init__(parent)
        self._cm = cm
        self._mm = mm
        self._conv_id = conv_id
        self._branch = branch

    def run(self):
        try:
            self._cm.save_kv(self._mm, self._conv_id, self._branch)
        except Exception:
            pass


# ── Welcome screen ──────────────────────────────────────────────────────────

class WelcomeScreen(QWidget):
    prompt_clicked = Signal(str)
    open_files_requested = Signal()
    open_branches_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        outer_wrap = QVBoxLayout(self)
        outer_wrap.setContentsMargins(32, 36, 32, 24)
        outer_wrap.setSpacing(0)
        outer_wrap.addStretch(2)

        center_row = QHBoxLayout()
        center_row.addStretch(1)

        box = QWidget()
        box.setMaximumWidth(720)
        box.setMinimumWidth(460)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        from ui.app_icon import create_pixmap
        logo = QLabel()
        logo.setPixmap(create_pixmap(56))
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet("background: transparent;")
        layout.addWidget(logo)

        title = QLabel("MiniKeep<span style='color:#8B5CF6;'>.ai</span>")
        title.setTextFormat(Qt.RichText)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 32px; font-weight: 700; letter-spacing: -0.04em; background: transparent;")
        layout.addWidget(title)

        sub = QLabel("Your private AI workstation on Windows. Persistent KV context, local files, and branching.")
        sub.setAlignment(Qt.AlignCenter)
        sub.setProperty("class", "muted")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        layout.addSpacing(14)

        suggestions = [
            ("Help me write a clear email to...", "Draft an email", "Write a polite, concise message"),
            ("Explain this topic simply: ", "Explain a topic", "Break down complex ideas clearly"),
            ("Summarize the key takeaways from this text:\n\n", "Summarize notes", "Turn long text into bullet points"),
            ("Help me write a Python script that ", "Write code", "Generate clean local Python scripts"),
        ]
        grid = QGridLayout()
        grid.setSpacing(10)
        for idx, (prompt, label, desc) in enumerate(suggestions):
            btn = QPushButton(f"{label}\n{desc}")
            btn.setProperty("class", "card-btn")
            btn.setMinimumHeight(74)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setAccessibleName(f"Starter prompt: {label}")
            btn.clicked.connect(lambda _, p=prompt: self.prompt_clicked.emit(p))
            grid.addWidget(btn, idx // 2, idx % 2)
        layout.addLayout(grid)

        disc_row = QHBoxLayout()
        disc_row.setSpacing(10)
        btn_files = QPushButton("Drop a PDF — ask it anything\nSearch indexed folders and local files")
        btn_files.setProperty("class", "card-btn")
        btn_files.setMinimumHeight(64)
        btn_files.setCursor(Qt.PointingHandCursor)
        btn_files.setAccessibleName("Open document library and file chat")
        btn_files.clicked.connect(self.open_files_requested.emit)
        disc_row.addWidget(btn_files)

        btn_branches = QPushButton("Explore multiple answers — try branching\nCompare alternative drafts side by side")
        btn_branches.setProperty("class", "card-btn")
        btn_branches.setMinimumHeight(64)
        btn_branches.setCursor(Qt.PointingHandCursor)
        btn_branches.setAccessibleName("Open conversation branch tree")
        btn_branches.clicked.connect(self.open_branches_requested.emit)
        disc_row.addWidget(btn_branches)
        layout.addLayout(disc_row)

        center_row.addWidget(box, 1)
        center_row.addStretch(1)
        outer_wrap.addLayout(center_row)
        outer_wrap.addStretch(3)


class ChatInput(QPlainTextEdit):
    submit = Signal()
    image_dropped = Signal(str)
    audio_dropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText(
            "Message MiniKeep.ai... (Enter to send, Shift+Enter for new line)\n"
            "Drop an image or voice note here to attach"
        )
        self.setAccessibleName("Message composer")
        self.setMaximumHeight(120)
        self.setMinimumHeight(44)
        self.document().contentsChanged.connect(self._resize)
        self.setAcceptDrops(True)

    def _resize(self):
        h = min(120, max(44, self.document().size().height() + 20))
        self.setFixedHeight(int(h))

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key_Return and not (event.modifiers() & Qt.ShiftModifier):
            self.submit.emit()
        else:
            super().keyPressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls()]
            if any(Path(p).suffix.lower() in _IMAGE_EXTS | SUPPORTED_EXTS for p in paths):
                event.acceptProposedAction()
                return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            ext = Path(path).suffix.lower()
            if ext in _IMAGE_EXTS:
                self.image_dropped.emit(path)
            elif ext in SUPPORTED_EXTS:
                self.audio_dropped.emit(path)
        event.acceptProposedAction()


# ── Main chat widget ───────────────────────────────────────────────────────────

class ChatWidget(QWidget):
    title_changed = Signal(str)
    generation_state_changed = Signal(bool)
    conversation_finished = Signal(list, str)  # messages, chat id
    conversation_changed = Signal(dict)  # this chat has something new to save
    tps_updated = Signal(float)
    artifact_ready = Signal(str, str)
    open_settings_requested = Signal()
    memories_pending = Signal(int)
    open_files_requested = Signal()
    open_branches_requested = Signal()
    slash_command_requested = Signal(str, str)  # (command, arg)

    def __init__(self, model_manager, context_manager: ContextManager, settings_manager, mcp_manager, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._cm = context_manager
        self._sm = settings_manager
        self._mcpm = mcp_manager
        self._conv = None
        self._worker = None
        self._prepare_worker = None
        self._kv_workers: list[_SaveKVWorker] = []
        self._turn: _Turn | None = None
        self._stick_to_bottom = True
        self._last_scroll = 0
        self._pending_image: str | None = None
        self._transcribe_worker = None
        self._recording = False
        self._record_path: str | None = None
        self._memory_vault = None
        self._rag_engine = None
        self._tts = None
        self._gen_start: float = 0.0
        self._token_count: int = 0
        self._last_tps: float = 0.0
        self._title_worker = None
        self._simple_mode = True
        self._search_matches: list = []
        self._search_idx: int = -1
        self._setup_ui()
        self.tps_updated.connect(self._on_tps_updated)

    def set_simple_mode(self, simple: bool):
        self._simple_mode = simple
        self.ctx_label.setVisible(not simple)
        self.tps_label.setVisible(not simple and bool(self.tps_label.text()))

    def set_memory_vault(self, vault):
        self._memory_vault = vault

    def set_rag_engine(self, rag_engine):
        self._rag_engine = rag_engine

    def set_tts_engine(self, tts_engine):
        self._tts = tts_engine

    def send_message(self, text: str):
        self.input.setPlainText(text)
        self._send()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top bar
        topbar = QFrame()
        topbar.setProperty("class", "topbar")
        topbar.setFixedHeight(48)
        tbl = QHBoxLayout(topbar)
        tbl.setContentsMargins(16, 0, 16, 0)
        tbl.setSpacing(8)

        self.title_label = QLabel("New Chat")
        self.title_label.setProperty("class", "subheading")
        tbl.addWidget(self.title_label)

        self.branch_label = QLabel()
        self.branch_label.setProperty("class", "branch-pill")
        self.branch_label.setVisible(False)
        tbl.addWidget(self.branch_label)

        tbl.addStretch()

        self._privacy_chip = QLabel("Local only")
        self._privacy_chip.setAccessibleName("Privacy status indicator")
        tbl.addWidget(self._privacy_chip)
        api_on = bool(
            self._sm.get("api_server.enabled", False)
            if isinstance(self._sm.get("api_server.enabled", False), bool)
            else False
        )
        api_port = self._sm.get("api_server.port", 1234)
        if not isinstance(api_port, int) or isinstance(api_port, bool):
            api_port = 1234
        self.update_privacy_chip(api_on, api_port)

        self.ctx_label = QLabel("0%")
        self.ctx_label.setProperty("class", "muted")
        self.ctx_label.setToolTip("Memory usage of active conversation window")
        tbl.addWidget(self.ctx_label)

        self.tps_label = QLabel("")
        self.tps_label.setProperty("class", "status-ok")
        self.tps_label.setToolTip("Generation speed (tokens per second)")
        tbl.addWidget(self.tps_label)

        btn_sys = QPushButton("Instructions")
        btn_sys.setProperty("class", "chip")
        btn_sys.setFixedHeight(30)
        btn_sys.setToolTip("Edit instructions for this conversation")
        btn_sys.setAccessibleName("Edit conversation instructions")
        btn_sys.clicked.connect(self._edit_system_prompt)
        tbl.addWidget(btn_sys)

        self.btn_export = QPushButton("Export")
        self.btn_export.setProperty("class", "chip")
        self.btn_export.setFixedHeight(30)
        self.btn_export.setToolTip("Export conversation to Markdown or PDF")
        self.btn_export.setAccessibleName("Export conversation")
        self.btn_export.clicked.connect(self._export_conversation)
        tbl.addWidget(self.btn_export)

        self.btn_browser = QPushButton("Browser")
        self.btn_browser.setProperty("class", "chip")
        self.btn_browser.setFixedHeight(30)
        self.btn_browser.setToolTip("Open local browser reader tool")
        self.btn_browser.setAccessibleName("Open browser tool")
        tbl.addWidget(self.btn_browser)

        layout.addWidget(topbar)

        # Actionable "no model loaded" banner
        self._no_model_bar = QFrame()
        self._no_model_bar.setProperty("class", "banner-warn")
        nmb = QHBoxLayout(self._no_model_bar)
        nmb.setContentsMargins(16, 8, 16, 8)
        nmb.setSpacing(10)
        nm_lbl = QLabel(
            "No AI model is loaded yet. Open Model Settings to load or download a model."
        )
        nm_lbl.setWordWrap(True)
        nmb.addWidget(nm_lbl, 1)
        nm_btn = QPushButton("Choose / Download Model")
        nm_btn.setProperty("class", "primary")
        nm_btn.setFixedHeight(28)
        nm_btn.clicked.connect(self.open_settings_requested.emit)
        nmb.addWidget(nm_btn)
        nm_close = QPushButton("Dismiss")
        nm_close.setProperty("class", "ghost")
        nm_close.clicked.connect(lambda: self._no_model_bar.setVisible(False))
        nmb.addWidget(nm_close)
        self._no_model_bar.setVisible(False)
        layout.addWidget(self._no_model_bar)

        # Compression banner
        self.compress_bar = QLabel("Older messages were summarized to fit inside your memory window.")
        self.compress_bar.setProperty("class", "banner-info")
        self.compress_bar.setContentsMargins(16, 6, 16, 6)
        self.compress_bar.setVisible(False)
        layout.addWidget(self.compress_bar)

        # Slow-performance banner
        self._slow_bar = QFrame()
        self._slow_bar.setProperty("class", "banner-warn")
        slow_row = QHBoxLayout(self._slow_bar)
        slow_row.setContentsMargins(16, 6, 16, 6)
        slow_lbl = QLabel("Generation is running slowly. GPU acceleration may not be active.")
        slow_row.addWidget(slow_lbl, 1)
        slow_why = QPushButton("Why?")
        slow_why.setProperty("class", "chip")
        slow_why.setFixedHeight(24)
        slow_why.clicked.connect(self._show_slow_explainer)
        slow_row.addWidget(slow_why)
        slow_close = QPushButton("Close")
        slow_close.setProperty("class", "ghost")
        slow_close.setFixedHeight(24)
        slow_close.clicked.connect(lambda: self._slow_bar.setVisible(False))
        slow_row.addWidget(slow_close)
        self._slow_bar.setVisible(False)
        layout.addWidget(self._slow_bar)

        # Welcome screen
        self._welcome = WelcomeScreen()
        self._welcome.prompt_clicked.connect(self._on_suggestion)
        self._welcome.open_files_requested.connect(self.open_files_requested.emit)
        self._welcome.open_branches_requested.connect(self.open_branches_requested.emit)
        layout.addWidget(self._welcome)

        # Messages scroll area
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVisible(False)
        self.scroll.verticalScrollBar().valueChanged.connect(self._on_scrolled)

        self.messages_widget = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_widget)
        self.messages_layout.setContentsMargins(48, 24, 48, 24)
        self.messages_layout.setSpacing(14)
        self.messages_layout.addStretch()
        self.scroll.setWidget(self.messages_widget)
        layout.addWidget(self.scroll, 1)

        # In-conversation search bar (Ctrl+F)
        self._search_bar = QFrame()
        self._search_bar.setProperty("class", "composer")
        sb_row = QHBoxLayout(self._search_bar)
        sb_row.setContentsMargins(12, 6, 12, 6)
        sb_row.setSpacing(8)
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Find in this conversation...")
        self._search_input.setAccessibleName("Find in conversation")
        self._search_input.textChanged.connect(self._on_search_changed)
        self._search_input.returnPressed.connect(self._search_next)
        sb_row.addWidget(self._search_input, 1)
        self._search_count = QLabel("")
        self._search_count.setProperty("class", "muted")
        sb_row.addWidget(self._search_count)
        btn_sprev = QPushButton("Prev")
        btn_sprev.setProperty("class", "chip")
        btn_sprev.clicked.connect(self._search_prev)
        sb_row.addWidget(btn_sprev)
        btn_snext = QPushButton("Next")
        btn_snext.setProperty("class", "chip")
        btn_snext.clicked.connect(self._search_next)
        sb_row.addWidget(btn_snext)
        btn_sclose = QPushButton("Close")
        btn_sclose.setProperty("class", "ghost")
        btn_sclose.clicked.connect(self._close_search)
        sb_row.addWidget(btn_sclose)
        self._search_bar.setVisible(False)
        layout.addWidget(self._search_bar)

        QShortcut(QKeySequence("Ctrl+F"), self, self._open_search)

        # Composer footer (unified Obsidian card matching prototype)
        input_area = QFrame()
        input_area.setProperty("class", "composer")
        ial = QVBoxLayout(input_area)
        ial.setContentsMargins(32, 8, 32, 14)
        ial.setSpacing(8)

        # Quick prompt chips + active MCP status strip
        top_strip = QHBoxLayout()
        top_strip.setContentsMargins(0, 0, 0, 0)
        top_strip.setSpacing(6)

        self._prompts_bar = QWidget()
        pb = QHBoxLayout(self._prompts_bar)
        pb.setContentsMargins(0, 0, 0, 0)
        pb.setSpacing(6)
        default_prompts = [
            ("Proofread", "Please proofread the following and suggest corrections:"),
            ("Summarize", "Please summarize the key points from our conversation so far."),
            ("Shorter", "Please make your last response shorter and more concise."),
            ("Bullet list", "Please rewrite your last response as bullet points."),
            ("Explain simply", "Please explain that as simply as possible."),
        ]
        saved = self._sm.get("pinned_prompts", None)
        if not isinstance(saved, list):
            saved = [p[1] for p in default_prompts]
        for i, (label, text) in enumerate(default_prompts):
            pbtn = QPushButton(label)
            pbtn.setProperty("class", "chip")
            pbtn.setFixedHeight(26)
            pbtn.setCursor(Qt.PointingHandCursor)
            prompt_text = saved[i] if i < len(saved) else text
            pbtn.clicked.connect(lambda checked=False, t=prompt_text: self._on_pinned_prompt(t))
            pb.addWidget(pbtn)
        top_strip.addWidget(self._prompts_bar)
        top_strip.addStretch(1)

        self.mcp_status = QLabel()
        self.mcp_status.setProperty("class", "status-ok")
        self.mcp_status.setVisible(False)
        top_strip.addWidget(self.mcp_status)
        ial.addLayout(top_strip)

        # Unified rounded composer card
        composer_card = QFrame()
        composer_card.setProperty("class", "composer-card")
        ccl = QVBoxLayout(composer_card)
        ccl.setContentsMargins(12, 10, 12, 10)
        ccl.setSpacing(8)

        self.attach_bar = QWidget()
        ab = QHBoxLayout(self.attach_bar)
        ab.setContentsMargins(4, 0, 4, 0)
        self._attach_thumb = QLabel()
        self._attach_thumb.setFixedSize(36, 36)
        self._attach_thumb.setVisible(False)
        ab.addWidget(self._attach_thumb)
        self.attach_label = QLabel()
        self.attach_label.setProperty("class", "muted")
        ab.addWidget(self.attach_label)
        btn_clear_img = QPushButton("Remove")
        btn_clear_img.setProperty("class", "ghost")
        btn_clear_img.setFixedHeight(24)
        btn_clear_img.clicked.connect(self._clear_image)
        ab.addWidget(btn_clear_img)
        ab.addStretch()
        self.attach_bar.setVisible(False)
        ccl.addWidget(self.attach_bar)

        self.transcribe_bar = QProgressBar()
        self.transcribe_bar.setRange(0, 0)
        self.transcribe_bar.setFixedHeight(4)
        self.transcribe_bar.setTextVisible(False)
        self.transcribe_bar.setVisible(False)
        ccl.addWidget(self.transcribe_bar)

        self.transcribe_status = QLabel()
        self.transcribe_status.setProperty("class", "muted")
        self.transcribe_status.setVisible(False)
        ccl.addWidget(self.transcribe_status)

        self.input = ChatInput()
        self.input.setProperty("class", "composer-input")
        self.input.submit.connect(self._send)
        self.input.image_dropped.connect(self._attach_image)
        self.input.audio_dropped.connect(self._transcribe_audio)
        ccl.addWidget(self.input)

        toolbar_row = QHBoxLayout()
        toolbar_row.setContentsMargins(0, 0, 0, 0)
        toolbar_row.setSpacing(6)

        btn_attach = QPushButton("Attach")
        btn_attach.setProperty("class", "chip")
        btn_attach.setFixedHeight(32)
        btn_attach.setCursor(Qt.PointingHandCursor)
        btn_attach.setToolTip("Attach image (or drop audio/image into input)")
        btn_attach.setAccessibleName("Attach image file")
        btn_attach.clicked.connect(self._browse_image)
        toolbar_row.addWidget(btn_attach)

        self.btn_mic = QPushButton("Voice")
        self.btn_mic.setProperty("class", "chip")
        self.btn_mic.setFixedHeight(32)
        self.btn_mic.setCursor(Qt.PointingHandCursor)
        self.btn_mic.setToolTip("Record voice note (click to start/stop)")
        self.btn_mic.setAccessibleName("Record voice message")
        self.btn_mic.setCheckable(True)
        self.btn_mic.clicked.connect(self._toggle_recording)
        toolbar_row.addWidget(self.btn_mic)

        self.thinking_bar = ThinkingBar()
        toolbar_row.addWidget(self.thinking_bar)
        toolbar_row.addStretch(1)

        self.btn_send = QPushButton("Send")
        self.btn_send.setProperty("class", "primary")
        self.btn_send.setFixedSize(80, 34)
        self.btn_send.setCursor(Qt.PointingHandCursor)
        self.btn_send.setAccessibleName("Send message")
        self.btn_send.clicked.connect(self._send)
        toolbar_row.addWidget(self.btn_send)

        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setProperty("class", "danger")
        self.btn_stop.setFixedSize(80, 34)
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setAccessibleName("Stop response generation")
        self.btn_stop.setVisible(False)
        self.btn_stop.clicked.connect(self._stop)
        toolbar_row.addWidget(self.btn_stop)

        ccl.addLayout(toolbar_row)
        ial.addWidget(composer_card)
        layout.addWidget(input_area)

    # ── Conversation management ───────────────────────────────────────────────

    def _on_suggestion(self, text: str):
        self.input.setPlainText(text)
        self.input.moveCursor(self.input.textCursor().End)
        self.input.setFocus()

    def _show_welcome(self, show: bool):
        self._welcome.setVisible(show)
        self.scroll.setVisible(not show)

    def _extract_display_and_image(self, content) -> tuple[str, bytes | None]:
        if isinstance(content, str):
            return content, None
        text_parts = []
        img_bytes = None
        for p in content:
            if not isinstance(p, dict):
                continue
            if p.get("type") == "text":
                text_parts.append(p.get("text", ""))
            elif p.get("type") == "image_url" and img_bytes is None:
                url = (p.get("image_url") or {}).get("url", "")
                if url.startswith("data:") and ";base64," in url:
                    try:
                        img_bytes = base64.b64decode(url.split(";base64,", 1)[1])
                    except Exception:
                        pass
        return " ".join(text_parts), img_bytes

    def set_conversation(self, conv: dict):
        self._conv = conv
        self._clear_messages()
        messages = self._cm.get_branch_messages(conv)
        visible_msgs = [
            m
            for m in messages
            if m.get("role") != "system"
            or (isinstance(m.get("content"), str) and m["content"].startswith("[Merged"))
        ]
        self._show_welcome(len(visible_msgs) == 0)
        for i, msg in enumerate(messages):
            role = msg.get("role", "")
            content = msg.get("content", "")
            if role == "system":
                if isinstance(content, str) and content.startswith("[Merged"):
                    self._show_system_message(content)
                continue
            bubble = MessageBubble(role, i)
            display_txt, img_bytes = self._extract_display_and_image(content)
            bubble.set_full_text(display_txt)
            if img_bytes:
                bubble.set_image_bytes(img_bytes)
            if role == "assistant" and msg.get("thinking"):
                bubble.set_think_text(msg["thinking"])
            if role == "assistant":
                bubble.set_sources(msg.get("sources", []))
                if msg.get("interrupted"):
                    bubble.mark_interrupted()
            bubble.edit_requested.connect(self._on_edit_message)
            bubble.regenerate_requested.connect(self._on_regenerate)
            self._insert_bubble(bubble)
        if self._turn and self._shows(self._turn):
            self._show_turn(self._turn)
        self._update_title(conv.get("title", "New Chat"))
        self._update_branch_label(conv)
        self._update_ctx()
        self._scroll_to_bottom()

    def _shows(self, turn: _Turn) -> bool:
        return self._conv is turn.conv and turn.conv.get("current_branch", "main") == turn.branch

    def _show_turn(self, turn: _Turn):
        """Draw a reply that is still being written, with what it has so far."""
        self._show_welcome(False)
        if not turn.history:
            question = MessageBubble("user")
            question.set_full_text(turn.question)
            self._insert_bubble(question)
            return
        turn.bubble = MessageBubble("assistant")
        turn.bubble.regenerate_requested.connect(self._on_regenerate)
        turn.bubble.set_sources(turn.sources)
        turn.bubble.set_full_text("".join(turn.text))
        turn.bubble.set_think_text("".join(turn.think))
        self._insert_bubble(turn.bubble)

    def _clear_messages(self):
        if self._turn:
            self._turn.bubble = None
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _insert_bubble(self, bubble: MessageBubble):
        if bubble.role == "assistant":
            bubble.speak_requested.connect(self._on_speak_requested)
            bubble.transform_requested.connect(self._on_transform_requested)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, bubble)
        effect = QGraphicsOpacityEffect(bubble)
        bubble.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", bubble)
        anim.setDuration(150)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.start(QPropertyAnimation.DeleteWhenStopped)

    def _on_scrolled(self, value: int):
        """Follow the reply only while the user is at the bottom."""
        if value >= self.scroll.verticalScrollBar().maximum() - 60:
            self._stick_to_bottom = True
        elif value < self._last_scroll:
            self._stick_to_bottom = False
            if hasattr(self, "_scroll_timer"):
                self._scroll_timer.stop()
            if hasattr(self, "_scroll_anim"):
                self._scroll_anim.stop()
        self._last_scroll = value

    def _follow_reply(self):
        if self._stick_to_bottom:
            self._scroll_to_bottom()

    def _scroll_to_bottom(self):
        self._stick_to_bottom = True
        if not hasattr(self, "_scroll_timer"):
            self._scroll_timer = QTimer(self)
            self._scroll_timer.setSingleShot(True)
            self._scroll_timer.setInterval(50)
            self._scroll_timer.timeout.connect(self._do_scroll)
        if not self._scroll_timer.isActive():
            self._scroll_timer.start()

    def _do_scroll(self):
        sb = self.scroll.verticalScrollBar()
        target = sb.maximum()
        if abs(sb.value() - target) < 60:
            sb.setValue(target)
            return
        if not hasattr(self, "_scroll_anim"):
            self._scroll_anim = QPropertyAnimation(sb, b"value", self)
            self._scroll_anim.setEasingCurve(QEasingCurve.OutQuad)
        if self._scroll_anim.state() == QPropertyAnimation.Running:
            self._scroll_anim.stop()
        self._scroll_anim.setDuration(120)
        self._scroll_anim.setStartValue(sb.value())
        self._scroll_anim.setEndValue(target)
        self._scroll_anim.start()

    def update_privacy_chip(self, api_on: bool, api_port: int = 1234):
        if api_on:
            self._privacy_chip.setText(f"Local | API :{api_port}")
            self._privacy_chip.setProperty("class", "status-warn")
            self._privacy_chip.setToolTip(f"Local inference with local API server active on port {api_port}")
        else:
            self._privacy_chip.setText("Local only")
            self._privacy_chip.setProperty("class", "status-ok")
            self._privacy_chip.setToolTip("100% local — API server is off")
        self._privacy_chip.style().unpolish(self._privacy_chip)
        self._privacy_chip.style().polish(self._privacy_chip)

    def _update_title(self, title: str):
        self.title_label.setText(title)

    def _update_branch_label(self, conv: dict):
        if not conv:
            self.branch_label.setVisible(False)
            return
        current = conv.get("current_branch", "main")
        name = conv.get("branches", {}).get(current, {}).get("name", current)
        if name != "main":
            self.branch_label.setText(f"Draft: {name}")
            self.branch_label.setVisible(True)
        else:
            self.branch_label.setVisible(False)

    def _update_ctx(self):
        if not self._mm.is_loaded():
            self.ctx_label.setText("--")
            self.ctx_label.setProperty("class", "muted")
            self.ctx_label.style().unpolish(self.ctx_label)
            self.ctx_label.style().polish(self.ctx_label)
            return
        info = self._mm.context_info()
        pct = int(info["ratio"] * 100)
        self.ctx_label.setText(f"{pct}% memory")
        cls = "status-err" if pct > 85 else ("status-warn" if pct > 70 else "muted")
        self.ctx_label.setProperty("class", cls)
        self.ctx_label.style().unpolish(self.ctx_label)
        self.ctx_label.style().polish(self.ctx_label)

    def update_mcp_status(self, status: dict):
        connected = [n for n, ok in status.items() if ok]
        if connected:
            self.mcp_status.setText("Tools connected: " + ", ".join(connected))
            self.mcp_status.setVisible(True)
        else:
            self.mcp_status.setVisible(False)

    # ── Image attachment ──────────────────────────────────────────────────────

    def _browse_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Attach Image", "", "Images (*.png *.jpg *.jpeg *.gif *.webp)"
        )
        if path:
            self._attach_image(path)

    def _attach_image(self, path: str):
        self._pending_image = path
        self.attach_label.setText(f"Image attached: {Path(path).name}")
        pix = QPixmap(path)
        if not pix.isNull():
            self._attach_thumb.setPixmap(pix.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self._attach_thumb.setVisible(True)
        self.attach_bar.setVisible(True)

    def _clear_image(self):
        self._pending_image = None
        self._attach_thumb.clear()
        self._attach_thumb.setVisible(False)
        self.attach_bar.setVisible(False)

    # ── Quick actions & pinned prompts ────────────────────────────────────────

    def _on_transform_requested(self, action: str, _text: str):
        prompts = {
            "shorter": "Please make your previous response shorter and more concise.",
            "longer": "Please expand your previous response with more detail and examples.",
            "continue": "Please continue from where you left off.",
        }
        prompt_text = prompts.get(action, "")
        if prompt_text:
            self.input.setPlainText(prompt_text)
            self._send()

    def _on_pinned_prompt(self, text: str):
        self.input.setPlainText(text)
        self.input.setFocus()

    def _on_tps_updated(self, tps: float):
        if tps > 0:
            self.tps_label.setText(f"{tps:.1f} tok/s")
            cls = "status-ok" if tps >= 10 else ("status-warn" if tps >= 3 else "status-err")
            self.tps_label.setProperty("class", cls)
            self.tps_label.style().unpolish(self.tps_label)
            self.tps_label.style().polish(self.tps_label)
            self.tps_label.setVisible(not self._simple_mode)

    # ── In-conversation search ────────────────────────────────────────────────

    def _open_search(self):
        self._search_bar.setVisible(True)
        self._search_input.setFocus()
        self._search_input.selectAll()

    def _close_search(self):
        self._search_bar.setVisible(False)
        self._search_input.clear()
        self._search_count.setText("")

    def _on_search_changed(self, query: str):
        self._search_matches = []
        self._search_idx = -1
        if not query.strip():
            self._search_count.setText("")
            return
        q = query.lower()
        for i in range(self.messages_layout.count() - 1):
            item = self.messages_layout.itemAt(i)
            if item and item.widget() and isinstance(item.widget(), MessageBubble):
                bubble = item.widget()
                if q in bubble._full_text.lower():
                    self._search_matches.append(bubble)
        count = len(self._search_matches)
        self._search_count.setText(f"{count} match{'es' if count != 1 else ''}")
        if self._search_matches:
            self._search_idx = 0
            self._scroll_to_bubble(self._search_matches[0])

    def _search_next(self):
        if not self._search_matches:
            return
        self._search_idx = (self._search_idx + 1) % len(self._search_matches)
        self._scroll_to_bubble(self._search_matches[self._search_idx])

    def _search_prev(self):
        if not self._search_matches:
            return
        self._search_idx = (self._search_idx - 1) % len(self._search_matches)
        self._scroll_to_bubble(self._search_matches[self._search_idx])

    def _scroll_to_bubble(self, bubble: MessageBubble):
        self.scroll.ensureWidgetVisible(bubble)

    # ── TTS / Voice output & audio recording ─────────────────────────────────

    def _on_speak_requested(self, text: str):
        if not self._tts:
            return
        if not self._tts.is_available():
            QMessageBox.information(
                self, "Voice Output", "Text-to-speech is not available on this computer."
            )
            return
        self._tts.speak(text)

    def _transcribe_audio(self, path: str):
        if self._transcribe_worker and self._transcribe_worker.isRunning():
            return
        self.transcribe_bar.setVisible(True)
        self.transcribe_status.setText(f"Transcribing {Path(path).name}...")
        self.transcribe_status.setProperty("class", "status-info")
        self.transcribe_status.style().unpolish(self.transcribe_status)
        self.transcribe_status.style().polish(self.transcribe_status)
        self.transcribe_status.setVisible(True)
        self.input.setEnabled(False)

        self._transcribe_worker = TranscribeWorker(path)
        self._transcribe_worker.progress.connect(self.transcribe_status.setText)
        self._transcribe_worker.finished.connect(self._on_transcribed)
        self._transcribe_worker.error.connect(self._on_transcribe_error)
        self._transcribe_worker.start()

    def _on_transcribed(self, text: str):
        self.transcribe_bar.setVisible(False)
        self.transcribe_status.setVisible(False)
        self.input.setEnabled(True)
        if text:
            current = self.input.toPlainText().strip()
            self.input.setPlainText((current + "\n" + text).strip() if current else text)
            self.input.moveCursor(self.input.textCursor().End)
        self.input.setFocus()

    def _on_transcribe_error(self, msg: str):
        self.transcribe_bar.setVisible(False)
        self.transcribe_status.setText(f"Transcription failed: {msg}")
        self.transcribe_status.setProperty("class", "status-err")
        self.transcribe_status.style().unpolish(self.transcribe_status)
        self.transcribe_status.style().polish(self.transcribe_status)
        self.input.setEnabled(True)
        QTimer.singleShot(5000, lambda: self.transcribe_status.setVisible(False))

    def _toggle_recording(self, checked: bool):
        if checked:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        try:
            import sounddevice as sd
            import soundfile  # noqa: F401
        except ImportError:
            QMessageBox.warning(
                self,
                "Missing dependency",
                "Voice recording requires optional packages:\npip install sounddevice soundfile",
            )
            self.btn_mic.setChecked(False)
            return

        fd, self._record_path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        self._recorded_frames = []
        self._sample_rate = 16000

        def callback(indata, frames, _t, _status):
            self._recorded_frames.append(indata.copy())

        self._stream = sd.InputStream(
            samplerate=self._sample_rate,
            channels=1,
            dtype="float32",
            callback=callback,
        )
        self._stream.start()
        self.btn_mic.setText("Stop Rec")
        self.transcribe_status.setText("Recording... click Stop Rec when finished.")
        self.transcribe_status.setProperty("class", "status-err")
        self.transcribe_status.style().unpolish(self.transcribe_status)
        self.transcribe_status.style().polish(self.transcribe_status)
        self.transcribe_status.setVisible(True)

    def _stop_recording(self):
        self.btn_mic.setText("Voice")
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass

        if not getattr(self, "_recorded_frames", None):
            self.transcribe_status.setVisible(False)
            return

        import numpy as np
        import soundfile as sf

        audio = np.concatenate(self._recorded_frames, axis=0)
        sf.write(self._record_path, audio, self._sample_rate)
        self._transcribe_audio(self._record_path)

    # ── System prompt & edit/regenerate ──────────────────────────────────────

    def _edit_system_prompt(self):
        if not self._conv:
            return
        messages = self._cm.get_branch_messages(self._conv)
        current = ""
        if messages and messages[0].get("role") == "system":
            current = messages[0]["content"]
        dlg = SystemPromptDialog(current, self)
        if dlg.exec() == QDialog.Accepted:
            new_sys = dlg.value()
            if messages and messages[0].get("role") == "system":
                if new_sys:
                    messages[0]["content"] = new_sys
                else:
                    messages = messages[1:]
            elif new_sys:
                messages = [{"role": "system", "content": new_sys}] + messages
            self._cm.set_branch_messages(self._conv, messages)

    def _on_edit_message(self, text: str, msg_index: int):
        if not self._conv or self._reply_in_progress():
            return
        messages = self._cm.get_branch_messages(self._conv)
        if msg_index < 0 or msg_index >= len(messages):
            return
        truncated = messages[:msg_index]
        self._cm.set_branch_messages(self._conv, truncated)
        self.set_conversation(self._conv)
        self.input.setPlainText(text)
        self.input.setFocus()

    def _on_regenerate(self, msg_index: int):
        if not self._conv or self._reply_in_progress():
            return
        messages = self._cm.get_branch_messages(self._conv)
        if msg_index < 1 or msg_index >= len(messages):
            return
        truncated = messages[:msg_index]
        self._cm.set_branch_messages(self._conv, truncated)
        self.set_conversation(self._conv)
        self._resend_last(truncated)

    # ── Generation pipeline (async preparation + streaming) ──────────────────

    def _begin_turn(self, history: list, question: str, image: str | None = None,
                    user_msg: dict | None = None):
        """Answer one question. Everything is stored in the chat it was asked in."""
        branch = self._conv.get("current_branch", "main")
        self._turn = _Turn(self._conv, branch, question)
        self._mm.set_user_waiting(True)
        self._set_generating(True)
        self._prepare_worker = _PrepareTurnWorker(
            self._mm, self._cm, self._sm, self._conv["id"], branch, history, question, image,
            memory_vault=self._memory_vault, rag_engine=self._rag_engine,
            user_msg=user_msg, parent=self,
        )
        self._prepare_worker.notice.connect(self._show_system_message)
        self._prepare_worker.ready.connect(self._on_prepared)
        self._prepare_worker.start()

    def _on_prepared(self, prompt_msgs: list, history: list, compressed: bool, sources: list):
        turn = self._turn
        if turn is None:
            return
        turn.history, turn.sources = history, sources
        # Stored before the model runs, so a crash or error cannot lose the question.
        self._cm.set_branch_messages(turn.conv, history, turn.branch)
        self.conversation_changed.emit(turn.conv)
        if turn.stopped:
            self._end_turn("", "")
            return
        if self._shows(turn):
            self.compress_bar.setVisible(compressed)
            self._show_turn(turn)
        try:
            self._start_inference(prompt_msgs)
        except Exception as e:
            self._on_error(str(e))

    def _start_inference(self, prompt_msgs: list):
        mode = self.thinking_bar.current_mode()
        final_messages = apply_thinking_mode(prompt_msgs, mode, self._mm.model_name())
        cfg = THINKING_MODES.get(mode, THINKING_MODES["high"])
        s = self._sm.all().get("model", {})
        gen = {
            "max_tokens": s.get("max_tokens", 2048),
            "temperature": cfg["temperature"],
            "top_p": cfg["top_p"],
            "top_k": s.get("top_k", 40),
            "repeat_penalty": s.get("repeat_penalty", 1.1),
        }
        self._gen_start = 0.0
        self._token_count = 0
        self._worker = InferenceWorker(self._mm, final_messages, gen)
        self._worker.token_received.connect(self._on_token)
        self._worker.think_token_received.connect(self._on_think_token)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _resend_last(self, messages: list):
        """Ask the last question in *messages* again, with its image if it had one."""
        if not messages or messages[-1].get("role") != "user":
            return
        if not self._mm.is_loaded():
            self._no_model_bar.setVisible(True)
            return
        question, _ = self._extract_display_and_image(messages[-1].get("content", ""))
        self._begin_turn(messages[:-1], question, user_msg=messages[-1])

    def _end_turn(self, answer: str, reasoning: str, error: str = "") -> list:
        """Store what the model wrote, even a partial reply, and free the composer."""
        turn, self._turn = self._turn, None
        self._mm.set_user_waiting(False)
        self._set_generating(False)
        messages = list(turn.history)
        if answer or reasoning:
            reply = {"role": "assistant", "content": answer}
            if reasoning:
                reply["thinking"] = reasoning
            if turn.sources:
                reply["sources"] = turn.sources
            if error:
                reply["interrupted"] = True
            messages.append(reply)
            self._cm.set_branch_messages(turn.conv, messages, turn.branch)
            self.conversation_changed.emit(turn.conv)
            if turn.bubble:
                turn.bubble.msg_index = len(messages) - 1
                turn.bubble.flush_render()
                turn.bubble.set_full_text(answer)
                turn.bubble.set_think_text(reasoning)
                if error:
                    turn.bubble.mark_interrupted()
        elif turn.bubble:
            self.messages_layout.removeWidget(turn.bubble)
            turn.bubble.deleteLater()
        if self._shows(turn):
            if error:
                self._show_system_message(f"Error: {error}")
            if not (answer or reasoning):
                self._show_retry(messages)
            self._update_ctx()
            self._follow_reply()
        return messages

    def _show_retry(self, messages: list):
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(12, 4, 12, 4)
        label = QLabel("No reply was written. Your message is saved.")
        label.setProperty("class", "muted")
        button = QPushButton("Retry")
        button.setProperty("class", "chip")
        button.setAccessibleName("Ask the last question again")

        def retry():
            if self._reply_in_progress():
                return
            row.setVisible(False)
            row.deleteLater()
            self._resend_last(messages)

        button.clicked.connect(retry)
        line.addWidget(label)
        line.addWidget(button)
        line.addStretch()
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, row)

    def _handle_slash_command(self, text: str) -> bool:
        """Handle inline composer slash commands; returns True if consumed."""
        if not text.startswith("/"):
            return False
        parts = text[1:].strip().split(None, 1)
        if not parts:
            return False
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "help":
            self._show_welcome(False)
            self._show_system_message(
                "Commands: /new, /branch <name>, /files, /branches, /summarize, /export, /model, /clear"
            )
            return True
        if cmd == "files":
            self.open_files_requested.emit()
            return True
        if cmd in ("branches", "tree"):
            self.open_branches_requested.emit()
            return True
        if cmd == "export":
            self._export_conversation()
            return True
        if cmd == "model":
            self.open_settings_requested.emit()
            return True
        if cmd == "clear":
            self._clear_messages()
            return True
        if cmd in ("new", "branch"):
            self.slash_command_requested.emit(cmd, arg)
            return True
        if cmd == "summarize":
            self.input.setPlainText("Please summarize the key points from our conversation so far.")
            return False
        return False

    def _reply_in_progress(self) -> bool:
        if self._turn is None:
            return False
        self._show_system_message("Wait for the current reply to finish, or press Stop.")
        return True

    def _send(self):
        if not self._conv or self._reply_in_progress():
            return
        text = self.input.toPlainText().strip()
        if not text and not self._pending_image:
            return
        if text.startswith("/") and not self._pending_image:
            if self._handle_slash_command(text):
                self.input.clear()
                return
            text = self.input.toPlainText().strip()
        if not self._mm.is_loaded():
            self._no_model_bar.setVisible(True)
            return

        self._no_model_bar.setVisible(False)
        self.input.clear()
        self._show_welcome(False)

        messages = self._cm.get_branch_messages(self._conv)
        img_path = self._pending_image
        msg_idx = len(messages)

        user_bubble = MessageBubble("user", msg_idx)
        user_bubble.set_full_text(text or "What is in this image?")
        user_bubble.edit_requested.connect(self._on_edit_message)
        if img_path:
            user_bubble.set_image(img_path)
        self._insert_bubble(user_bubble)
        self._scroll_to_bottom()
        self._clear_image()

        self._begin_turn(messages, text, img_path)

    def _save_kv_async(self, conv: dict | None = None, branch: str = "", then=None):
        """Save the model's state for a chat, then call *then* on the UI thread."""
        conv = conv or self._conv
        if not (conv and self._mm.is_loaded()):
            if then:
                then()
            return
        w = _SaveKVWorker(self._cm, self._mm, conv["id"],
                          branch or conv.get("current_branch", "main"), parent=self)
        self._kv_workers.append(w)

        def done():
            if w in self._kv_workers:
                self._kv_workers.remove(w)
            if then:
                then()

        w.finished.connect(done, Qt.QueuedConnection)
        w.start()

    def _on_token(self, tok: str):
        if self._turn is None:
            return
        self._count_token()
        self._turn.text.append(tok)
        if self._turn.bubble:
            self._turn.bubble.append_text(tok)
            self._follow_reply()

    def _count_token(self):
        # Timed from the first token: reading the prompt is not writing speed.
        if not self._gen_start:
            self._gen_start = time.monotonic()
        self._token_count += 1

    def _on_think_token(self, tok: str):
        if self._turn is None:
            return
        self._count_token()
        self._turn.think.append(tok)
        if self._turn.bubble:
            self._turn.bubble.append_think(tok)

    def _on_finished(self, full_text: str):
        turn = self._turn
        if turn is None:
            return
        elapsed = time.monotonic() - self._gen_start if self._gen_start else 0.0
        if elapsed > 0.5 and self._token_count > 5:
            self._last_tps = (self._token_count - 1) / elapsed
            self.tps_updated.emit(self._last_tps)
            if self._last_tps < 3.0:
                self._slow_bar.setVisible(True)

        answer, reasoning = split_thinking(full_text)
        shown = self._shows(turn)
        messages = self._end_turn(answer, reasoning)
        if not (answer or reasoning):
            return
        if shown:
            from ui.canvas_panel import extract_artifacts
            artifacts = extract_artifacts(answer)
            if artifacts:
                self.artifact_ready.emit(artifacts[0]["type"], artifacts[0]["content"])
        if should_notify():
            send_toast("MiniKeep.ai", answer[:80].replace("\n", " "))

        # The state is saved first: a title or memory request replaces it in the model.
        self._save_kv_async(turn.conv, turn.branch, then=lambda: self._after_reply(turn.conv, messages))

    def _after_reply(self, conv: dict, messages: list):
        is_first = sum(1 for m in messages if m.get("role") == "user") == 1
        if is_first and conv.get("title", "New Chat") == "New Chat":
            self._title_worker = AutoTitleWorker(self._mm, messages, parent=self)
            self._title_worker.title_ready.connect(lambda title: self._apply_title(conv, title))
            self._title_worker.start()
        self.conversation_finished.emit(messages, conv.get("id", ""))

    def _apply_title(self, conv: dict, title: str):
        if not title or conv.get("title", "New Chat") != "New Chat":
            return
        conv["title"] = title
        if self._conv is conv:
            self._update_title(title)
        self.conversation_changed.emit(conv)
        self.title_changed.emit(title)

    def _on_error(self, msg: str):
        if self._turn is None:
            return
        answer, reasoning = "".join(self._turn.text).strip(), "".join(self._turn.think).strip()
        self._end_turn(answer, reasoning, error=msg)

    def _stop(self):
        if self._turn:
            self._turn.stopped = True
        if self._worker:
            self._worker.stop()

    def _set_generating(self, generating: bool):
        self.btn_send.setVisible(not generating)
        self.btn_stop.setVisible(generating)
        self.input.setEnabled(not generating)
        self.generation_state_changed.emit(generating)

    def _show_system_message(self, text: str):
        lbl = QLabel(text)
        lbl.setProperty("class", "muted")
        lbl.setContentsMargins(12, 4, 12, 4)
        lbl.setWordWrap(True)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, lbl)
        self._scroll_to_bottom()

    # ── Export ────────────────────────────────────────────────────────────────

    def _export_conversation(self):
        if not self._conv:
            return
        messages = self._cm.get_branch_messages(self._conv)
        title = self._conv.get("title", "conversation")
        safe = re.sub(r"[^\w\-_]", "_", title)[:50]
        path, selected = QFileDialog.getSaveFileName(
            self, "Export Conversation", f"{safe}.md", "Markdown (*.md);;PDF (*.pdf)"
        )
        if not path:
            return
        if selected == "PDF (*.pdf)":
            self._export_conversation_pdf(path)
            return
        lines = [f"# {title}\n"]
        for m in messages:
            role = m.get("role", "")
            content, _ = self._extract_display_and_image(m.get("content", ""))
            if role == "system":
                lines.append(f"> **System:** {content}\n")
            elif role == "user":
                lines.append(f"## You\n{content}\n")
            elif role == "assistant":
                lines.append(f"## MiniKeep.ai\n{content}\n")
        Path(path).write_text("\n".join(lines), encoding="utf-8")

    def _show_slow_explainer(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("Why is generation slow?")
        msg.setIcon(QMessageBox.Information)
        tps_text = f"{self._last_tps:.1f} tokens/sec" if self._last_tps > 0 else "< 3 tokens/sec"
        msg.setText(
            f"<b>Current speed: {tps_text}</b><br><br>"
            "Fast replies use your graphics card (GPU). Common fixes:"
        )
        msg.setInformativeText(
            "- Open Settings -> Hardware and click Auto-Configure Best Settings\n"
            "- If your PC has no dedicated GPU, choose a smaller model (~3-4 GB)\n"
            "- Close heavy background apps using memory"
        )
        msg.exec()

    def _export_conversation_pdf(self, path: str = ""):
        if not self._conv:
            return
        messages = self._cm.get_branch_messages(self._conv)
        if not messages:
            return
        title = self._conv.get("title", "conversation")
        if not path:
            safe = re.sub(r"[^\w\s-]", "", title)[:50]
            path, _ = QFileDialog.getSaveFileName(self, "Export as PDF", f"{safe}.pdf", "PDF (*.pdf)")
            if not path:
                return
        try:
            from PySide6.QtGui import QTextDocument
            from PySide6.QtPrintSupport import QPrinter

            printer = QPrinter(QPrinter.HighResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(path)
            doc = QTextDocument()
            html_lines = [f"<h1>{title}</h1>"]
            for m in messages:
                role = m.get("role", "")
                content, _ = self._extract_display_and_image(m.get("content", ""))
                if role == "system":
                    html_lines.append(f"<p><i><b>System:</b> {content}</i></p>")
                elif role == "user":
                    html_lines.append(f"<h3>You</h3><p>{content}</p>")
                elif role == "assistant":
                    html_lines.append(f"<h3>MiniKeep.ai</h3><p>{content}</p>")
            doc.setHtml("".join(html_lines))
            doc.print_(printer)
        except ImportError:
            QMessageBox.warning(self, "PDF Export", "PDF export requires PySide6.QtPrintSupport.")
        except Exception as e:
            QMessageBox.warning(self, "PDF Export Failed", str(e))

    def save_kv_before_switch(self):
        self._save_kv_async()
