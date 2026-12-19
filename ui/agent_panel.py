"""Agent Panel — run agentic tasks and show step-by-step progress."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class AgentPanel(QWidget):
    """Left: task input + workflow list. Right: step log."""

    task_submitted = Signal(str)

    def __init__(self, agent_runner, automation_manager, parent=None):
        super().__init__(parent)
        self._runner   = agent_runner
        self._auto_mgr = automation_manager
        self._worker   = None
        self._setup_ui()
        self._refresh_workflows()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # ── Top: task input ───────────────────────────────────────────────────
        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(8, 8, 8, 4)
        top_layout.addWidget(QLabel("Task / Instruction"))
        self._task_input = QPlainTextEdit()
        self._task_input.setPlaceholderText(
            "Describe what you want MiniKeep.ai to do…\n"
            "e.g. 'List files in ~/Documents and summarise what you find.'"
        )
        self._task_input.setMaximumHeight(100)
        top_layout.addWidget(self._task_input)

        btn_row = QHBoxLayout()
        self._run_btn = QPushButton("Run Agent")
        self._run_btn.setProperty("class", "primary")
        self._run_btn.clicked.connect(self._on_run)
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setProperty("class", "danger")
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._on_stop)
        self._save_wf_btn = QPushButton("Save as Workflow")
        self._save_wf_btn.setProperty("class", "chip")
        self._save_wf_btn.clicked.connect(self._save_as_workflow)
        btn_row.addWidget(self._run_btn)
        btn_row.addWidget(self._stop_btn)
        btn_row.addWidget(self._save_wf_btn)
        btn_row.addStretch()
        top_layout.addLayout(btn_row)
        splitter.addWidget(top)

        # ── Middle: workflow list ─────────────────────────────────────────────
        wf_group = QGroupBox("Saved Workflows")
        wf_layout = QVBoxLayout(wf_group)
        self._wf_list = QListWidget()
        self._wf_list.setMaximumHeight(130)
        self._wf_list.itemDoubleClicked.connect(self._on_run_workflow)
        wf_layout.addWidget(self._wf_list)
        wf_btn_row = QHBoxLayout()
        run_wf_btn = QPushButton("Run Selected")
        run_wf_btn.clicked.connect(lambda: self._on_run_workflow(self._wf_list.currentItem()))
        wf_btn_row.addWidget(run_wf_btn)
        wf_btn_row.addStretch()
        wf_layout.addLayout(wf_btn_row)
        splitter.addWidget(wf_group)

        # ── Bottom: step log ──────────────────────────────────────────────────
        log_group = QGroupBox("Agent Steps")
        log_layout = QVBoxLayout(log_group)
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        log_layout.addWidget(self._log)
        clear_btn = QPushButton("Clear Log")
        clear_btn.clicked.connect(self._log.clear)
        log_layout.addWidget(clear_btn)
        splitter.addWidget(log_group)

        splitter.setSizes([140, 140, 300])
        layout.addWidget(splitter)

    def _refresh_workflows(self):
        self._wf_list.clear()
        for wf in self._auto_mgr.all_workflows():
            item = QListWidgetItem(f"{wf.icon}  {wf.name}")
            item.setData(Qt.ItemDataRole.UserRole, wf.id)
            item.setToolTip(wf.description)
            self._wf_list.addItem(item)

    def _save_as_workflow(self):
        task = self._task_input.toPlainText().strip()
        if not task:
            return
        name, ok = QInputDialog.getText(self, "Save as Workflow", "Workflow name:")
        if not ok or not name.strip():
            return
        import re
        from backend.automation import Workflow, WorkflowStep
        slug = re.sub(r"[^\w-]+", "_", name.strip().lower()).strip("_") or "custom_wf"
        wf = Workflow(
            id=slug,
            name=name.strip(),
            description=task,
            icon="[WF]",
            steps=[WorkflowStep(kind="prompt", prompt=task)],
        )
        self._auto_mgr.save(wf)
        self._refresh_workflows()

    def _on_run(self):
        task = self._task_input.toPlainText().strip()
        if not task:
            return
        self._start_agent(task)
        self.task_submitted.emit(task)

    def _on_run_workflow(self, item):
        if not item:
            return
        wf_id = item.data(Qt.ItemDataRole.UserRole)
        wf = self._auto_mgr.get(wf_id)
        if wf:
            self._log.append(f"<b>Running workflow: {wf.name}</b>")
            task_prompt = ""
            if wf.steps and getattr(wf.steps[0], "prompt", ""):
                task_prompt = wf.steps[0].prompt
            else:
                task_prompt = f"[Workflow] {wf.name}: {wf.description}"
            self._start_agent(task_prompt)
            self.task_submitted.emit(task_prompt)

    def _start_agent(self, task: str):
        try:
            from backend.agent_runner import AgentWorker
            self._worker = AgentWorker(self._runner, task, parent=self)
            self._worker.step_completed.connect(self._on_step)
            self._worker.finished.connect(self._on_finished)
            self._worker.error.connect(self._on_error)
            self._worker.start()
            self._run_btn.setEnabled(False)
            self._stop_btn.setEnabled(True)
            self._log.append(f"<b>Task:</b> {escape(task)}")
        except Exception as e:
            self._log.append(f"<span style='color:red'>Error: {e}</span>")

    def _on_stop(self):
        if self._worker:
            self._worker.stop()

    def _on_step(self, step: dict):
        step_num = step.get("step", "?")
        tool = step.get("tool_name")
        result = step.get("tool_result", "")
        text = step.get("model_text", "")
        if tool:
            args = step.get("tool_args", {})
            self._log.append(
                f"<b>Step {step_num}:</b> <code>{escape(f'{tool}({args})')}</code>"
            )
            if result:
                preview = result[:300] + ("…" if len(result) > 300 else "")
                self._log.append(
                    f"<span style='color:#6b7280'>→ {escape(preview)}</span>"
                )
        elif text:
            self._log.append(f"<b>Step {step_num} (thinking):</b> {escape(text[:200])}")

    def _on_finished(self, answer: str):
        self._run_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._log.append(
            f"<b style='color:#22c55e'>Done:</b> {escape(answer[:500])}"
        )

    def _on_error(self, msg: str):
        self._run_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._log.append(f"<span style='color:red'><b>Error:</b> {escape(msg)}</span>")
