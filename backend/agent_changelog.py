"""Agent changelog: what the agent changed, what it did, why, and undo.

Every file the agent writes goes through write_file(). The earlier version is
stored before the file is touched, so any change can be reversed. Records live
in ~/.nexus/agent_changes/changes.db and file versions beside it in versions/.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import sqlite3
import tempfile
import threading
from datetime import datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, ts TEXT NOT NULL, request TEXT NOT NULL,
    done TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'running');
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
    ts TEXT NOT NULL, path TEXT NOT NULL, action TEXT NOT NULL,
    before TEXT, after TEXT, added INTEGER NOT NULL, removed INTEGER NOT NULL,
    why TEXT NOT NULL DEFAULT '', undone INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS changes_task ON changes(task_id);
"""


class ChangedSince(Exception):
    """The file was edited after the agent changed it, so undo would lose work."""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _lines(data: bytes | None) -> list[str]:
    return data.decode("utf-8", errors="replace").splitlines() if data else []


def _diff(before: bytes | None, after: bytes | None) -> list[str]:
    diff = difflib.unified_diff(_lines(before), _lines(after), lineterm="", n=2)
    return [ln for ln in diff if not ln.startswith(("---", "+++"))]


def _write_atomic(path: Path, data: bytes) -> None:
    """Write beside the target, then swap, so a crash never leaves half a file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".mk-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class AgentChangelog:
    def __init__(self, base_dir: Path | None = None):
        self._dir = Path(base_dir) if base_dir else Path.home() / ".nexus" / "agent_changes"
        self._versions = self._dir / "versions"
        self._versions.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self._dir / "changes.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.executescript(_SCHEMA)
            # A task still marked running belongs to a session that ended.
            self._db.execute("UPDATE tasks SET status='interrupted' WHERE status='running'")
        self._current = threading.local()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ── Recording ────────────────────────────────────────────────────────────

    def begin_task(self, request: str) -> int:
        with self._lock, self._db:
            task_id = self._db.execute(
                "INSERT INTO tasks (ts, request) VALUES (?, ?)", (_now(), request.strip())).lastrowid
        self._current.task_id = task_id
        return task_id

    def end_task(self, done: str = "", status: str = "done") -> None:
        task_id = getattr(self._current, "task_id", None)
        if task_id is None:
            return
        self._current.task_id = None
        with self._lock, self._db:
            self._db.execute("UPDATE tasks SET done=?, status=? WHERE id=?",
                             (done.strip(), status, task_id))

    def write_file(self, path: str | Path, data: bytes, why: str = "") -> dict:
        """Store the earlier version, write the file, and record the change."""
        target = Path(path).expanduser().resolve()
        with self._lock:
            before = target.read_bytes() if target.exists() else None
            record = self._insert(target, before, data, why)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                _write_atomic(target, data)
            except BaseException:
                with self._db:
                    self._db.execute("DELETE FROM changes WHERE id=?", (record["id"],))
                raise
        return record

    def _insert(self, target: Path, before: bytes | None, after: bytes, why: str) -> dict:
        task_id = getattr(self._current, "task_id", None)
        diff = _diff(before, after)
        row = {
            "ts": _now(), "path": str(target),
            "action": "Created" if before is None else "Edited",
            "before": self._store(before), "after": self._store(after),
            "added": sum(ln.startswith("+") for ln in diff),
            "removed": sum(ln.startswith("-") for ln in diff),
            "why": why.strip(),
        }
        with self._db:
            if task_id is None:
                task_id = self._db.execute(
                    "INSERT INTO tasks (ts, request, status) VALUES (?, ?, 'done')",
                    (row["ts"], f"Changed {target.name}")).lastrowid
            row["id"] = self._db.execute(
                "INSERT INTO changes (task_id, ts, path, action, before, after, added, removed, why) "
                "VALUES (:task_id, :ts, :path, :action, :before, :after, :added, :removed, :why)",
                {**row, "task_id": task_id}).lastrowid
        return row

    def _store(self, data: bytes | None) -> str | None:
        if data is None:
            return None
        digest = hashlib.sha256(data).hexdigest()
        blob = self._versions / digest
        if not blob.exists():
            _write_atomic(blob, data)
        return digest

    def _load(self, digest: str | None) -> bytes | None:
        return None if digest is None else (self._versions / digest).read_bytes()

    # ── Reading ──────────────────────────────────────────────────────────────

    def entries(self, query: str = "", limit: int = 200) -> list[dict]:
        """Tasks that changed files, newest first, each with its file changes."""
        with self._lock:
            tasks = self._db.execute(
                "SELECT * FROM tasks WHERE id IN (SELECT task_id FROM changes) "
                "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            result = []
            for task in tasks:
                files = self._db.execute(
                    "SELECT * FROM changes WHERE task_id=? ORDER BY id", (task["id"],)).fetchall()
                result.append({**dict(task), "files": [dict(f) for f in files]})
        needle = query.strip().lower()
        if not needle:
            return result
        return [e for e in result if needle in " ".join(
            [e["request"], e["done"]] + [f"{f['path']} {f['why']}" for f in e["files"]]).lower()]

    def diff(self, change_id: int) -> list[str]:
        row = self._change(change_id)
        return _diff(self._load(row["before"]), self._load(row["after"]))

    def _change(self, change_id: int) -> sqlite3.Row:
        with self._lock:
            row = self._db.execute("SELECT * FROM changes WHERE id=?", (change_id,)).fetchone()
        if row is None:
            raise KeyError(change_id)
        return row

    def as_markdown(self, entries: list[dict] | None = None) -> str:
        parts = ["# MiniKeep.ai agent changelog", ""]
        for e in self.entries() if entries is None else entries:
            parts += [f"## {e['request']}", "", f"{e['ts'].replace('T', ' ')}", ""]
            if e["done"]:
                parts += [f"**What was done:** {e['done']}", ""]
            for f in e["files"]:
                state = ", undone" if f["undone"] else ""
                why = f" Why: {f['why']}" if f["why"] else ""
                parts.append(f"- `{f['path']}` {f['action'].lower()} "
                             f"(+{f['added']} -{f['removed']}{state}).{why}")
            parts.append("")
        return "\n".join(parts)

    # ── Undo and redo ────────────────────────────────────────────────────────

    def undo_task(self, task_id: int) -> int:
        """Put every file in the task back. Returns how many files changed.

        Raises ChangedSince, and touches nothing, if any file was edited later.
        """
        return self._move(task_id, undo=True)

    def redo_task(self, task_id: int) -> int:
        return self._move(task_id, undo=False)

    def _move(self, task_id: int, undo: bool) -> int:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM changes WHERE task_id=? AND undone=? ORDER BY id",
                (task_id, 0 if undo else 1)).fetchall()
            # A task may write one file several times: go from its last version to its first.
            plan: dict[str, list] = {}
            for row in rows:
                first, last = row["before"], row["after"]
                if row["path"] in plan:
                    first = plan[row["path"]][0]
                plan[row["path"]] = [first, last]
            steps = []
            for path, (first, last) in plan.items():
                expected, wanted = (last, first) if undo else (first, last)
                target = Path(path)
                current = target.read_bytes() if target.exists() else None
                if current != self._load(expected):
                    raise ChangedSince(str(target))
                steps.append((target, current, self._load(wanted)))
            done: list[tuple[Path, bytes | None]] = []
            try:
                for target, current, wanted in steps:
                    self._put(target, wanted)
                    done.append((target, current))
            except BaseException:
                for target, current in reversed(done):
                    self._put(target, current)
                raise
            with self._db:
                self._db.executemany("UPDATE changes SET undone=? WHERE id=?",
                                     [(1 if undo else 0, r["id"]) for r in rows])
            return len(steps)

    @staticmethod
    def _put(target: Path, data: bytes | None) -> None:
        if data is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            _write_atomic(target, data)


_shared: AgentChangelog | None = None
_shared_lock = threading.Lock()


def shared() -> AgentChangelog:
    """The app-wide changelog, opened on first use."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = AgentChangelog()
        return _shared
