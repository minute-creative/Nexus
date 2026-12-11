"""Daily habit tracker — classifies conversation topics, tracks streaks, surfaces opening prompts."""
from __future__ import annotations

import json
import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

_CATEGORIES: dict[str, list[str]] = {
    "coding": ["code", "function", "debug", "error", "python", "javascript", "bug", "test",
               "api", "class", "refactor", "variable", "loop", "import", "script"],
    "writing": ["write", "essay", "blog", "email", "letter", "document", "draft", "edit",
                "paragraph", "proofread", "tone", "sentence", "word", "article"],
    "analysis": ["analyze", "data", "chart", "report", "summary", "compare", "research",
                 "study", "trend", "metric", "insight", "finding", "result"],
    "learning": ["explain", "how", "what", "why", "teach", "understand", "learn",
                 "example", "concept", "definition", "clarify", "meaning"],
    "planning": ["plan", "schedule", "todo", "project", "goal", "strategy", "roadmap",
                 "milestone", "deadline", "priority", "task", "organize"],
}

_FOLLOWUP: dict[str, list[str]] = {
    "coding": [
        "Need help reviewing your code from last time?",
        "Want to write tests for what you built?",
        "Should I help document that function?",
    ],
    "writing": [
        "Want to continue the draft you were working on?",
        "Need a fresh read of your writing?",
        "Should I help tighten that last paragraph?",
    ],
    "analysis": [
        "Have more data to dig into?",
        "Want me to format those findings into a report?",
        "Need a different angle on that analysis?",
    ],
    "learning": [
        "Ready to explore a follow-up question?",
        "Want me to quiz you on what we covered?",
        "Should we go deeper on any part?",
    ],
    "planning": [
        "Want to break down the next milestone?",
        "Should we review progress on your goals?",
        "Need help prioritizing your task list?",
    ],
}

_MORNING = [
    "Good morning! What are you working on today?",
    "Morning! I'm ready when you are.",
    "Fresh day — what's the plan?",
]

_EVENING = [
    "Wrapping up for the day? Want to summarize what you got done?",
    "Any loose ends to tie up before tomorrow?",
    "Good work today. Need anything before you log off?",
]


class HabitTracker:
    """Tracks daily usage by category and surfaces contextual prompts."""

    def __init__(self, store_path: str | None = None):
        self._path = Path(store_path) if store_path else Path.home() / ".nexus" / "habit_tracker.json"
        self._data = self._load()

    # ── Public API ──────────────────────────────────────────────────────────

    def record_session(self, messages: list[dict]) -> str:
        """Classify messages into a category and increment today's count. Returns category."""
        text = " ".join(
            m.get("content", "") for m in messages
            if isinstance(m.get("content"), str)
        ).lower()
        category = _classify(text)
        today = date.today().isoformat()
        self._data.setdefault("daily", {}).setdefault(today, {})
        counts = self._data["daily"][today]
        counts[category] = counts.get(category, 0) + 1
        self._data["last_session"] = datetime.now(UTC).isoformat()
        self._data["top_category"] = _top_category(self._data.get("daily", {}))
        self._save()
        return category

    def opening_prompt(self) -> str:
        """Contextual nudge to show when the app opens. Empty string = nothing to show."""
        hour = datetime.now().hour
        top = self._data.get("top_category", "")

        if 5 <= hour < 11:
            return random.choice(_MORNING)
        if 18 <= hour < 23:
            if top in _FOLLOWUP:
                return random.choice(_FOLLOWUP[top])
            return random.choice(_EVENING)
        if top in _FOLLOWUP:
            return random.choice(_FOLLOWUP[top])
        return ""

    def streak_days(self) -> int:
        """Return consecutive daily usage streak."""
        daily = self._data.get("daily", {})
        streak = 0
        check = date.today()
        while check.isoformat() in daily:
            streak += 1
            check -= timedelta(days=1)
        return streak

    def stats(self) -> dict:
        return {
            "streak_days": self.streak_days(),
            "top_category": self._data.get("top_category", ""),
            "last_session": self._data.get("last_session", ""),
        }

    # ── Internals ──────────────────────────────────────────────────────────

    def _load(self) -> dict:
        if self._path.exists():
            try:
                return json.loads(self._path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")


# ── Module-level helpers ───────────────────────────────────────────────────────

def _classify(text: str) -> str:
    scores: dict[str, int] = {
        cat: sum(1 for kw in kws if kw in text)
        for cat, kws in _CATEGORIES.items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "general"


def _top_category(daily: dict) -> str:
    totals: dict[str, int] = {}
    for day_counts in daily.values():
        for cat, n in day_counts.items():
            totals[cat] = totals.get(cat, 0) + n
    return max(totals, key=totals.get) if totals else ""
