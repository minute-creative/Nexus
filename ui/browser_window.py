from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QLineEdit, QTextBrowser, QTabWidget, QPlainTextEdit,
)
from PySide6.QtCore import Qt, Signal

from backend.browser_tool import BrowserTool, BrowserAgentWorker


class BrowserWindow(QWidget):
    snapshot_to_chat = Signal(str)

    def __init__(self, model_manager, settings_manager, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("Nexus Browser")
        self.resize(900, 700)
        self._mm = model_manager
        self._sm = settings_manager
        self._browser = BrowserTool()
        self._agent_worker = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # Passive tab
        passive = QWidget()
        pl = QVBoxLayout(passive)
        pl.setSpacing(8)

        url_row = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://...")
        self.url_input.returnPressed.connect(self._navigate)
        url_row.addWidget(self.url_input)
        btn_go = QPushButton("Go")
        btn_go.setFixedWidth(60)
        btn_go.clicked.connect(self._navigate)
        url_row.addWidget(btn_go)
        pl.addLayout(url_row)

        self.page_text = QTextBrowser()
        self.page_text.setPlaceholderText("Page content will appear here…")
        pl.addWidget(self.page_text, 1)

        btn_row = QHBoxLayout()
        btn_snapshot = QPushButton("📸 Snapshot")
        btn_snapshot.clicked.connect(self._snapshot)
        btn_row.addWidget(btn_snapshot)
        btn_send_chat = QPushButton("Send to Chat ➜")
        btn_send_chat.setProperty("class", "primary")
        btn_send_chat.clicked.connect(self._send_to_chat)
        btn_row.addWidget(btn_send_chat)
        btn_row.addStretch()
        pl.addLayout(btn_row)
        self.tabs.addTab(passive, "Passive")

        # Agent tab
        agent = QWidget()
        al = QVBoxLayout(agent)
        al.setSpacing(8)

        goal_lbl = QLabel("Agent Goal:")
        goal_lbl.setStyleSheet("font-weight: 600;")
        al.addWidget(goal_lbl)
        self.goal_input = QPlainTextEdit()
        self.goal_input.setPlaceholderText("Describe what you want the agent to do…")
        self.goal_input.setMaximumHeight(80)
        al.addWidget(self.goal_input)

        agent_btns = QHBoxLayout()
        self.btn_run = QPushButton("▶ Run Agent")
        self.btn_run.setProperty("class", "primary")
        self.btn_run.clicked.connect(self._run_agent)
        agent_btns.addWidget(self.btn_run)
        self.btn_stop_agent = QPushButton("■ Stop")
        self.btn_stop_agent.setVisible(False)
        self.btn_stop_agent.clicked.connect(self._stop_agent)
        agent_btns.addWidget(self.btn_stop_agent)
        agent_btns.addStretch()
        al.addLayout(agent_btns)

        log_lbl = QLabel("Action Log:")
        log_lbl.setStyleSheet("font-weight: 600;")
        al.addWidget(log_lbl)
        self.agent_log = QTextBrowser()
        al.addWidget(self.agent_log, 1)
        self.tabs.addTab(agent, "Agent")

        self._last_snapshot = ""

    def _ensure_browser(self):
        if not self._browser.is_running():
            self._browser.start()

    def _navigate(self):
        url = self.url_input.text().strip()
        if not url.startswith("http"):
            url = "https://" + url
        self._ensure_browser()
        try:
            self._browser.navigate(url)
            snap = self._browser.snapshot()
            self.page_text.setPlainText(snap["text"])
            self._last_snapshot = (
                f"URL: {snap['url']}\nTitle: {snap['title']}\n\n{snap['text']}"
            )
        except Exception as e:
            self.page_text.setPlainText(f"Error: {e}")

    def _snapshot(self):
        if not self._browser.is_running():
            self.page_text.setPlainText("No browser running. Navigate to a URL first.")
            return
        snap = self._browser.snapshot()
        self.page_text.setPlainText(snap["text"])
        self._last_snapshot = f"URL: {snap['url']}\nTitle: {snap['title']}\n\n{snap['text']}"

    def _send_to_chat(self):
        if self._last_snapshot:
            self.snapshot_to_chat.emit(self._last_snapshot)

    def _run_agent(self):
        goal = self.goal_input.toPlainText().strip()
        if not goal:
            return
        if not self._mm.is_loaded():
            self.agent_log.append("No model loaded.")
            return
        self._ensure_browser()
        self.agent_log.clear()
        self.agent_log.append(f"Goal: {goal}\n")

        s = self._sm.all().get("model", {})
        gen = {
            "max_tokens": 512,
            "temperature": 0.3,
            "top_p": 0.9,
            "top_k": s.get("top_k", 40),
            "repeat_penalty": 1.0,
        }

        self.btn_run.setVisible(False)
        self.btn_stop_agent.setVisible(True)

        self._agent_worker = BrowserAgentWorker(self._browser, goal, self._mm, gen)
        self._agent_worker.step_done.connect(self._on_step)
        self._agent_worker.finished.connect(self._on_agent_done)
        self._agent_worker.error.connect(self._on_agent_error)
        self._agent_worker.start()

    def _on_step(self, step: int, action: str):
        self.agent_log.append(f"Step {step}: {action}")

    def _on_agent_done(self, result: str):
        self.agent_log.append(f"\n✓ Done: {result}")
        self.btn_run.setVisible(True)
        self.btn_stop_agent.setVisible(False)

    def _on_agent_error(self, msg: str):
        self.agent_log.append(f"\n✗ Error: {msg}")
        self.btn_run.setVisible(True)
        self.btn_stop_agent.setVisible(False)

    def _stop_agent(self):
        if self._agent_worker:
            self._agent_worker.stop()

    def closeEvent(self, event):
        if self._browser.is_running():
            self._browser.stop()
        super().closeEvent(event)
