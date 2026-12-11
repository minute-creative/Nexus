"""In-app task scheduler — fires prompts on a recurring schedule while Nexus is running."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, date
from pathlib import Path

from PySide6.QtCore import QObject, Signal, QTimer


SCHEDULE_TYPES = ["startup", "hourly", "daily", "weekly"]


class ScheduledTask:
    def __init__(self, name: str, prompt: str, schedule_type: str,
                 schedule_value: str = "", enabled: bool = True,
                 task_id: str = "", last_run: str = ""):
        self.id = task_id or str(uuid.uuid4())[:8]
        self.name = name
        self.prompt = prompt
        self.schedule_type = schedule_type   # startup/hourly/daily/weekly
        self.schedule_value = schedule_value  # "09:00" for daily, "monday 09:00" for weekly
        self.enabled = enabled
        self.last_run = last_run  # ISO datetime string of last run

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "prompt": self.prompt,
            "schedule_type": self.schedule_type,
            "schedule_value": self.schedule_value,
            "enabled": self.enabled,
            "last_run": self.last_run,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ScheduledTask":
        return cls(
            name=d.get("name", "Task"),
            prompt=d.get("prompt", ""),
            schedule_type=d.get("schedule_type", "daily"),
            schedule_value=d.get("schedule_value", "09:00"),
            enabled=d.get("enabled", True),
            task_id=d.get("id", ""),
            last_run=d.get("last_run", ""),
        )

    def is_due(self) -> bool:
        if not self.enabled:
            return False
        now = datetime.now()
        today = date.today().isoformat()
        if self.schedule_type == "startup":
            # last_run stores an ISO date (YYYY-MM-DD) or ISO datetime
            last_date = self.last_run[:10] if self.last_run else ""
            return last_date != today
        if self.schedule_type == "hourly":
            if not self.last_run:
                return True
            try:
                last = datetime.fromisoformat(self.last_run)
                return (now - last).total_seconds() >= 3600
            except Exception:
                return True
        if self.schedule_type == "daily":
            last_date = self.last_run[:10] if self.last_run else ""
            if last_date == today:
                return False
            try:
                target_time = datetime.strptime(self.schedule_value or "09:00", "%H:%M").time()
                return now.time() >= target_time
            except Exception:
                return False
        if self.schedule_type == "weekly":
            last_date = self.last_run[:10] if self.last_run else ""
            try:
                parts = (self.schedule_value or "monday 09:00").split()
                days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
                target_day = days.index(parts[0].lower())
                target_time = datetime.strptime(parts[1], "%H:%M").time()
                if now.weekday() != target_day:
                    return False
                if last_date == today:
                    return False
                return now.time() >= target_time
            except Exception:
                return False
        return False


class TaskScheduler(QObject):
    """Checks tasks every 60 seconds and fires due ones."""

    task_fired = Signal(str, str)  # task_id, prompt

    def __init__(self, store_path: str | None = None, parent=None):
        super().__init__(parent)
        self._path = Path(store_path) if store_path else Path.home() / ".nexus" / "scheduler.json"
        self._tasks: list[ScheduledTask] = self._load()
        self._timer = QTimer(self)
        self._timer.setInterval(60_000)
        self._timer.timeout.connect(self._check)

    def start(self):
        self._check()  # check immediately on startup
        self._timer.start()

    def stop(self):
        self._timer.stop()

    def tasks(self) -> list[ScheduledTask]:
        return list(self._tasks)

    def add_task(self, task: ScheduledTask):
        self._tasks.append(task)
        self._save()

    def remove_task(self, task_id: str):
        self._tasks = [t for t in self._tasks if t.id != task_id]
        self._save()

    def update_task(self, task: ScheduledTask):
        for i, t in enumerate(self._tasks):
            if t.id == task.id:
                self._tasks[i] = task
                break
        self._save()

    def mark_ran(self, task_id: str):
        for t in self._tasks:
            if t.id == task_id:
                t.last_run = datetime.now().isoformat()
                break
        self._save()

    def _check(self):
        for task in list(self._tasks):
            if task.is_due():
                self.mark_ran(task.id)
                self.task_fired.emit(task.id, task.prompt)

    def _load(self) -> list[ScheduledTask]:
        if self._path.exists():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                return [ScheduledTask.from_dict(d) for d in data]
            except Exception:
                pass
        return []

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps([t.to_dict() for t in self._tasks], indent=2),
            encoding="utf-8",
        )
