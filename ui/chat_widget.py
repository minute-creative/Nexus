import base64
import re
import time
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QScrollArea, QPlainTextEdit, QTextBrowser, QSizePolicy,
    QFileDialog, QDialog, QDialogButtonBox, QTextEdit, QMessageBox,
    QApplication, QProgressBar, QFrame, QGraphicsDropShadowEffect,
    QLineEdit,
)
from PySide6.QtCore import Qt, Signal, QSize, QTimer, QPoint, QPropertyAnimation, QEasingCurve, QThread
from PySide6.QtGui import QKeyEvent, QFont, QPixmap, QDragEnterEvent, QDropEvent, QColor

from backend.model_manager import InferenceWorker, apply_thinking_mode, THINKING_MODES
from backend.context_manager import ContextManager
from backend.transcriber import SUPPORTED_EXTS, TranscribeWorker
from backend.persona_engine import inject_into_messages, extract_facts_prompt, parse_extracted_facts, should_extract
from backend.win_notifications import send_toast, should_notify

# ── Syntax highlighting ─────────────────────────────────────────────────────

_LANG_KW = {
    "python": r"\b(def|class|import|from|return|if|elif|else|for|while|try|except|finally|with|as|pass|break|continue|lambda|yield|async|await|True|False|None|and|or|not|in|is)\b",
    "javascript": r"\b(function|const|let|var|return|if|else|for|while|try|catch|finally|class|import|export|from|async|await|new|this|typeof|instanceof|true|false|null|undefined)\b",
    "typescript": r"\b(function|const|let|var|return|if|else|for|while|try|catch|finally|class|import|export|from|async|await|new|this|typeof|interface|type|enum|true|false|null|undefined)\b",
    "bash": r"\b(if|then|else|fi|for|do|done|while|case|esac|function|return|echo|export|source|cd|ls|mkdir|rm|cp|mv)\b",
}
_CLR = {"keyword": "#c792ea", "string": "#c3e88d", "comment": "#546e7a", "number": "#f78c6c"}


def _highlight(code: str, lang: str) -> str:
    lang = lang.lower().strip()
    h = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if lang in ("python", "bash", ""):
        h = re.sub(r"(#[^\n]*)", f'<span style="color:{_CLR["comment"]}">\\1</span>', h)
    if lang in ("javascript", "typescript", "java", "c", "cpp", "go"):
        h = re.sub(r"(//[^\n]*)", f'<span style="color:{_CLR["comment"]}">\\1</span>', h)
        h = re.sub(r"(/\*.*?\*/)", f'<span style="color:{_CLR["comment"]}">\\1</span>', h, flags=re.DOTALL)
    h = re.sub(r'("(?:[^"\\]|\\.)*")', f'<span style="color:{_CLR["string"]}">\\1</span>', h)
    h = re.sub(r"('(?:[^'\\]|\\.)*')", f'<span style="color:{_CLR["string"]}">\\1</span>', h)
    h = re.sub(r"\b(\d+\.?\d*)\b", f'<span style="color:{_CLR["number"]}">\\1</span>', h)
    kw = _LANG_KW.get(lang, "")
    if kw:
        h = re.sub(kw, f'<span style="color:{_CLR["keyword"]};font-weight:bold">\\1</span>', h)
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
        lb = f'<span style="color:#546e7a;font-size:11px">{lang}</span>' if lang else ""
        return (
            f'<div style="background:#0d1117;border:1px solid #27272a;border-radius:8px;margin:8px 0;padding:0">'
            f'<div style="padding:4px 12px;border-bottom:1px solid #1f1f23">{lb}</div>'
            f'<pre style="margin:0;padding:12px;font-family:\'Cascadia Code\',Consolas,monospace;font-size:13px;'
            f'line-height:1.5;overflow-x:auto;white-space:pre-wrap">{hl}</pre></div>'
        )
    text = _RE_CODE_BLOCK.sub(_code_block, text)
    text = _RE_INLINE_CODE.sub(
        r'<code style="background:#1e1e2e;border:1px solid #27272a;border-radius:3px;'
        r'padding:1px 5px;font-family:Consolas,monospace;font-size:12px;color:#c3e88d">\1</code>', text)
    text = _RE_BOLD_ITALIC.sub(r"<b><em>\1</em></b>", text)
    text = _RE_BOLD.sub(r"<b>\1</b>", text)
    text = _RE_ITALIC.sub(r"<em>\1</em>", text)
    text = _RE_H3.sub(r'<h3 style="margin:12px 0 4px">\1</h3>', text)
    text = _RE_H2.sub(r'<h2 style="margin:14px 0 6px">\1</h2>', text)
    text = _RE_H1.sub(r'<h1 style="margin:16px 0 8px">\1</h1>', text)
    text = _RE_HR.sub(r'<hr style="border:none;border-top:1px solid #27272a;margin:12px 0">', text)

    def _table(m):
        rows = m.group(0).strip().split("\n")
        html = '<table style="border-collapse:collapse;width:100%;margin:8px 0">'
        for i, row in enumerate(rows):
            if _RE_TABLE_SEP.match(row.strip()):
                continue
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            tag = "th" if i == 0 else "td"
            st = 'background:#18181b;font-weight:600' if i == 0 else 'background:#0d0d0f'
            style = f'style="border:1px solid #27272a;padding:6px 12px;text-align:left;{st}"'
            html += "<tr>" + "".join(f"<{tag} {style}>{c}</{tag}>" for c in cells) + "</tr>"
        return html + "</table>"
    text = _RE_TABLE.sub(_table, text)

    def _ul(m):
        items = _RE_UL_ITEMS.findall(m.group(0))
        return '<ul style="margin:4px 0;padding-left:20px">' + "".join(f'<li style="margin:2px 0">{i}</li>' for i in items) + "</ul>"
    text = _RE_UL.sub(_ul, text)

    def _ol(m):
        items = _RE_OL_ITEMS.findall(m.group(0))
        return '<ol style="margin:4px 0;padding-left:20px">' + "".join(f'<li style="margin:2px 0">{i}</li>' for i in items) + "</ol>"
    text = _RE_OL.sub(_ol, text)

    text = _RE_DOUBLE_NL.sub("</p><p>", text)
    text = text.replace("\n", "<br>")
    return f'<p style="margin:0;line-height:1.6">{text}</p>'


# ── Effort / model popover ───────────────────────────────────────────────────

_EFFORT_LEVELS = [
    ("low", "Low", "Faster responses, less thorough"),
    ("medium", "Medium", "Balanced speed and quality"),
    ("high", "High", "More thorough responses (Recommended)"),
    ("max", "Max", "Maximum reasoning depth"),
]


class _PopoverMenu(QFrame):
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(
            "QFrame{background:#18181b;border:1px solid #27272a;border-radius:12px}"
        )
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
        self.setFixedHeight(40)
        self.setCursor(Qt.PointingHandCursor)
        self._label = label
        self._desc = desc
        self._checked = checked
        self._update_text()
        self.setStyleSheet("""
            QPushButton {
                text-align: left; padding: 6px 14px; border: none;
                background: transparent; font-size: 13px; color: #e4e4e7;
            }
            QPushButton:hover { background: #27272a; }
        """)

    def _update_text(self):
        check = "  ✓" if self._checked else ""
        if self._desc:
            self.setText(f"{self._label}")
            self.setToolTip(self._desc)
        else:
            self.setText(f"{self._label}{check}")

    def set_checked(self, checked: bool):
        self._checked = checked
        self._update_text()


class ModelEffortPopover(_PopoverMenu):
    model_selected = Signal(str)
    effort_selected = Signal(str)

    def __init__(self, models: list, current_model: str, current_effort: str, parent=None):
        super().__init__(parent)
        self.setFixedWidth(300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 12, 8, 12)
        layout.setSpacing(2)

        if models:
            lbl = QLabel("Model")
            lbl.setStyleSheet("font-size:11px;color:#71717a;padding:4px 14px 2px;font-weight:600")
            layout.addWidget(lbl)

            for m in models:
                btn = _PickerOption(m, checked=(m == current_model))
                btn.clicked.connect(lambda _, name=m: self._pick_model(name))
                layout.addWidget(btn)

            sep = QFrame()
            sep.setFrameShape(QFrame.HLine)
            sep.setStyleSheet("background:#27272a;max-height:1px;margin:6px 10px")
            layout.addWidget(sep)

        lbl_e = QLabel("Effort")
        lbl_e.setStyleSheet("font-size:11px;color:#71717a;padding:4px 14px 2px;font-weight:600")
        layout.addWidget(lbl_e)

        desc = QLabel("Higher effort means more thorough responses,\nbut takes longer.")
        desc.setStyleSheet("font-size:11px;color:#52525b;padding:0 14px 4px")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self._effort_btns = {}
        for key, label, tip in _EFFORT_LEVELS:
            suffix = "  (Recommended)" if key == "high" else ""
            btn = _PickerOption(f"{label}{suffix}", tip, checked=(key == current_effort))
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

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._btn = QPushButton()
        self._btn.setCursor(Qt.PointingHandCursor)
        self._btn.setFixedHeight(32)
        self._btn.setStyleSheet("""
            QPushButton {
                font-size: 12px; color: #a1a1aa; background: #111113;
                border: 1px solid #27272a; border-radius: 8px;
                padding: 4px 12px; text-align: left;
            }
            QPushButton:hover { background: #1a1a1f; border-color: #3f3f46; color: #f4f4f5; }
        """)
        self._btn.clicked.connect(self._show_popover)
        layout.addWidget(self._btn)
        layout.addStretch()
        self._update_label()

    def _update_label(self):
        model = self._current_model or "No model"
        effort_names = {"low": "Low", "medium": "Medium", "high": "High", "max": "Max"}
        eff = effort_names.get(self._current_effort, "High")
        self._btn.setText(f"  {model}  ·  Effort: {eff}  ▾")

    def set_model(self, name: str):
        self._current_model = name
        self._update_label()

    def set_models(self, models: list):
        self._models = models

    def current_effort(self) -> str:
        return self._current_effort

    def set_effort(self, effort: str):
        self._current_effort = effort
        self._update_label()

    def _show_popover(self):
        pop = ModelEffortPopover(self._models, self._current_model, self._current_effort, self)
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


# ThinkingBar kept as thin wrapper for backward compatibility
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
        self.setWindowTitle("MCP Tool Call Approval")
        self.resize(480, 300)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(f"<b>{server}</b> wants to call: <code>{tool}</code>"))
        import json
        body = QTextEdit()
        body.setReadOnly(True)
        body.setPlainText(json.dumps(args, indent=2))
        body.setStyleSheet("background:#111113;color:#f4f4f5;font-family:Consolas;font-size:12px;border-radius:6px")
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
        self.setWindowTitle("System Prompt")
        self.resize(500, 320)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("System prompt for this conversation:"))
        self._edit = QTextEdit()
        self._edit.setPlainText(current)
        self._edit.setPlaceholderText("Leave blank for default…")
        v.addWidget(self._edit)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        v.addWidget(btns)

    def value(self) -> str:
        return self._edit.toPlainText().strip()


# ── Message bubble ────────────────────────────────────────────────────────────

class MessageBubble(QWidget):
    edit_requested = Signal(str, int)   # text, message_index
    regenerate_requested = Signal(int)  # message_index
    speak_requested = Signal(str)       # full_text
    transform_requested = Signal(str, str)  # action, full_text

    def __init__(self, role: str, msg_index: int = -1, parent=None):
        super().__init__(parent)
        self.role = role
        self.msg_index = msg_index
        self._full_text = ""
        self._think_text = ""
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        role_label = QLabel("You" if self.role == "user" else "Nexus")
        role_label.setStyleSheet(
            f"font-size:12px;font-weight:600;color:{'#a78bfa' if self.role != 'user' else '#60a5fa'}"
        )
        hdr.addWidget(role_label)
        hdr.addStretch()

        btn_style = "font-size:11px;color:#52525b;background:transparent;border:none;padding:0 4px"

        if self.role == "user":
            btn_edit = QPushButton("✎ Edit")
            btn_edit.setFixedHeight(22)
            btn_edit.setStyleSheet(btn_style)
            btn_edit.setCursor(Qt.PointingHandCursor)
            btn_edit.clicked.connect(lambda: self.edit_requested.emit(self._full_text, self.msg_index))
            hdr.addWidget(btn_edit)

        if self.role == "assistant":
            btn_regen = QPushButton("↻ Retry")
            btn_regen.setFixedHeight(22)
            btn_regen.setStyleSheet(btn_style)
            btn_regen.setCursor(Qt.PointingHandCursor)
            btn_regen.clicked.connect(lambda: self.regenerate_requested.emit(self.msg_index))
            hdr.addWidget(btn_regen)

            btn_copy = QPushButton("⎘ Copy")
            btn_copy.setFixedHeight(22)
            btn_copy.setStyleSheet(btn_style)
            btn_copy.setCursor(Qt.PointingHandCursor)
            btn_copy.clicked.connect(self._copy)
            hdr.addWidget(btn_copy)

            self.btn_speak = QPushButton("🔊")
            self.btn_speak.setFixedHeight(22)
            self.btn_speak.setToolTip("Read aloud")
            self.btn_speak.setStyleSheet(btn_style)
            self.btn_speak.setCursor(Qt.PointingHandCursor)
            self.btn_speak.clicked.connect(lambda: self.speak_requested.emit(self._full_text))
            hdr.addWidget(self.btn_speak)

            for action_key, action_label in [("shorter", "⌃ Shorter"), ("longer", "⌄ Longer"), ("continue", "→ Continue")]:
                btn = QPushButton(action_label)
                btn.setFixedHeight(22)
                btn.setStyleSheet(btn_style)
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked=False, k=action_key: self.transform_requested.emit(k, self._full_text))
                hdr.addWidget(btn)
        layout.addLayout(hdr)

        # Thinking collapsible
        self.think_container = QWidget()
        tl = QVBoxLayout(self.think_container)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(2)
        self.btn_think = QPushButton("▶ Show thinking")
        self.btn_think.setStyleSheet("font-size:11px;color:#71717a;background:transparent;border:none;text-align:left;padding:0")
        self.btn_think.setCheckable(True)
        self.btn_think.clicked.connect(self._toggle_think)
        tl.addWidget(self.btn_think)
        self.think_browser = QTextBrowser()
        self.think_browser.setStyleSheet(
            "background:#111113;border:1px solid #27272a;border-radius:6px;color:#71717a;font-size:12px;padding:8px;font-style:italic"
        )
        self.think_browser.setVisible(False)
        self.think_browser.setMaximumHeight(200)
        tl.addWidget(self.think_browser)
        self.think_container.setVisible(False)
        layout.addWidget(self.think_container)

        # Image preview (for user messages with attachments)
        self.img_label = QLabel()
        self.img_label.setVisible(False)
        layout.addWidget(self.img_label)

        self.content = QTextBrowser()
        self.content.setOpenExternalLinks(True)
        self.content.setStyleSheet("background:transparent;border:none;color:#f4f4f5;")
        self.content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        layout.addWidget(self.content)

        self.setStyleSheet(f"background:{'#1e1e24' if self.role == 'user' else '#111113'};border-radius:10px")

    def _toggle_think(self, checked: bool):
        self.think_browser.setVisible(checked)
        self.btn_think.setText("▼ Hide thinking" if checked else "▶ Show thinking")

    def _copy(self):
        QApplication.clipboard().setText(self._full_text)

    def set_full_text(self, text: str):
        self._full_text = text
        self.content.setHtml(_md_to_html(text))

    def append_text(self, token: str):
        self._full_text += token
        self._pending_render = True
        if not hasattr(self, '_render_timer'):
            from PySide6.QtCore import QTimer
            self._render_timer = QTimer(self)
            self._render_timer.setInterval(50)
            self._render_timer.timeout.connect(self._flush_render)
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _flush_render(self):
        if hasattr(self, '_pending_render') and self._pending_render:
            self.content.setHtml(_md_to_html(self._full_text))
            self._pending_render = False
        if hasattr(self, '_render_timer'):
            self._render_timer.stop()

    def append_think(self, token: str):
        self._think_text += token
        self.think_container.setVisible(True)
        self.think_browser.setPlainText(self._think_text)

    def set_image(self, path: str):
        pix = QPixmap(path)
        if not pix.isNull():
            pix = pix.scaledToWidth(360, Qt.SmoothTransformation)
            self.img_label.setPixmap(pix)
            self.img_label.setVisible(True)


# ── Chat input with drag & drop support ───────────────────────────────────────

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


# ── Auto-title worker ────────────────────────────────────────────────────────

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
                {"role": "system", "content": "You are a title generator. Reply with ONLY a short title of 3-6 words. No punctuation at the end. No quotes."},
            ] + snippet + [
                {"role": "user", "content": "Title for this conversation (3-6 words, no punctuation):"}
            ]
            gen = {"max_tokens": 16, "temperature": 0.3, "top_p": 0.9, "top_k": 20, "repeat_penalty": 1.0}
            result = self._mm.complete(prompt, gen)
            title = result.strip().strip('"').strip("'").rstrip(".")[:60]
            if title:
                self.title_ready.emit(title)
        except Exception:
            pass


# ── Welcome screen ──────────────────────────────────────────────────────────

class WelcomeScreen(QWidget):
    prompt_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(60, 80, 60, 40)
        layout.setSpacing(16)

        layout.addStretch(2)

        title = QLabel("Nexus")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size:36px;font-weight:700;color:#f4f4f5;background:transparent")
        layout.addWidget(title)

        sub = QLabel("Your local AI assistant. Private, fast, fully offline.")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet("font-size:14px;color:#71717a;background:transparent")
        layout.addWidget(sub)

        layout.addSpacing(24)

        suggestions = [
            ("Write a Python function to…", "Help me write code"),
            ("Explain this concept…", "Learn something new"),
            ("Analyze this data…", "Data analysis"),
            ("Draft an email to…", "Writing assistance"),
        ]
        grid = QHBoxLayout()
        grid.setSpacing(10)
        for prompt, label in suggestions:
            btn = QPushButton(label)
            btn.setFixedHeight(72)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton {
                    background: #18181b; border: 1px solid #27272a; border-radius: 10px;
                    color: #a1a1aa; font-size: 12px; padding: 12px;
                    text-align: center;
                }
                QPushButton:hover { background: #1e1e24; border-color: #3f3f46; color: #f4f4f5; }
            """)
            btn.clicked.connect(lambda _, p=prompt: self.prompt_clicked.emit(p))
            grid.addWidget(btn)
        layout.addLayout(grid)

        layout.addStretch(3)
        self.setStyleSheet("background:transparent")


class ChatInput(QPlainTextEdit):
    submit = Signal()
    image_dropped = Signal(str)   # image path
    audio_dropped = Signal(str)   # audio path

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText(
            "Message Nexus… (Enter to send, Shift+Enter for newline)\n"
            "Drop an image or voice note here to attach"
        )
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
    title_changed = Signal(str)        # emitted after auto-title
    generation_state_changed = Signal(bool)  # True=started, False=finished
    conversation_finished = Signal(list)     # all messages after a generation completes
    tps_updated = Signal(float)              # tokens/sec after each generation
    artifact_ready = Signal(str, str)         # (artifact_type, content) when model outputs an artifact block

    def __init__(self, model_manager, context_manager: ContextManager, settings_manager, mcp_manager, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._cm = context_manager
        self._sm = settings_manager
        self._mcpm = mcp_manager
        self._conv = None
        self._worker = None
        self._current_bubble = None
        self._pending_image: str | None = None
        self._transcribe_worker = None
        self._recording = False
        self._record_path: str | None = None
        self._memory_vault = None
        self._rag_engine = None
        self._tts = None
        self._extract_turn_counter = 0
        self._gen_start: float = 0.0
        self._token_count: int = 0
        self._last_tps: float = 0.0
        self._title_worker = None
        self._search_matches: list = []
        self._search_idx: int = -1
        self._setup_ui()
        self.tps_updated.connect(self._on_tps_updated)

    def set_memory_vault(self, vault):
        """Inject MemoryVault so chat can read memories before each send."""
        self._memory_vault = vault

    def set_rag_engine(self, rag_engine):
        """Inject RAGEngine for document-aware context injection."""
        self._rag_engine = rag_engine

    def set_tts_engine(self, tts_engine):
        self._tts = tts_engine

    def send_message(self, text: str):
        """Programmatically submit a user message (used by quick-bar, quick-actions)."""
        self.input.setPlainText(text)
        self._send()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Top bar
        topbar = QWidget()
        topbar.setFixedHeight(48)
        topbar.setStyleSheet("background:#0d0d0f;border-bottom:1px solid #27272a")
        tbl = QHBoxLayout(topbar)
        tbl.setContentsMargins(16, 0, 16, 0)

        self.title_label = QLabel("New Chat")
        self.title_label.setStyleSheet("font-size:15px;font-weight:600")
        tbl.addWidget(self.title_label)

        self.branch_label = QLabel()
        self.branch_label.setStyleSheet("font-size:11px;color:#71717a;padding:2px 8px;background:#18181b;border-radius:4px")
        self.branch_label.setVisible(False)
        tbl.addWidget(self.branch_label)

        tbl.addStretch()

        self.ctx_label = QLabel("0%")
        self.ctx_label.setStyleSheet("font-size:11px;color:#52525b")
        tbl.addWidget(self.ctx_label)

        self.tps_label = QLabel("")
        self.tps_label.setStyleSheet("font-size:11px;color:#16a34a;font-weight:600")
        self.tps_label.setToolTip("Generation speed (tokens per second)")
        tbl.addWidget(self.tps_label)

        btn_sys = QPushButton("⚙ Sys")
        btn_sys.setFixedSize(52, 32)
        btn_sys.setToolTip("Edit system prompt for this conversation")
        btn_sys.clicked.connect(self._edit_system_prompt)
        tbl.addWidget(btn_sys)

        self.btn_export = QPushButton("↓")
        self.btn_export.setFixedSize(32, 32)
        self.btn_export.setToolTip("Export conversation")
        self.btn_export.clicked.connect(self._export_conversation)
        tbl.addWidget(self.btn_export)

        self.btn_browser = QPushButton("🌐")
        self.btn_browser.setFixedSize(32, 32)
        self.btn_browser.setToolTip("Browser tool")
        tbl.addWidget(self.btn_browser)

        layout.addWidget(topbar)

        # ── Compression bar
        self.compress_bar = QLabel("⚡ Context compressed to save space")
        self.compress_bar.setStyleSheet("background:#1a1a2e;color:#60a5fa;font-size:11px;padding:4px 16px;border-bottom:1px solid #27272a")
        self.compress_bar.setVisible(False)
        layout.addWidget(self.compress_bar)

        # ── Slow-performance infobar (shown when TPS < 3)
        self._slow_bar = QFrame()
        self._slow_bar.setStyleSheet(
            "QFrame{background:#1c1a0e;border-bottom:1px solid #78350f}"
        )
        slow_row = QHBoxLayout(self._slow_bar)
        slow_row.setContentsMargins(16, 6, 16, 6)
        slow_lbl = QLabel("⚠ Generation is slow. Your GPU may not be active.")
        slow_lbl.setStyleSheet("color:#fbbf24;font-size:11px")
        slow_row.addWidget(slow_lbl, 1)
        slow_why = QPushButton("Why?")
        slow_why.setFixedSize(44, 22)
        slow_why.setStyleSheet("background:#78350f;color:#fde68a;border:none;border-radius:4px;font-size:11px")
        slow_why.clicked.connect(self._show_slow_explainer)
        slow_row.addWidget(slow_why)
        slow_close = QPushButton("✕")
        slow_close.setFixedSize(22, 22)
        slow_close.setStyleSheet("background:transparent;color:#a16207;border:none;font-size:11px")
        slow_close.clicked.connect(lambda: self._slow_bar.setVisible(False))
        slow_row.addWidget(slow_close)
        self._slow_bar.setVisible(False)
        layout.addWidget(self._slow_bar)

        # ── Welcome screen (shown when conversation is empty)
        self._welcome = WelcomeScreen()
        self._welcome.prompt_clicked.connect(self._on_suggestion)
        layout.addWidget(self._welcome)

        # ── Messages
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("border:none")
        self.scroll.setVisible(False)

        self.messages_widget = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_widget)
        self.messages_layout.setContentsMargins(24, 24, 24, 24)
        self.messages_layout.setSpacing(12)
        self.messages_layout.addStretch()
        self.scroll.setWidget(self.messages_widget)
        layout.addWidget(self.scroll, 1)

        # ── In-conversation search bar (Ctrl+F)
        self._search_bar = QWidget()
        self._search_bar.setStyleSheet("background:#18181b;border-bottom:1px solid #27272a")
        sb_row = QHBoxLayout(self._search_bar)
        sb_row.setContentsMargins(12, 6, 12, 6)
        sb_row.setSpacing(8)
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search in conversation…")
        self._search_input.setStyleSheet("background:#27272a;border:1px solid #3f3f46;border-radius:4px;padding:4px 8px;color:#f4f4f5")
        self._search_input.textChanged.connect(self._on_search_changed)
        self._search_input.returnPressed.connect(self._search_next)
        sb_row.addWidget(self._search_input, 1)
        self._search_count = QLabel("")
        self._search_count.setStyleSheet("font-size:11px;color:#71717a")
        sb_row.addWidget(self._search_count)
        btn_sprev = QPushButton("▲")
        btn_sprev.setFixedSize(26, 26)
        btn_sprev.setStyleSheet("background:#27272a;border:none;border-radius:4px;color:#a1a1aa")
        btn_sprev.clicked.connect(self._search_prev)
        sb_row.addWidget(btn_sprev)
        btn_snext = QPushButton("▼")
        btn_snext.setFixedSize(26, 26)
        btn_snext.setStyleSheet("background:#27272a;border:none;border-radius:4px;color:#a1a1aa")
        btn_snext.clicked.connect(self._search_next)
        sb_row.addWidget(btn_snext)
        btn_sclose = QPushButton("✕")
        btn_sclose.setFixedSize(26, 26)
        btn_sclose.setStyleSheet("background:transparent;border:none;color:#71717a")
        btn_sclose.clicked.connect(self._close_search)
        sb_row.addWidget(btn_sclose)
        self._search_bar.setVisible(False)
        layout.addWidget(self._search_bar)

        from PySide6.QtGui import QShortcut, QKeySequence
        QShortcut(QKeySequence("Ctrl+F"), self, self._open_search)

        # ── Input area
        input_area = QWidget()
        input_area.setStyleSheet("background:#0d0d0f;border-top:1px solid #27272a")
        ial = QVBoxLayout(input_area)
        ial.setContentsMargins(16, 8, 16, 12)
        ial.setSpacing(6)

        self.thinking_bar = ThinkingBar()
        ial.addWidget(self.thinking_bar)

        # ── Pinned prompts shortcut bar
        self._prompts_bar = QWidget()
        pb = QHBoxLayout(self._prompts_bar)
        pb.setContentsMargins(0, 0, 0, 2)
        pb.setSpacing(6)
        default_prompts = [
            ("Proofread", "Please proofread the following and suggest corrections:"),
            ("Summarise", "Please summarise the key points from our conversation so far."),
            ("Shorter", "Please make your last response shorter and more concise."),
            ("Bullet pts", "Please rewrite your last response as bullet points."),
            ("Explain simply", "Please explain that as simply as possible, like I'm new to this topic."),
        ]
        saved = self._sm.get("pinned_prompts", None)
        if not isinstance(saved, list):
            saved = [p[1] for p in default_prompts]
        for i, (label, text) in enumerate(default_prompts):
            pbtn = QPushButton(label)
            pbtn.setFixedHeight(24)
            pbtn.setStyleSheet(
                "QPushButton{font-size:11px;background:#18181b;border:1px solid #3f3f46;"
                "border-radius:4px;padding:0 8px;color:#a1a1aa}"
                "QPushButton:hover{background:#27272a;color:#f4f4f5}"
            )
            pbtn.setCursor(Qt.PointingHandCursor)
            prompt_text = saved[i] if i < len(saved) else text
            pbtn.clicked.connect(lambda checked=False, t=prompt_text: self._on_pinned_prompt(t))
            pb.addWidget(pbtn)
        pb.addStretch()
        ial.addWidget(self._prompts_bar)

        self.mcp_status = QLabel()
        self.mcp_status.setStyleSheet("font-size:11px;color:#52525b")
        self.mcp_status.setVisible(False)
        ial.addWidget(self.mcp_status)

        # Attachment / transcription status bar
        self.attach_bar = QWidget()
        ab = QHBoxLayout(self.attach_bar)
        ab.setContentsMargins(0, 0, 0, 0)
        self._attach_thumb = QLabel()
        self._attach_thumb.setFixedSize(40, 40)
        self._attach_thumb.setStyleSheet("border-radius:4px")
        self._attach_thumb.setVisible(False)
        ab.addWidget(self._attach_thumb)
        self.attach_label = QLabel()
        ab.addWidget(self.attach_label)
        btn_clear_img = QPushButton("✕")
        btn_clear_img.setFixedSize(20, 20)
        btn_clear_img.setStyleSheet("color:#71717a;background:transparent;border:none")
        btn_clear_img.clicked.connect(self._clear_image)
        ab.addWidget(btn_clear_img)
        ab.addStretch()
        self.attach_bar.setVisible(False)
        ial.addWidget(self.attach_bar)

        # Transcription progress bar (hidden when idle)
        self.transcribe_bar = QProgressBar()
        self.transcribe_bar.setRange(0, 0)  # indeterminate
        self.transcribe_bar.setFixedHeight(4)
        self.transcribe_bar.setTextVisible(False)
        self.transcribe_bar.setStyleSheet(
            "QProgressBar{background:#27272a;border:none;border-radius:2px}"
            "QProgressBar::chunk{background:#2563eb;border-radius:2px}"
        )
        self.transcribe_bar.setVisible(False)
        ial.addWidget(self.transcribe_bar)

        self.transcribe_status = QLabel()
        self.transcribe_status.setStyleSheet("font-size:11px;color:#71717a")
        self.transcribe_status.setVisible(False)
        ial.addWidget(self.transcribe_status)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        btn_attach = QPushButton("📎")
        btn_attach.setFixedSize(36, 44)
        btn_attach.setToolTip("Attach image (or drop audio for transcription)")
        btn_attach.clicked.connect(self._browse_image)
        input_row.addWidget(btn_attach)

        self.btn_mic = QPushButton("🎙")
        self.btn_mic.setFixedSize(36, 44)
        self.btn_mic.setToolTip("Record voice note (click to start/stop)")
        self.btn_mic.setCheckable(True)
        self.btn_mic.clicked.connect(self._toggle_recording)
        input_row.addWidget(self.btn_mic)

        self.input = ChatInput()
        self.input.submit.connect(self._send)
        self.input.image_dropped.connect(self._attach_image)
        self.input.audio_dropped.connect(self._transcribe_audio)
        input_row.addWidget(self.input)

        self.btn_send = QPushButton("Send")
        self.btn_send.setProperty("class", "primary")
        self.btn_send.setFixedSize(70, 44)
        self.btn_send.clicked.connect(self._send)
        input_row.addWidget(self.btn_send)

        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setFixedSize(60, 44)
        self.btn_stop.setVisible(False)
        self.btn_stop.clicked.connect(self._stop)
        input_row.addWidget(self.btn_stop)

        ial.addLayout(input_row)
        layout.addWidget(input_area)

    # ── Conversation management ───────────────────────────────────────────────

    def _on_suggestion(self, text: str):
        self.input.setPlainText(text)
        self.input.setFocus()

    def _show_welcome(self, show: bool):
        self._welcome.setVisible(show)
        self.scroll.setVisible(not show)

    def set_conversation(self, conv: dict):
        self._conv = conv
        self._clear_messages()
        messages = self._cm.get_branch_messages(conv)
        visible_msgs = [m for m in messages if m.get("role") != "system"]
        self._show_welcome(len(visible_msgs) == 0)
        for i, msg in enumerate(messages):
            if msg.get("role") == "system":
                continue
            bubble = MessageBubble(msg["role"], i)
            bubble.set_full_text(msg["content"] if isinstance(msg["content"], str) else
                                 " ".join(p.get("text", "") for p in msg["content"] if isinstance(p, dict) and p.get("type") == "text"))
            bubble.edit_requested.connect(self._on_edit_message)
            bubble.regenerate_requested.connect(self._on_regenerate)
            self._insert_bubble(bubble)
        self._update_title(conv.get("title", "New Chat"))
        self._update_branch_label(conv)
        self._update_ctx()
        self._scroll_to_bottom()

    def _clear_messages(self):
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _insert_bubble(self, bubble: MessageBubble):
        if bubble.role == "assistant":
            bubble.speak_requested.connect(self._on_speak_requested)
            bubble.transform_requested.connect(self._on_transform_requested)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, bubble)
        # Fade-in animation
        effect = __import__("PySide6.QtWidgets", fromlist=["QGraphicsOpacityEffect"]).QGraphicsOpacityEffect(bubble)
        bubble.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", bubble)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start(QPropertyAnimation.DeleteWhenStopped)

    def _scroll_to_bottom(self):
        """Debounced scroll: coalesces per-token calls into one scroll every 50ms."""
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

    def _update_title(self, title: str):
        self.title_label.setText(title)

    def _update_branch_label(self, conv: dict):
        if not conv:
            self.branch_label.setVisible(False)
            return
        current = conv.get("current_branch", "main")
        name = conv.get("branches", {}).get(current, {}).get("name", current)
        if name != "main":
            self.branch_label.setText(f"⎇ {name}")
            self.branch_label.setVisible(True)
        else:
            self.branch_label.setVisible(False)

    def _update_ctx(self):
        if not self._mm.is_loaded():
            self.ctx_label.setText("—")
            return
        info = self._mm.context_info()
        pct = int(info["ratio"] * 100)
        self.ctx_label.setText(f"{pct}% ctx")
        color = "#ef4444" if pct > 85 else "#f59e0b" if pct > 70 else "#52525b"
        self.ctx_label.setStyleSheet(f"font-size:11px;color:{color}")

    def update_mcp_status(self, status: dict):
        connected = [n for n, ok in status.items() if ok]
        if connected:
            self.mcp_status.setText("MCP: " + ", ".join(connected))
            self.mcp_status.setVisible(True)
        else:
            self.mcp_status.setVisible(False)

    # ── Image attachment ──────────────────────────────────────────────────────

    def _browse_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Attach Image", "",
                                               "Images (*.png *.jpg *.jpeg *.gif *.webp)")
        if path:
            self._attach_image(path)

    def _attach_image(self, path: str):
        self._pending_image = path
        self.attach_label.setText(f"📎 {Path(path).name}")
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

    def _image_to_b64(self, path: str) -> tuple[str, str]:
        ext = Path(path).suffix.lower().lstrip(".")
        mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                "gif": "image/gif", "webp": "image/webp"}.get(ext, "image/png")
        with open(path, "rb") as f:
            return mime, base64.b64encode(f.read()).decode()

    # ── Quick actions ─────────────────────────────────────────────────────────

    def _on_transform_requested(self, action: str, text: str):
        prompts = {
            "shorter": "Please make your previous response shorter and more concise.",
            "longer": "Please expand your previous response with more detail and examples.",
            "continue": "Please continue from where you left off.",
        }
        prompt_text = prompts.get(action, "")
        if prompt_text:
            self.input.setPlainText(prompt_text)
            self._send()

    # ── Pinned prompts ────────────────────────────────────────────────────────

    def _on_pinned_prompt(self, text: str):
        self.input.setPlainText(text)
        self.input.setFocus()

    # ── TPS HUD ──────────────────────────────────────────────────────────────

    def _on_tps_updated(self, tps: float):
        if tps > 0:
            self.tps_label.setText(f"{tps:.1f} tok/s")
            color = "#16a34a" if tps >= 10 else "#ca8a04" if tps >= 3 else "#dc2626"
            self.tps_label.setStyleSheet(f"font-size:11px;color:{color};font-weight:600")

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

    def _scroll_to_bubble(self, bubble: "MessageBubble"):
        self.scroll.ensureWidgetVisible(bubble)

    # ── TTS / Voice output ────────────────────────────────────────────────────

    def _on_speak_requested(self, text: str):
        if not self._tts:
            return
        if not self._tts.is_available():
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Voice Output",
                "Text-to-speech is not available on this platform.")
            return
        self._tts.speak(text)

    # ── Audio / transcription ─────────────────────────────────────────────────

    def _transcribe_audio(self, path: str):
        if self._transcribe_worker and self._transcribe_worker.isRunning():
            return
        self.transcribe_bar.setVisible(True)
        self.transcribe_status.setText(f"🎙 Transcribing {Path(path).name}…")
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
        self.transcribe_status.setText(f"⚠ Transcription failed: {msg}")
        self.transcribe_status.setStyleSheet("font-size:11px;color:#ef4444")
        self.input.setEnabled(True)
        QTimer.singleShot(5000, lambda: (
            self.transcribe_status.setVisible(False),
            self.transcribe_status.setStyleSheet("font-size:11px;color:#71717a"),
        ))

    def _toggle_recording(self, checked: bool):
        if checked:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        try:
            import sounddevice as sd
            import soundfile as sf
            import tempfile, numpy as np
        except ImportError:
            QMessageBox.warning(
                self, "Missing dependency",
                "Install sounddevice and soundfile to record audio:\n"
                "pip install sounddevice soundfile"
            )
            self.btn_mic.setChecked(False)
            return

        import tempfile, os as _os
        _fd, self._record_path = tempfile.mkstemp(suffix=".wav")
        _os.close(_fd)
        self._recorded_frames = []
        self._sample_rate = 16000

        import sounddevice as sd

        def callback(indata, frames, time, status):
            self._recorded_frames.append(indata.copy())

        self._stream = sd.InputStream(
            samplerate=self._sample_rate,
            channels=1,
            dtype="float32",
            callback=callback,
        )
        self._stream.start()
        self.btn_mic.setStyleSheet("color:#ef4444")
        self.transcribe_status.setText("🔴 Recording… click 🎙 again to stop")
        self.transcribe_status.setVisible(True)

    def _stop_recording(self):
        self.btn_mic.setStyleSheet("")
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass

        if not self._recorded_frames:
            self.transcribe_status.setVisible(False)
            return

        import numpy as np, soundfile as sf
        audio = np.concatenate(self._recorded_frames, axis=0)
        sf.write(self._record_path, audio, self._sample_rate)
        self._transcribe_audio(self._record_path)

    # ── System prompt ─────────────────────────────────────────────────────────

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

    # ── Edit & Regenerate ──────────────────────────────────────────────────────

    def _on_edit_message(self, text: str, msg_index: int):
        if not self._conv:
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
        if not self._conv:
            return
        messages = self._cm.get_branch_messages(self._conv)
        if msg_index < 1 or msg_index >= len(messages):
            return
        truncated = messages[:msg_index]
        self._cm.set_branch_messages(self._conv, truncated)
        self.set_conversation(self._conv)
        self._resend_last(truncated)

    def _resend_last(self, messages: list):
        if not messages or not self._mm.is_loaded():
            return
        if self._cm.should_compress(self._mm):
            # compress() calls model_manager.complete() — run off the UI thread
            import threading as _t
            _compressed: list = []
            _done_ev = _t.Event()

            def _do_compress():
                try:
                    _compressed.append(
                        self._cm.compress(messages, self._mm, self._sm.all())
                    )
                except Exception:
                    _compressed.append(messages)
                _done_ev.set()

            _t.Thread(target=_do_compress, daemon=True).start()
            _done_ev.wait(timeout=30)
            messages = _compressed[0] if _compressed else messages
            self.compress_bar.setVisible(True)
        mode = self.thinking_bar.current_mode()
        model_name = self._mm.model_name()
        final_messages = apply_thinking_mode(messages, mode, model_name)
        cfg = THINKING_MODES.get(mode, THINKING_MODES["high"])
        s = self._sm.all().get("model", {})
        gen = {
            "max_tokens": s.get("max_tokens", 2048),
            "temperature": cfg["temperature"],
            "top_p": cfg["top_p"],
            "top_k": s.get("top_k", 40),
            "repeat_penalty": s.get("repeat_penalty", 1.1),
        }
        conv_id = self._conv["id"]
        branch = self._conv.get("current_branch", "main")
        self._cm.load_kv(self._mm, conv_id, branch)
        self._current_bubble = MessageBubble("assistant")
        self._insert_bubble(self._current_bubble)
        self._set_generating(True)
        self._show_welcome(False)
        self._worker = InferenceWorker(self._mm, final_messages, gen)
        self._worker.token_received.connect(self._on_token)
        self._worker.think_token_received.connect(self._on_think_token)
        self._worker.finished.connect(lambda full: self._on_regen_finished(full, messages))
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_regen_finished(self, full_text: str, prev_messages: list):
        self._set_generating(False)
        if not self._conv:
            return
        new_messages = list(prev_messages) + [{"role": "assistant", "content": full_text}]
        self._cm.set_branch_messages(self._conv, new_messages)
        conv_id = self._conv["id"]
        branch = self._conv.get("current_branch", "main")
        self._cm.save_kv(self._mm, conv_id, branch)
        self._update_ctx()
        self._scroll_to_bottom()

    # ── Sending ───────────────────────────────────────────────────────────────

    def _send(self):
        if not self._conv:
            return
        text = self.input.toPlainText().strip()
        if not text and not self._pending_image:
            return
        if not self._mm.is_loaded():
            self._show_system_message("No model loaded. Load a model in Settings.")
            return

        self.input.clear()
        self._show_welcome(False)

        messages = self._cm.get_branch_messages(self._conv)

        # Build user message (possibly multimodal)
        if self._pending_image:
            # Encode image on a worker thread to avoid freezing the UI for large files
            import threading as _threading
            _img_path = self._pending_image
            _img_result: list = []
            _done = _threading.Event()

            def _encode():
                try:
                    _img_result.append(self._image_to_b64(_img_path))
                except Exception:
                    _img_result.append(("image/png", ""))
                _done.set()

            _t = _threading.Thread(target=_encode, daemon=True)
            _t.start()
            _done.wait(timeout=10)
            mime, b64 = _img_result[0] if _img_result else ("image/png", "")
            user_content = [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                {"type": "text", "text": text or "What's in this image?"},
            ]
            user_msg = {"role": "user", "content": user_content}
            display_text = text or "What's in this image?"
        else:
            user_msg = {"role": "user", "content": text}
            display_text = text

        messages = messages + [user_msg]
        msg_idx = len(messages) - 1

        user_bubble = MessageBubble("user", msg_idx)
        user_bubble.set_full_text(display_text)
        user_bubble.edit_requested.connect(self._on_edit_message)
        if self._pending_image:
            user_bubble.set_image(self._pending_image)
        self._insert_bubble(user_bubble)
        self._scroll_to_bottom()
        self._clear_image()

        if self._cm.should_compress(self._mm):
            # compress() calls model_manager.complete() — run off the UI thread
            import threading as _t2
            _compressed2: list = []
            _done_ev2 = _t2.Event()

            def _do_compress2():
                try:
                    _compressed2.append(
                        self._cm.compress(messages, self._mm, self._sm.all())
                    )
                except Exception:
                    _compressed2.append(messages)
                _done_ev2.set()

            _t2.Thread(target=_do_compress2, daemon=True).start()
            _done_ev2.wait(timeout=30)
            messages = _compressed2[0] if _compressed2 else messages
            self.compress_bar.setVisible(True)

        # Inject persistent persona instructions
        persona = self._sm.get("persona.text", "").strip()
        if persona:
            if messages and messages[0].get("role") == "system":
                messages[0] = dict(messages[0])
                messages[0]["content"] = persona + "\n\n" + messages[0]["content"]
            else:
                messages = [{"role": "system", "content": persona}] + messages

        # Inject personalised memory context via persona_engine
        if self._memory_vault:
            base_sys = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""
            messages = inject_into_messages(messages, self._memory_vault, text, base_sys)

        # Inject RAG context from indexed documents
        if self._rag_engine:
            messages = self._rag_engine.build_messages(text, messages)

        mode = self.thinking_bar.current_mode()
        model_name = self._mm.model_name()
        final_messages = apply_thinking_mode(messages, mode, model_name)

        cfg = THINKING_MODES.get(mode, THINKING_MODES["high"])
        s = self._sm.all().get("model", {})
        gen = {
            "max_tokens": s.get("max_tokens", 2048),
            "temperature": cfg["temperature"],
            "top_p": cfg["top_p"],
            "top_k": s.get("top_k", 40),
            "repeat_penalty": s.get("repeat_penalty", 1.1),
        }

        conv_id = self._conv["id"]
        branch = self._conv.get("current_branch", "main")
        self._cm.load_kv(self._mm, conv_id, branch)

        self._current_bubble = MessageBubble("assistant")
        self._insert_bubble(self._current_bubble)
        self._set_generating(True)
        self._gen_start = time.monotonic()
        self._token_count = 0

        self._worker = InferenceWorker(self._mm, final_messages, gen)
        self._worker.token_received.connect(self._on_token)
        self._worker.think_token_received.connect(self._on_think_token)
        self._worker.finished.connect(lambda full: self._on_finished(full, user_msg, messages))
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_token(self, tok: str):
        self._token_count += 1
        if self._current_bubble:
            self._current_bubble.append_text(tok)
        self._scroll_to_bottom()

    def _on_think_token(self, tok: str):
        if self._current_bubble:
            self._current_bubble.append_think(tok)

    def _on_finished(self, full_text: str, user_msg: dict, prev_messages: list):
        # Compute and emit TPS
        elapsed = time.monotonic() - self._gen_start
        if elapsed > 0.5 and self._token_count > 5:
            self._last_tps = self._token_count / elapsed
            self.tps_updated.emit(self._last_tps)
            if self._last_tps < 3.0:
                self._slow_bar.setVisible(True)
        self._set_generating(False)
        if not self._conv:
            return

        new_messages = list(prev_messages)
        if not new_messages or new_messages[-1] != user_msg:
            new_messages.append(user_msg)
        new_messages.append({"role": "assistant", "content": full_text})
        self._cm.set_branch_messages(self._conv, new_messages)

        conv_id = self._conv["id"]
        branch = self._conv.get("current_branch", "main")
        self._cm.save_kv(self._mm, conv_id, branch)

        # Auto-title on first assistant reply — model-generated
        is_first = sum(1 for m in new_messages if m.get("role") == "user") == 1
        if is_first and self._conv.get("title", "New Chat") == "New Chat":
            if self._mm.is_loaded():
                self._title_worker = AutoTitleWorker(self._mm, new_messages, parent=self)
                def _apply_title(t):
                    self._conv["title"] = t
                    self._update_title(t)
                    self.title_changed.emit(t)
                self._title_worker.title_ready.connect(_apply_title)
                self._title_worker.start()
            else:
                first_user = next(
                    (m["content"] if isinstance(m["content"], str) else ""
                     for m in new_messages if m.get("role") == "user"), "")
                title = first_user[:50].strip().split("\n")[0]
                if title:
                    self._conv["title"] = title
                    self._update_title(title)
                    self.title_changed.emit(title)

        self._update_ctx()
        self._scroll_to_bottom()

        # Background toast when window is not focused
        if should_notify():
            snippet = full_text[:80].replace("\n", " ")
            send_toast("Nexus", snippet)

        # Auto-extract facts every 5 turns and only when content looks extractable
        if self._memory_vault and self._mm.is_loaded():
            self._extract_turn_counter += 1
            user_text = user_msg.get("content", "") if isinstance(user_msg.get("content"), str) else ""
            if self._extract_turn_counter % 5 == 0 and should_extract(user_text + " " + full_text):
                self._run_memory_extraction(new_messages)

        # Emit artifact signal if the response contains an artifact block
        from ui.canvas_panel import extract_artifacts
        artifacts = extract_artifacts(full_text)
        if artifacts:
            a = artifacts[0]
            self.artifact_ready.emit(a['type'], a['content'])

        # Notify parent so it can run async memory extraction + style learning
        self.conversation_finished.emit(new_messages)

    def _run_memory_extraction(self, messages: list):
        """Extract user facts from the conversation and store in vault (background QThread)."""
        prompt = extract_facts_prompt(messages)
        if not prompt:
            return
        vault = self._memory_vault
        mm = self._mm

        class _ExtractWorker(QThread):
            def run(self_):
                try:
                    output = mm.complete(
                        [{"role": "user", "content": prompt}],
                        {"max_tokens": 200, "temperature": 0.2},
                    )
                    facts = parse_extracted_facts(output)
                    for fact in facts:
                        vault.remember("facts", fact)
                except Exception:
                    pass

        prev = getattr(self, "_extract_worker", None)
        if prev is not None and prev.isRunning():
            return  # skip this cycle; previous extraction still in progress
        self._extract_worker = _ExtractWorker()
        self._extract_worker.start()

    def _on_error(self, msg: str):
        self._set_generating(False)
        self._show_system_message(f"Error: {msg}")

    def _stop(self):
        if self._worker:
            self._worker.stop()

    def _set_generating(self, generating: bool):
        self.btn_send.setVisible(not generating)
        self.btn_stop.setVisible(generating)
        self.input.setEnabled(not generating)
        self.generation_state_changed.emit(generating)

    def _show_system_message(self, text: str):
        lbl = QLabel(text)
        lbl.setStyleSheet("color:#71717a;font-size:12px;padding:4px 24px")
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
            self, "Export Conversation", f"{safe}.md",
            "Markdown (*.md);;PDF (*.pdf)"
        )
        if not path:
            return
        if selected == "PDF (*.pdf)":
            self._export_conversation_pdf()
            return
        lines = [f"# {title}\n"]
        for m in messages:
            role = m.get("role", "")
            content = m.get("content", "")
            if isinstance(content, list):
                content = " ".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
            if role == "system":
                lines.append(f"> **System:** {content}\n")
            elif role == "user":
                lines.append(f"## You\n{content}\n")
            elif role == "assistant":
                lines.append(f"## Nexus\n{content}\n")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def _show_slow_explainer(self):
        """Explain why generation is slow and how to fix it."""
        msg = QMessageBox(self)
        msg.setWindowTitle("Why is generation slow?")
        msg.setIcon(QMessageBox.Information)
        tps_text = f"{self._last_tps:.1f} tokens/sec" if self._last_tps > 0 else "< 3 tokens/sec"
        msg.setText(
            f"<b>Current speed: {tps_text}</b><br><br>"
            "Fast generation requires GPU offloading. Common causes:"
        )
        msg.setInformativeText(
            "• GPU layers = 0: open Settings → Model → GPU Layers and set to max\n"
            "• No GPU detected: Nexus may be running the CPU-only build\n"
            "• Model too large for VRAM: try a smaller quantization (Q4_K_M)\n"
            "• iGPU detected but slow: integrated graphics share RAM bandwidth\n\n"
            "Tip: 'Est. TPS' in the Model Browser shows expected speed for each model."
        )
        msg.exec()

    def _export_conversation_pdf(self):
        """Export conversation to PDF via Qt's print system."""
        if not self._conv:
            return
        messages = self._cm.get_branch_messages(self._conv)
        if not messages:
            return
        title = self._conv.get("title", "conversation")
        safe = re.sub(r"[^\w\s-]", "", title)[:50]
        path, _ = QFileDialog.getSaveFileName(self, "Export as PDF", f"{safe}.pdf", "PDF (*.pdf)")
        if not path:
            return
        try:
            from PySide6.QtPrintSupport import QPrinter
            from PySide6.QtGui import QTextDocument
            printer = QPrinter(QPrinter.HighResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(path)
            doc = QTextDocument()
            html_lines = [f"<h1>{title}</h1>"]
            for m in messages:
                role = m.get("role", "")
                content = m.get("content", "")
                if isinstance(content, list):
                    content = " ".join(p.get("text", "") for p in content if isinstance(p, dict))
                if role == "system":
                    html_lines.append(f"<p><i><b>System:</b> {content}</i></p>")
                elif role == "user":
                    html_lines.append(f"<h3>You</h3><p>{content}</p>")
                elif role == "assistant":
                    html_lines.append(f"<h3>Nexus</h3><p>{content}</p>")
            doc.setHtml("".join(html_lines))
            doc.print_(printer)
        except ImportError:
            QMessageBox.warning(self, "PDF Export", "PDF export requires PySide6.QtPrintSupport.")
        except Exception as e:
            QMessageBox.warning(self, "PDF Export Failed", str(e))

    def save_kv_before_switch(self):
        if self._conv and self._mm.is_loaded():
            self._cm.save_kv(self._mm, self._conv["id"], self._conv.get("current_branch", "main"))
