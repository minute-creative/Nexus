"""Searchable summaries of all conversations."""

from __future__ import annotations

import json
import re
from pathlib import Path


SUMMARY_PROMPT = """\
Summarize this conversation in 2-3 sentences. Be specific about what was discussed.
Focus on the topic and outcome, not pleasantries.

Conversation:
{conversation}

Summary:"""


class ConversationIndex:
    """Maintains a JSON index of conversation summaries for fast search."""

    def __init__(self, index_path: str | None = None):
        self.path = Path(index_path) if index_path else Path.home() / ".nexus" / "index"
        self.path.mkdir(parents=True, exist_ok=True)
        self._index_file = self.path / "summaries.json"
        self._index: dict[str, dict] = self._load()

    # ── Public API ──────────────────────────────────────────────────────────

    def summarize_conversation(self, conv: dict, model_manager) -> str:
        """Generate and store a summary for *conv*. Returns the summary text."""
        conv_id = conv.get("id", "")
        if not conv_id:
            return ""
        messages = conv.get("messages", conv.get("branches", {}).get("main", []))
        if not messages:
            return ""

        summary = self._generate_summary(messages, model_manager)
        title = conv.get("title", "Untitled")
        self._index[conv_id] = {
            "id": conv_id,
            "title": title,
            "summary": summary,
            "message_count": len(messages),
        }
        self._save()
        return summary

    def index_conversation(self, conv: dict, summary: str = ""):
        """Store an already-computed summary (or build a keyword summary without a model)."""
        conv_id = conv.get("id", "")
        if not conv_id:
            return
        messages = conv.get("messages", conv.get("branches", {}).get("main", []))
        if not summary:
            summary = self._keyword_summary(messages)
        self._index[conv_id] = {
            "id": conv_id,
            "title": conv.get("title", "Untitled"),
            "summary": summary,
            "message_count": len(messages),
        }
        self._save()

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Keyword search across titles and summaries."""
        if not query.strip():
            return []
        terms = set(query.lower().split())
        scored: list[tuple[int, dict]] = []
        for entry in self._index.values():
            text = (entry.get("title", "") + " " + entry.get("summary", "")).lower()
            score = sum(1 for t in terms if t in text)
            if score:
                scored.append((score, entry))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [e for _, e in scored[:limit]]

    def suggest_related(self, conv: dict, limit: int = 3) -> list[dict]:
        """Find conversations similar to *conv* by keyword overlap."""
        conv_id = conv.get("id", "")
        title = conv.get("title", "")
        messages = conv.get("messages", conv.get("branches", {}).get("main", []))
        # Build a query from title + first user message
        query_parts = [title]
        for m in messages[:3]:
            if m.get("role") == "user":
                query_parts.append(str(m.get("content", ""))[:100])
        query = " ".join(query_parts)
        results = self.search(query, limit=limit + 1)
        return [r for r in results if r.get("id") != conv_id][:limit]

    def remove(self, conv_id: str):
        self._index.pop(conv_id, None)
        self._save()

    # ── Internals ───────────────────────────────────────────────────────────

    def _generate_summary(self, messages: list[dict], model_manager) -> str:
        if not model_manager or not model_manager.is_loaded():
            return self._keyword_summary(messages)
        convo = "\n".join(
            f"{m.get('role','?').capitalize()}: {str(m.get('content',''))[:300]}"
            for m in messages[:20]
        )
        prompt = SUMMARY_PROMPT.format(conversation=convo)
        try:
            return model_manager.complete(
                [{"role": "user", "content": prompt}],
                {"max_tokens": 128, "temperature": 0.3},
            ).strip()
        except Exception:
            return self._keyword_summary(messages)

    def _keyword_summary(self, messages: list[dict]) -> str:
        """Lightweight fallback: first user message truncated."""
        for m in messages:
            if m.get("role") == "user":
                content = str(m.get("content", "")).strip()
                return content[:200] + ("…" if len(content) > 200 else "")
        return ""

    def _load(self) -> dict[str, dict]:
        if self._index_file.exists():
            try:
                return json.loads(self._index_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return {}

    def _save(self):
        self._index_file.write_text(
            json.dumps(self._index, indent=2, ensure_ascii=False), encoding="utf-8"
        )
