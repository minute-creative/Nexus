import re
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QScrollArea, QPlainTextEdit, QTextBrowser, QFrame, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QKeyEvent, QFont

from backend.model_manager import InferenceWorker, apply_thinking_mode, THINKING_MODES
from backend.context_manager import ContextManager

# Syntax highlighting token colors (dark theme)
_LANG_KEYWORDS = {
    "python": r"\b(def|class|import|from|return|if|elif|else|for|while|try|except|finally|with|as|pass|break|continue|lambda|yield|async|await|True|False|None|and|or|not|in|is)\b",
    "javascript": r"\b(function|const|let|var|return|if|else|for|while|try|catch|finally|class|import|export|from|async|await|new|this|typeof|instanceof|true|false|null|undefined)\b",
    "typescript": r"\b(function|const|let|var|return|if|else|for|while|try|catch|finally|class|import|export|from|async|await|new|this|typeof|interface|type|enum|true|false|null|undefined)\b",
    "bash": r"\b(if|then|else|fi|for|do|done|while|case|esac|function|return|echo|export|source|cd|ls|mkdir|rm|cp|mv)\b",
}

_CSS_COLORS = {
    "keyword": "#c792ea",
    "string": "#c3e88d",
    "comment": "#546e7a",
    "number": "#f78c6c",
    "builtin": "#82aaff",
    "func": "#82aaff",
}


def _highlight_code(code: str, lang: str) -> str:
    lang = lang.lower().strip()
    html = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    # Comments
    if lang in ("python", "bash", ""):
        html = re.sub(r"(#[^\n]*)", f'<span style="color:{_CSS_COLORS["comment"]}">\\1</span>', html)
    if lang in ("javascript", "typescript", "java", "c", "cpp", "go"):
        html = re.sub(r"(//[^\n]*)", f'<span style="color:{_CSS_COLORS["comment"]}">\\1</span>', html)
        html = re.sub(r"(/\*.*?\*/)", f'<span style="color:{_CSS_COLORS["comment"]}">\\1</span>', html, flags=re.DOTALL)

    # Strings
    html = re.sub(r'("(?:[^"\\]|\\.)*")', f'<span style="color:{_CSS_COLORS["string"]}">\\1</span>', html)
    html = re.sub(r"('(?:[^'\\]|\\.)*')", f'<span style="color:{_CSS_COLORS["string"]}">\\1</span>', html)

    # Numbers
    html = re.sub(r"\b(\d+\.?\d*)\b", f'<span style="color:{_CSS_COLORS["number"]}">\\1</span>', html)

    # Keywords
    kw_pattern = _LANG_KEYWORDS.get(lang, "")
    if kw_pattern:
        html = re.sub(kw_pattern, f'<span style="color:{_CSS_COLORS["keyword"]};font-weight:bold">\\1</span>', html)

    return html.replace("\n", "<br>").replace("  ", "&nbsp;&nbsp;")


def _md_to_html(text: str) -> str:
    # Fenced code blocks with syntax highlighting
    def replace_code_block(m):
        lang = m.group(1) or ""
        code = m.group(2)
        highlighted = _highlight_code(code, lang)
        lang_label = f'<span style="color:#546e7a;font-size:11px">{lang}</span>' if lang else ""
        return (
            f'<div style="background:#0d1117;border:1px solid #27272a;border-radius:8px;'
            f'margin:8px 0;padding:0">'
            f'<div style="padding:4px 12px;border-bottom:1px solid #1f1f23;display:flex;justify-content:space-between">'
            f'{lang_label}</div>'
            f'<pre style="margin:0;padding:12px;font-family:\'Cascadia Code\',\'Fira Code\',Consolas,monospace;'
            f'font-size:13px;line-height:1.5;overflow-x:auto;white-space:pre-wrap">{highlighted}</pre></div>'
        )

    text = re.sub(r"```(\w*)\n(.*?)```", replace_code_block, text, flags=re.DOTALL)

    # Inline code
    text = re.sub(r"`([^`\n]+)`",
        r'<code style="background:#1e1e2e;border:1px solid #27272a;border-radius:3px;'
        r'padding:1px 5px;font-family:Consolas,monospace;font-size:12px;color:#c3e88d">\1</code>', text)

    # Bold / italic
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><em>\1</em></b>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)

    # Headings
    text = re.sub(r"^#{3}\s+(.+)$", r'<h3 style="margin:12px 0 4px">\1</h3>', text, flags=re.MULTILINE)
    text = re.sub(r"^#{2}\s+(.+)$", r'<h2 style="margin:14px 0 6px">\1</h2>', text, flags=re.MULTILINE)
    text = re.sub(r"^#{1}\s+(.+)$", r'<h1 style="margin:16px 0 8px">\1</h1>', text, flags=re.MULTILINE)

    # Horizontal rule
    text = re.sub(r"^---$", r'<hr style="border:none;border-top:1px solid #27272a;margin:12px 0">', text, flags=re.MULTILINE)

    # Tables
    def replace_table(m):
        rows = m.group(0).strip().split("\n")
        html = '<table style="border-collapse:collapse;width:100%;margin:8px 0">'
        for i, row in enumerate(rows):
            if re.match(r"^\|[-| ]+\|$", row.strip()):
                continue
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            tag = "th" if i == 0 else "td"
            style = 'style="border:1px solid #27272a;padding:6px 12px;text-align:left;' + \
                    ('background:#18181b;font-weight:600' if i == 0 else 'background:#0d0d0f') + '"'
            html += "<tr>" + "".join(f"<{tag} {style}>{c}</{tag}>" for c in cells) + "</tr>"
        html += "</table>"
        return html

    text = re.sub(r"(\|.+\|\n)+", replace_table, text)

    # Bullet lists
    def replace_list(m):
        items = re.findall(r"^[-*]\s+(.+)$", m.group(0), re.MULTILINE)
        return '<ul style="margin:4px 0;padding-left:20px">' + \
               "".join(f'<li style="margin:2px 0">{i}</li>' for i in items) + "</ul>"

    text = re.sub(r"((?:^[-*]\s+.+$\n?)+)", replace_list, text, flags=re.MULTILINE)

    # Numbered lists
    def replace_numbered(m):
        items = re.findall(r"^\d+\.\s+(.+)$", m.group(0), re.MULTILINE)
        return '<ol style="margin:4px 0;padding-left:20px">' + \
               "".join(f'<li style="margin:2px 0">{i}</li>' for i in items) + "</ol>"

    text = re.sub(r"((?:^\d+\.\s+.+$\n?)+)", replace_numbered, text, flags=re.MULTILINE)

    # Paragraphs
    text = re.sub(r"\n{2,}", "</p><p>", text)
    text = text.replace("\n", "<br>")
    return f'<p style="margin:0;line-height:1.6">{text}</p>'


class ThinkingBar(QWidget):
    mode_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        lbl = QLabel("Thinking:")
        lbl.setStyleSheet("font-size: 12px; color: #71717a;")
        layout.addWidget(lbl)

        self._buttons = {}
        icons = {"low": "⚡ Low", "medium": "⚡⚡ Mid", "high": "⚡⚡⚡ High"}
        for mode, label in icons.items():
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setFixedHeight(26)
            btn.setStyleSheet("""
                QPushButton { font-size: 11px; padding: 2px 8px; border-radius: 4px; }
                QPushButton:checked { background: #2563eb; color: white; border: none; }
            """)
            btn.clicked.connect(lambda _, m=mode: self._select(m))
            self._buttons[mode] = btn
            layout.addWidget(btn)

        layout.addStretch()
        self._select("medium")

    def _select(self, mode: str):
        for m, btn in self._buttons.items():
            btn.setChecked(m == mode)
        self.mode_changed.emit(mode)

    def current_mode(self) -> str:
        for m, btn in self._buttons.items():
            if btn.isChecked():
                return m
        return "medium"

    def set_mode(self, mode: str):
        self._select(mode)


class MessageBubble(QWidget):
    def __init__(self, role: str, parent=None):
        super().__init__(parent)
        self.role = role
        self._full_text = ""
        self._think_text = ""
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        role_label = QLabel("You" if self.role == "user" else "Nexus")
        role_label.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {'#a78bfa' if self.role != 'user' else '#60a5fa'};"
        )
        layout.addWidget(role_label)

        # Thinking collapsible
        self.think_container = QWidget()
        think_layout = QVBoxLayout(self.think_container)
        think_layout.setContentsMargins(0, 0, 0, 0)
        think_layout.setSpacing(2)

        self.btn_think_toggle = QPushButton("▶ Show thinking")
        self.btn_think_toggle.setStyleSheet(
            "font-size: 11px; color: #71717a; background: transparent; border: none; text-align: left; padding: 0;"
        )
        self.btn_think_toggle.setCheckable(True)
        self.btn_think_toggle.clicked.connect(self._toggle_think)
        think_layout.addWidget(self.btn_think_toggle)

        self.think_browser = QTextBrowser()
        self.think_browser.setStyleSheet(
            "background: #111113; border: 1px solid #27272a; border-radius: 6px; "
            "color: #71717a; font-size: 12px; padding: 8px; font-style: italic;"
        )
        self.think_browser.setVisible(False)
        self.think_browser.setMaximumHeight(200)
        think_layout.addWidget(self.think_browser)

        self.think_container.setVisible(False)
        layout.addWidget(self.think_container)

        # Main content
        self.content = QTextBrowser()
        self.content.setOpenExternalLinks(True)
        self.content.setStyleSheet("background: transparent; border: none; color: #f4f4f5;")
        self.content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        layout.addWidget(self.content)

        bg = "#1e1e24" if self.role == "user" else "#111113"
        self.setStyleSheet(f"background: {bg}; border-radius: 10px;")

    def _toggle_think(self, checked: bool):
        self.think_browser.setVisible(checked)
        self.btn_think_toggle.setText("▼ Hide thinking" if checked else "▶ Show thinking")

    def set_full_text(self, text: str):
        self._full_text = text
        self.content.setHtml(_md_to_html(text))

    def append_text(self, token: str):
        self._full_text += token
        self.content.setHtml(_md_to_html(self._full_text))

    def append_think(self, token: str):
        self._think_text += token
        self.think_container.setVisible(True)
        self.think_browser.setPlainText(self._think_text)


class ChatInput(QPlainTextEdit):
    submit = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("Message Nexus… (Enter to send, Shift+Enter for newline)")
        self.setMaximumHeight(120)
        self.setMinimumHeight(44)
        self.document().contentsChanged.connect(self._resize)

    def _resize(self):
        h = min(120, max(44, self.document().size().height() + 20))
        self.setFixedHeight(int(h))

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key_Return and not (event.modifiers() & Qt.ShiftModifier):
            self.submit.emit()
        else:
            super().keyPressEvent(event)


class ChatWidget(QWidget):
    def __init__(self, model_manager, context_manager: ContextManager, settings_manager, mcp_manager, parent=None):
        super().__init__(parent)
        self._mm = model_manager
        self._cm = context_manager
        self._sm = settings_manager
        self._mcpm = mcp_manager
        self._conv = None
        self._worker = None
        self._current_bubble = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top bar
        topbar = QWidget()
        topbar.setFixedHeight(48)
        topbar.setStyleSheet("background: #0d0d0f; border-bottom: 1px solid #27272a;")
        tb_layout = QHBoxLayout(topbar)
        tb_layout.setContentsMargins(16, 0, 16, 0)

        self.title_label = QLabel("New Chat")
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        tb_layout.addWidget(self.title_label)

        self.branch_label = QLabel()
        self.branch_label.setStyleSheet(
            "font-size: 11px; color: #71717a; padding: 2px 8px; background: #18181b; border-radius: 4px;"
        )
        self.branch_label.setVisible(False)
        tb_layout.addWidget(self.branch_label)

        tb_layout.addStretch()

        self.ctx_label = QLabel("0%")
        self.ctx_label.setStyleSheet("font-size: 11px; color: #52525b;")
        tb_layout.addWidget(self.ctx_label)

        self.btn_export = QPushButton("↓")
        self.btn_export.setFixedSize(32, 32)
        self.btn_export.setToolTip("Export conversation")
        self.btn_export.clicked.connect(self._export_conversation)
        tb_layout.addWidget(self.btn_export)

        self.btn_browser = QPushButton("🌐")
        self.btn_browser.setFixedSize(32, 32)
        self.btn_browser.setToolTip("Browser tool")
        tb_layout.addWidget(self.btn_browser)

        layout.addWidget(topbar)

        # Compression notice
        self.compress_bar = QLabel("⚡ Context compressed to save space")
        self.compress_bar.setStyleSheet(
            "background: #1a1a2e; color: #60a5fa; font-size: 11px; padding: 4px 16px; border-bottom: 1px solid #27272a;"
        )
        self.compress_bar.setVisible(False)
        layout.addWidget(self.compress_bar)

        # Messages scroll area
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("border: none;")

        self.messages_widget = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_widget)
        self.messages_layout.setContentsMargins(24, 24, 24, 24)
        self.messages_layout.setSpacing(12)
        self.messages_layout.addStretch()
        self.scroll.setWidget(self.messages_widget)
        layout.addWidget(self.scroll, 1)

        # Input area
        input_area = QWidget()
        input_area.setStyleSheet("background: #0d0d0f; border-top: 1px solid #27272a;")
        ia_layout = QVBoxLayout(input_area)
        ia_layout.setContentsMargins(16, 8, 16, 12)
        ia_layout.setSpacing(6)

        self.thinking_bar = ThinkingBar()
        ia_layout.addWidget(self.thinking_bar)

        self.mcp_status = QLabel()
        self.mcp_status.setStyleSheet("font-size: 11px; color: #52525b;")
        self.mcp_status.setVisible(False)
        ia_layout.addWidget(self.mcp_status)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.input = ChatInput()
        self.input.submit.connect(self._send)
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

        ia_layout.addLayout(input_row)
        layout.addWidget(input_area)

    def set_conversation(self, conv: dict):
        self._conv = conv
        self._clear_messages()
        messages = self._cm.get_branch_messages(conv)
        for msg in messages:
            if msg.get("role") == "system":
                continue
            bubble = MessageBubble(msg["role"])
            bubble.set_full_text(msg["content"])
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
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, bubble)

    def _scroll_to_bottom(self):
        from PySide6.QtCore import QTimer
        QTimer.singleShot(50, lambda: self.scroll.verticalScrollBar().setValue(
            self.scroll.verticalScrollBar().maximum()
        ))

    def _update_title(self, title: str):
        self.title_label.setText(title)

    def _update_branch_label(self, conv: dict):
        if not conv:
            self.branch_label.setVisible(False)
            return
        current = conv.get("current_branch", "main")
        branches = conv.get("branches", {})
        name = branches.get(current, {}).get("name", current)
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
        self.ctx_label.setStyleSheet(f"font-size: 11px; color: {color};")

    def update_mcp_status(self, status: dict):
        connected = [name for name, ok in status.items() if ok]
        if connected:
            self.mcp_status.setText("MCP: " + ", ".join(connected))
            self.mcp_status.setVisible(True)
        else:
            self.mcp_status.setVisible(False)

    def _send(self):
        if not self._conv:
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        if not self._mm.is_loaded():
            self._show_system_message("No model loaded. Load a model in Settings.")
            return

        self.input.clear()

        messages = self._cm.get_branch_messages(self._conv)
        messages = messages + [{"role": "user", "content": text}]

        user_bubble = MessageBubble("user")
        user_bubble.set_full_text(text)
        self._insert_bubble(user_bubble)
        self._scroll_to_bottom()

        if self._cm.should_compress(self._mm):
            messages = self._cm.compress(messages, self._mm, self._sm.all())
            self.compress_bar.setVisible(True)

        mode = self.thinking_bar.current_mode()
        model_name = self._mm.model_name()
        final_messages = apply_thinking_mode(messages, mode, model_name)

        cfg = THINKING_MODES.get(mode, THINKING_MODES["medium"])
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

        self._worker = InferenceWorker(self._mm, final_messages, gen)
        self._worker.token_received.connect(self._on_token)
        self._worker.think_token_received.connect(self._on_think_token)
        self._worker.finished.connect(lambda full: self._on_finished(full, text, messages))
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_token(self, tok: str):
        if self._current_bubble:
            self._current_bubble.append_text(tok)
        self._scroll_to_bottom()

    def _on_think_token(self, tok: str):
        if self._current_bubble:
            self._current_bubble.append_think(tok)

    def _on_finished(self, full_text: str, user_text: str, prev_messages: list):
        self._set_generating(False)
        if not self._conv:
            return

        new_messages = list(prev_messages)
        if not new_messages or new_messages[-1].get("content") != user_text:
            new_messages.append({"role": "user", "content": user_text})
        new_messages.append({"role": "assistant", "content": full_text})

        self._cm.set_branch_messages(self._conv, new_messages)

        conv_id = self._conv["id"]
        branch = self._conv.get("current_branch", "main")
        self._cm.save_kv(self._mm, conv_id, branch)

        self._update_ctx()
        self._scroll_to_bottom()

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

    def _show_system_message(self, text: str):
        lbl = QLabel(text)
        lbl.setStyleSheet("color: #71717a; font-size: 12px; padding: 4px 24px;")
        lbl.setWordWrap(True)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, lbl)
        self._scroll_to_bottom()

    def _export_conversation(self):
        if not self._conv:
            return
        from PySide6.QtWidgets import QFileDialog
        messages = self._cm.get_branch_messages(self._conv)
        title = self._conv.get("title", "conversation")
        safe_title = re.sub(r"[^\w\-_]", "_", title)[:50]
        path, _ = QFileDialog.getSaveFileName(self, "Export Conversation", f"{safe_title}.md", "Markdown (*.md)")
        if not path:
            return
        lines = [f"# {title}\n"]
        for m in messages:
            role = m.get("role", "")
            content = m.get("content", "")
            if role == "system":
                lines.append(f"> **System:** {content}\n")
            elif role == "user":
                lines.append(f"## You\n{content}\n")
            elif role == "assistant":
                lines.append(f"## Nexus\n{content}\n")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def save_kv_before_switch(self):
        if self._conv and self._mm.is_loaded():
            conv_id = self._conv["id"]
            branch = self._conv.get("current_branch", "main")
            self._cm.save_kv(self._mm, conv_id, branch)
