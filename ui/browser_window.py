from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QLineEdit, QTextBrowser, QTabWidget, QPlainTextEdit,
)
from PySide6.QtCore import Qt, Signal, QThread

from backend.browser_tool import BrowserTool, BrowserAgentWorker


class _BrowserNavWorker(QThread):
    loaded = Signal(dict)
    failed = Signal(str)

    def __init__(self, browser_tool: BrowserTool, url: str = "", snapshot_only: bool = False, parent=None):
        super().__init__(parent)
        self._browser = browser_tool
        self._url = url
        self._snapshot_only = snapshot_only

    def run(self):
        try:
            if not self._browser.is_running():
                self._browser.start()
            if not self._snapshot_only and self._url:
                self._browser.navigate(self._url)
            snap = self._browser.snapshot()
            self.loaded.emit(snap)
        except Exception as e:
            self.failed.emit(str(e))


class BrowserWindow(QWidget):
    snapshot_to_chat = Signal(str)

    def __init__(self, model_manager, settings_manager, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("MiniKeep.ai Web Reader")
        self.resize(900, 700)
        self._mm = model_manager
        self._sm = settings_manager
        self._browser = BrowserTool()
        self._agent_worker = None
        self._nav_worker = None
        self._last_snapshot = ""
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
        pl.setContentsMargins(8, 10, 8, 8)

        url_row = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setAccessibleName("Website address")
        self.url_input.setPlaceholderText("https://...")
        self.url_input.returnPressed.connect(self._navigate)
        url_row.addWidget(self.url_input)
        self._btn_go = QPushButton("Open")
        self._btn_go.setFixedWidth(72)
        self._btn_go.clicked.connect(self._navigate)
        url_row.addWidget(self._btn_go)
        pl.addLayout(url_row)

        self.page_text = QTextBrowser()
        self.page_text.setPlaceholderText("Page text will appear here...")
        pl.addWidget(self.page_text, 1)

        btn_row = QHBoxLayout()
        self._btn_snapshot = QPushButton("Refresh Snapshot")
        self._btn_snapshot.clicked.connect(self._snapshot)
        btn_row.addWidget(self._btn_snapshot)
        btn_send_chat = QPushButton("Send to Chat")
        btn_send_chat.setProperty("class", "primary")
        btn_send_chat.clicked.connect(self._send_to_chat)
        btn_row.addWidget(btn_send_chat)
        btn_row.addStretch()
        pl.addLayout(btn_row)
        self.tabs.addTab(passive, "Web Reader")

        # Agent tab
        agent = QWidget()
        al = QVBoxLayout(agent)
        al.setSpacing(8)
        al.setContentsMargins(8, 10, 8, 8)

        goal_lbl = QLabel("Task Goal:")
        goal_lbl.setProperty("class", "heading")
        al.addWidget(goal_lbl)
        self.goal_input = QPlainTextEdit()
        self.goal_input.setAccessibleName("Web assistant goal")
        self.goal_input.setPlaceholderText("Describe what you want the assistant to do on the web...")
        self.goal_input.setMaximumHeight(80)
        al.addWidget(self.goal_input)

        agent_btns = QHBoxLayout()
        self.btn_run = QPushButton("Run Assistant")
        self.btn_run.setProperty("class", "primary")
        self.btn_run.clicked.connect(self._run_agent)
        agent_btns.addWidget(self.btn_run)
        self.btn_stop_agent = QPushButton("Stop")
        self.btn_stop_agent.setProperty("class", "danger")
        self.btn_stop_agent.setVisible(False)
        self.btn_stop_agent.clicked.connect(self._stop_agent)
        agent_btns.addWidget(self.btn_stop_agent)
        agent_btns.addStretch()
        al.addLayout(agent_btns)

        log_lbl = QLabel("Activity Log:")
        log_lbl.setProperty("class", "muted")
        al.addWidget(log_lbl)
        self.agent_log = QTextBrowser()
        al.addWidget(self.agent_log, 1)
        self.tabs.addTab(agent, "Web Assistant")

    def _navigate(self):
        from backend.compliance import is_enabled
        if is_enabled(self._sm):
            self.page_text.setPlainText("Disabled by Compliance mode: outbound web reader is turned off.")
            return
        if self._nav_worker and self._nav_worker.isRunning():
            return
        url = self.url_input.text().strip()
        if not url:
            return
        if not url.startswith("http"):
            url = "https://" + url
        self._btn_go.setEnabled(False)
        self._btn_snapshot.setEnabled(False)
        self.page_text.setPlainText(f"Loading {url}...")
        self._nav_worker = _BrowserNavWorker(self._browser, url=url, parent=self)
        self._nav_worker.loaded.connect(self._on_page_loaded)
        self._nav_worker.failed.connect(self._on_page_failed)
        self._nav_worker.start()

    def _snapshot(self):
        from backend.compliance import is_enabled
        if is_enabled(self._sm):
            self.page_text.setPlainText("Disabled by Compliance mode: outbound web reader is turned off.")
            return
        if not self._browser.is_running():
            self.page_text.setPlainText("Open a website URL above first.")
            return
        if self._nav_worker and self._nav_worker.isRunning():
            return
        self._btn_snapshot.setEnabled(False)
        self._nav_worker = _BrowserNavWorker(self._browser, snapshot_only=True, parent=self)
        self._nav_worker.loaded.connect(self._on_page_loaded)
        self._nav_worker.failed.connect(self._on_page_failed)
        self._nav_worker.start()

    def _on_page_loaded(self, snap: dict):
        self._btn_go.setEnabled(True)
        self._btn_snapshot.setEnabled(True)
        self.page_text.setPlainText(snap.get("text", ""))
        self._last_snapshot = f"URL: {snap.get('url', '')}\nTitle: {snap.get('title', '')}\n\n{snap.get('text', '')}"

    def _on_page_failed(self, msg: str):
        self._btn_go.setEnabled(True)
        self._btn_snapshot.setEnabled(True)
        self.page_text.setPlainText(f"Could not load page: {msg}")

    def _send_to_chat(self):
        if self._last_snapshot:
            self.snapshot_to_chat.emit(self._last_snapshot)

    def _run_agent(self):
        from backend.compliance import is_enabled
        if is_enabled(self._sm):
            self.agent_log.append("Disabled by Compliance mode: external web assistant is turned off.")
            return
        goal = self.goal_input.toPlainText().strip()
        if not goal:
            return
        if not self._mm.is_loaded():
            self.agent_log.append("Load an AI model first before starting the web assistant.")
            return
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

        # Ensure browser runs inside background setup if needed
        def _start_worker():
            self._agent_worker = BrowserAgentWorker(self._browser, goal, self._mm, gen)
            self._agent_worker.step_done.connect(self._on_step)
            self._agent_worker.finished.connect(self._on_agent_done)
            self._agent_worker.error.connect(self._on_agent_error)
            self._agent_worker.start()

        if not self._browser.is_running():
            self.agent_log.append("Starting browser...")
            self._nav_worker = _BrowserNavWorker(self._browser, snapshot_only=True, parent=self)
            self._nav_worker.loaded.connect(lambda _s: _start_worker())
            self._nav_worker.failed.connect(self._on_agent_error)
            self._nav_worker.start()
        else:
            _start_worker()

    def _on_step(self, step: int, action: str):
        self.agent_log.append(f"Step {step}: {action}")

    def _on_agent_done(self, result: str):
        self.agent_log.append(f"\nDone: {result}")
        self.btn_run.setVisible(True)
        self.btn_stop_agent.setVisible(False)

    def _on_agent_error(self, msg: str):
        self.agent_log.append(f"\nError: {msg}")
        self.btn_run.setVisible(True)
        self.btn_stop_agent.setVisible(False)

    def _stop_agent(self):
        if self._agent_worker:
            self._agent_worker.stop()

    def closeEvent(self, event):
        if self._browser.is_running():
            self._browser.stop()
        super().closeEvent(event)
