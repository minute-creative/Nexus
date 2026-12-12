"""Orchestrates background sync on a timer."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from backend.git_sync import GitSync, SyncStatus


class SyncManager(QObject):
    status_changed  = Signal(str)       # SyncStatus.value string
    sync_completed  = Signal(int, int)  # (pushed, pulled)
    conflict_detected = Signal(list)    # list of conflicted paths

    DEFAULT_INTERVAL_MS = 5 * 60 * 1000  # 5 minutes

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._sync: GitSync | None = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._do_sync)

    def enable(self, remote_url: str):
        from backend.compliance import is_enabled
        if is_enabled(self._sm):
            self.status_changed.emit("disabled (Compliance mode)")
            return
        self._sync = GitSync()
        self._sync.init_repo(remote_url)
        interval = self._sm.get("sync.interval_ms", self.DEFAULT_INTERVAL_MS)
        self._timer.start(interval)
        self.status_changed.emit(SyncStatus.IDLE.value)

    def disable(self):
        self._timer.stop()
        self._sync = None
        self.status_changed.emit(SyncStatus.IDLE.value)

    def sync_now(self):
        if self._sync:
            self._do_sync()

    def is_enabled(self) -> bool:
        return self._sync is not None

    def _do_sync(self):
        from backend.compliance import is_enabled
        if is_enabled(self._sm):
            self.status_changed.emit("disabled (Compliance mode)")
            return
        if not self._sync:
            return
        self.status_changed.emit(SyncStatus.SYNCING.value)
        result = self._sync.sync()
        self.status_changed.emit(result.status.value)

        if result.status == SyncStatus.SYNCED:
            self.sync_completed.emit(result.pushed, result.pulled)
        elif result.status == SyncStatus.CONFLICT:
            self.conflict_detected.emit(result.conflicts or [])
