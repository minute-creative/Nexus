"""Audit log — append-only JSONL log of every interaction.

Each entry records: timestamp, conversation_id, branch_id, role, message
(first 500 chars), model name, token counts, and any tool calls made.

Designed for finance/legal/healthcare compliance — log is append-only,
never modified. Entries are flushed to disk immediately after each write.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class AuditLog:
    def __init__(self, log_path: Path):
        self._path = Path(log_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    # ── Write ─────────────────────────────────────────────────────────────────

    def log_message(
        self,
        *,
        conversation_id: str,
        branch_id: str,
        role: str,                     # "user" | "assistant" | "system" | "tool"
        content: str,
        model_name: str = "",
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        tool_calls: list[dict] | None = None,
        extra: dict | None = None,
    ) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "conv": conversation_id,
            "branch": branch_id,
            "role": role,
            "content_preview": content[:500],
            "model": model_name,
            "tokens": {"prompt": prompt_tokens, "completion": completion_tokens},
        }
        if tool_calls:
            entry["tool_calls"] = tool_calls
        if extra:
            entry["extra"] = extra

        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            with self._path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()

    def log_model_load(self, model_path: str, params: dict) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "event": "model_load",
            "model": model_path,
            "params": params,
        }
        with self._lock:
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
                f.flush()

    def log_model_unload(self, model_path: str) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "event": "model_unload",
            "model": model_path,
        }
        with self._lock:
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
                f.flush()

    # ── Read / export ─────────────────────────────────────────────────────────

    def read_entries(
        self,
        limit: int = 500,
        conversation_id: str | None = None,
        role: str | None = None,
    ) -> list[dict]:
        """Read up to *limit* most-recent entries, optionally filtered."""
        if not self._path.exists():
            return []
        entries = []
        with self._lock:
            lines = self._path.read_text("utf-8").splitlines()
        for line in reversed(lines):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if conversation_id and entry.get("conv") != conversation_id:
                continue
            if role and entry.get("role") != role:
                continue
            entries.append(entry)
            if len(entries) >= limit:
                break
        return entries

    def export_csv(self, output_path: Path) -> int:
        """Export log to CSV. Returns number of rows written."""
        import csv
        entries = self.read_entries(limit=100_000)
        if not entries:
            return 0
        fieldnames = ["ts", "conv", "branch", "role", "model", "content_preview",
                      "prompt_tokens", "completion_tokens", "event"]
        output_path = Path(output_path)
        with output_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            w.writeheader()
            for e in reversed(entries):
                row = {
                    "ts": e.get("ts", ""),
                    "conv": e.get("conv", ""),
                    "branch": e.get("branch", ""),
                    "role": e.get("role", e.get("event", "")),
                    "model": e.get("model", ""),
                    "content_preview": e.get("content_preview", ""),
                    "prompt_tokens": e.get("tokens", {}).get("prompt", ""),
                    "completion_tokens": e.get("tokens", {}).get("completion", ""),
                    "event": e.get("event", ""),
                }
                w.writerow(row)
        return len(entries)

    def stats(self) -> dict:
        """Return summary stats for the log viewer."""
        entries = self.read_entries(limit=100_000)
        total = len(entries)
        by_role: dict[str, int] = {}
        models: set[str] = set()
        for e in entries:
            r = e.get("role", e.get("event", "?"))
            by_role[r] = by_role.get(r, 0) + 1
            if e.get("model"):
                models.add(e["model"])
        return {"total_entries": total, "by_role": by_role, "models": list(models)}

    @property
    def path(self) -> Path:
        return self._path

    def size_bytes(self) -> int:
        return self._path.stat().st_size if self._path.exists() else 0
