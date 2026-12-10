"""Git-based sync engine for the ~/.nexus/ data directory."""

from __future__ import annotations

import subprocess
import uuid
from dataclasses import dataclass, field
from datetime import datetime, UTC
from enum import Enum
from pathlib import Path


class SyncStatus(Enum):
    IDLE     = "idle"
    SYNCING  = "syncing"
    SYNCED   = "synced"
    CONFLICT = "conflict"
    ERROR    = "error"
    OFFLINE  = "offline"


@dataclass
class SyncResult:
    status: SyncStatus
    pushed: int = 0
    pulled: int = 0
    conflicts: list = field(default_factory=list)
    error: str = ""


class GitSync:
    """Manages git operations on the ~/.nexus/ directory.

    The data dir itself is the git repo. Synced dirs are tracked;
    device-specific dirs are gitignored.
    """

    def __init__(self, nexus_dir: Path | None = None):
        self._root = nexus_dir or (Path.home() / ".nexus")
        self._root.mkdir(parents=True, exist_ok=True)
        self._device_id = self._get_or_create_device_id()

    # ── Public API ──────────────────────────────────────────────────────────

    def init_repo(self, remote_url: str) -> bool:
        """Initialize a git repo in the data dir and wire up the remote."""
        if not (self._root / ".git").exists():
            self._git("init")
            self._write_gitignore()

        remotes = self._git("remote").strip()
        if "origin" in remotes:
            self._git("remote", "set-url", "origin", remote_url)
        else:
            self._git("remote", "add", "origin", remote_url)

        try:
            self._git("fetch", "origin")
            self._git("checkout", "-b", "main", "--track", "origin/main")
        except subprocess.CalledProcessError:
            pass  # Fresh remote — nothing to pull yet

        return True

    def sync(self) -> SyncResult:
        """Commit local changes, pull remote, push. Full cycle."""
        try:
            self._git("add", "-A")
            status_out = self._git("status", "--porcelain").strip()
            if status_out:
                ts = datetime.now(UTC).isoformat(timespec="seconds")
                msg = f"auto-sync from {self._device_id[:8]} at {ts}"
                self._git("commit", "-m", msg)

            try:
                self._git("pull", "--rebase", "origin", "main")
            except subprocess.CalledProcessError:
                conflicts = self._detect_conflicts()
                if conflicts:
                    return self._auto_resolve_conflicts(conflicts)

            self._git("push", "origin", "main")
            return SyncResult(status=SyncStatus.SYNCED)

        except subprocess.CalledProcessError as e:
            stderr = (e.stderr or "").lower()
            if "could not resolve host" in stderr or "connection refused" in stderr:
                return SyncResult(status=SyncStatus.OFFLINE, error="No network")
            return SyncResult(status=SyncStatus.ERROR, error=str(e.stderr or e))

    # ── Internals ───────────────────────────────────────────────────────────

    def _auto_resolve_conflicts(self, conflicts: list[str]) -> SyncResult:
        unresolved = []
        for path in conflicts:
            if path.startswith("conversations/") or path.startswith("settings/"):
                # Keep local version for conversations + settings
                self._git("checkout", "--ours", path)
                self._git("add", path)
            else:
                unresolved.append(path)

        if not unresolved:
            self._git("rebase", "--continue")
            return SyncResult(status=SyncStatus.SYNCED)

        self._git("rebase", "--abort")
        return SyncResult(status=SyncStatus.CONFLICT, conflicts=unresolved)

    def _detect_conflicts(self) -> list[str]:
        try:
            output = self._git("diff", "--name-only", "--diff-filter=U")
            return [f.strip() for f in output.splitlines() if f.strip()]
        except subprocess.CalledProcessError:
            return []

    def _get_or_create_device_id(self) -> str:
        path = self._root / ".device_id"
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        device_id = f"nexus-{uuid.uuid4().hex[:12]}"
        path.write_text(device_id, encoding="utf-8")
        return device_id

    def _write_gitignore(self):
        from backend.data_manifest import NexusDataLayout
        (self._root / ".gitignore").write_text(
            NexusDataLayout.gitignore_content(), encoding="utf-8"
        )

    def _git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=self._root,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        return result.stdout
