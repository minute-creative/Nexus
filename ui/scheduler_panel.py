"""Scheduled tasks panel — create, edit, delete in-app automation tasks."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QListWidget, QListWidgetItem, QDialog, QFormLayout,
    QLineEdit, QComboBox, QPlainTextEdit, QDialogButtonBox,
    QCheckBox, QMessageBox,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor

from backend.scheduler import ScheduledTask, TaskScheduler, SCHEDULE_TYPES


class TaskEditDialog(QDialog):
    def __init__(self, task: ScheduledTask | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Task" if task else "New Task")
        self.setMinimumWidth(460)
        self._task = task
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._name = QLineEdit(self._task.name if self._task else "")
        self._name.setPlaceholderText("Morning summary")
        form.addRow("Name:", self._name)

        self._schedule_type = QComboBox()
        self._schedule_type.addItems(["On startup", "Every hour", "Daily", "Weekly"])
        if self._task and self._task.schedule_type in SCHEDULE_TYPES:
            self._schedule_type.setCurrentIndex(SCHEDULE_TYPES.index(self._task.schedule_type))
        self._schedule_type.currentIndexChanged.connect(self._on_type_changed)
        form.addRow("Run:", self._schedule_type)

        self._schedule_value = QLineEdit(self._task.schedule_value if self._task else "09:00")
        self._schedule_value.setPlaceholderText("09:00  (or for weekly: monday 09:00)")
        form.addRow("Time:", self._schedule_value)

        self._prompt = QPlainTextEdit(self._task.prompt if self._task else "")
        self._prompt.setPlaceholderText(
            "Summarise my to-do list and suggest what to focus on today."
        )
        self._prompt.setMinimumHeight(100)
        form.addRow("Prompt:", self._prompt)

        self._enabled = QCheckBox("Enabled")
        self._enabled.setChecked(self._task.enabled if self._task else True)
        form.addRow("", self._enabled)

        layout.addLayout(form)
        self._on_type_changed(self._schedule_type.currentIndex())

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _on_type_changed(self, idx: int):
        self._schedule_value.setVisible(idx >= 2)

    def get_task(self) -> ScheduledTask:
        type_map = {0: "startup", 1: "hourly", 2: "daily", 3: "weekly"}
        return ScheduledTask(
            name=self._name.text().strip() or "Task",
            prompt=self._prompt.toPlainText().strip(),
            schedule_type=type_map[self._schedule_type.currentIndex()],
            schedule_value=self._schedule_value.text().strip(),
            enabled=self._enabled.isChecked(),
            task_id=self._task.id if self._task else "",
            last_run=self._task.last_run if self._task else "",
        )


class SchedulerPanel(QWidget):
    run_now_requested = Signal(str)  # prompt text

    def __init__(self, scheduler: TaskScheduler, parent=None):
        super().__init__(parent)
        self._scheduler = scheduler
        self._setup_ui()
        self._refresh()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        layout.addWidget(QLabel("<b style='font-size:16px'>Scheduled Tasks</b>"))
        desc = QLabel(
            "Tasks run automatically while Nexus is open. "
            "Results appear as new conversations."
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)

        btn_row = QHBoxLayout()
        btn_new = QPushButton("+ New Task")
        btn_new.setStyleSheet(
            "background:#2563eb;color:#fff;border:none;border-radius:6px;"
            "font-weight:600;padding:0 14px;height:32px"
        )
        btn_new.setFixedHeight(32)
        btn_new.clicked.connect(self._new_task)
        btn_row.addWidget(btn_new)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self._list = QListWidget()
        self._list.setStyleSheet(
            "QListWidget{background:#0d0d0f;border:1px solid #27272a;border-radius:6px}"
            "QListWidget::item{padding:10px 12px;border-bottom:1px solid #18181b}"
            "QListWidget::item:selected{background:#1e40af}"
        )
        layout.addWidget(self._list, 1)

        item_btns = QHBoxLayout()
        self._btn_edit = QPushButton("Edit")
        self._btn_edit.clicked.connect(self._edit_task)
        item_btns.addWidget(self._btn_edit)
        self._btn_delete = QPushButton("Delete")
        self._btn_delete.clicked.connect(self._delete_task)
        item_btns.addWidget(self._btn_delete)
        self._btn_run_now = QPushButton("Run Now")
        self._btn_run_now.clicked.connect(self._run_now)
        item_btns.addWidget(self._btn_run_now)
        item_btns.addStretch()
        layout.addLayout(item_btns)

    def _refresh(self):
        self._list.clear()
        for task in self._scheduler.tasks():
            status = "✓" if task.enabled else "✗"
            schedule_desc = {
                "startup": "On startup",
                "hourly": "Every hour",
                "daily": f"Daily at {task.schedule_value or '09:00'}",
                "weekly": f"Weekly ({task.schedule_value or 'monday 09:00'})",
            }.get(task.schedule_type, task.schedule_type)
            item = QListWidgetItem(f"{status}  {task.name}  —  {schedule_desc}")
            item.setData(Qt.UserRole, task.id)
            item.setForeground(QColor("#a1a1aa" if task.enabled else "#52525b"))
            self._list.addItem(item)

    def _selected_task_id(self) -> str | None:
        item = self._list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _find_task(self, task_id: str) -> ScheduledTask | None:
        return next((t for t in self._scheduler.tasks() if t.id == task_id), None)

    def _new_task(self):
        dlg = TaskEditDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._scheduler.add_task(dlg.get_task())
            self._refresh()

    def _edit_task(self):
        tid = self._selected_task_id()
        if not tid:
            return
        task = self._find_task(tid)
        if not task:
            return
        dlg = TaskEditDialog(task=task, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._scheduler.update_task(dlg.get_task())
            self._refresh()

    def _delete_task(self):
        tid = self._selected_task_id()
        if not tid:
            return
        task = self._find_task(tid)
        if task and QMessageBox.question(
            self, "Delete", f"Delete '{task.name}'?"
        ) == QMessageBox.Yes:
            self._scheduler.remove_task(tid)
            self._refresh()

    def _run_now(self):
        tid = self._selected_task_id()
        if not tid:
            return
        task = self._find_task(tid)
        if task:
            self.run_now_requested.emit(task.prompt)
