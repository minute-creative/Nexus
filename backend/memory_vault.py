"""Obsidian-style memory vault — persistent facts stored as markdown files in ~/.nexus/memory/."""

from __future__ import annotations

import re
from datetime import datetime, UTC
from pathlib import Path


DEFAULT_CATEGORIES = ["preferences", "people", "projects", "facts", "style"]

_HEADERS = {
    "preferences": "# Preferences\n\nWhat the user likes, dislikes, and prefers.\n",
    "people":      "# People\n\nPeople the user mentions.\n",
    "projects":    "# Projects\n\nProjects and work the user is involved in.\n",
    "facts":       "# Facts\n\nMiscellaneous facts about the user.\n",
    "style":       "# Style\n\nThe user's communication and writing style preferences.\n",
}


class MemoryVault:
    """Stores memories as markdown bullet lists.

    Format per line:  - {fact}  <!-- from conv:{conv_id} {date} -->
    """

    def __init__(self, vault_path: str | None = None):
        self.path = Path(vault_path) if vault_path else Path.home() / ".nexus" / "memory"
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / "custom").mkdir(exist_ok=True)
        self._ensure_default_files()
        # Inverted index: word → set of fact strings. Built lazily, invalidated on write.
        self._index: dict[str, set[str]] | None = None

    # ── Public API ──────────────────────────────────────────────────────────

    def remember(self, category: str, fact: str, source_conv_id: str = "") -> bool:
        """Append *fact* to *category*.md. Returns False if a similar fact already exists."""
        fact = fact.strip()
        if not fact:
            return False
        if self._is_duplicate(category, fact):
            return False
        file = self._category_file(category)
        date = datetime.now(UTC).strftime("%Y-%m-%d")
        annotation = f"  <!-- from conv:{source_conv_id} {date} -->" if source_conv_id else f"  <!-- {date} -->"
        with open(file, "a", encoding="utf-8") as f:
            f.write(f"- {fact}{annotation}\n")
        self._index = None  # invalidate
        return True

    def recall(self, query: str, top_k: int = 5) -> list[str]:
        """Inverted-index keyword retrieval across all memory files."""
        if not query.strip():
            return []
        terms = set(query.lower().split())
        idx = self._get_index()
        candidates: dict[str, int] = {}
        for term in terms:
            for fact in idx.get(term, ()):
                candidates[fact] = candidates.get(fact, 0) + 1
        scored = sorted(candidates.items(), key=lambda x: x[1], reverse=True)
        return [f for f, _ in scored[:top_k]]

    def get_context_prompt(self, query: str) -> str:
        memories = self.recall(query)
        if not memories:
            return ""
        lines = "\n".join(f"- {m}" for m in memories)
        return f"What you know about this user:\n{lines}"

    def forget(self, fact: str) -> bool:
        """Remove the first memory line matching *fact* exactly."""
        fact = fact.strip()
        for file in self._all_files():
            lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
            new_lines = [l for l in lines if not l.lstrip("- ").startswith(fact)]
            if len(new_lines) < len(lines):
                file.write_text("".join(new_lines), encoding="utf-8")
                self._index = None
                return True
        return False

    def wipe(self):
        """Delete all memory content (keeps file structure)."""
        for file in self._all_files():
            # Preserve header comment, delete bullet lines
            text = file.read_text(encoding="utf-8")
            header = "\n".join(l for l in text.splitlines() if l.startswith("#") or not l.startswith("-"))
            file.write_text(header.rstrip() + "\n", encoding="utf-8")
        self._index = None

    def all_memories(self) -> dict[str, list[str]]:
        """Return {category: [fact, ...]} for every category."""
        result: dict[str, list[str]] = {}
        for cat in DEFAULT_CATEGORIES:
            facts = [f for f, _ in self._facts_from_file(self._category_file(cat))]
            if facts:
                result[cat] = facts
        return result

    # ── Internals ──────────────────────────────────────────────────────────

    def _get_index(self) -> dict[str, set[str]]:
        """Build (or return cached) word→facts inverted index."""
        if self._index is None:
            idx: dict[str, set[str]] = {}
            for fact, _ in self._all_facts():
                for word in fact.lower().split():
                    idx.setdefault(word, set()).add(fact)
            self._index = idx
        return self._index

    def _ensure_default_files(self):
        for cat in DEFAULT_CATEGORIES:
            f = self._category_file(cat)
            if not f.exists():
                f.write_text(_HEADERS.get(cat, f"# {cat.capitalize()}\n"), encoding="utf-8")

    def _category_file(self, category: str) -> Path:
        safe = re.sub(r"[^\w-]", "_", category.lower())
        return self.path / f"{safe}.md"

    def _all_files(self) -> list[Path]:
        return list(self.path.glob("*.md")) + list((self.path / "custom").glob("*.md"))

    def _all_facts(self) -> list[tuple[str, str]]:
        result = []
        for f in self._all_files():
            result.extend(self._facts_from_file(f))
        return result

    def _facts_from_file(self, file: Path) -> list[tuple[str, str]]:
        if not file.exists():
            return []
        facts = []
        for line in file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("- "):
                raw = stripped[2:]
                # Strip HTML comment annotation
                fact = re.sub(r"\s*<!--.*?-->", "", raw).strip()
                meta = re.search(r"<!-- (.*?) -->", raw)
                facts.append((fact, meta.group(1) if meta else ""))
        return facts

    def _is_duplicate(self, category: str, fact: str) -> bool:
        fact_lower = fact.lower()
        for existing, _ in self._facts_from_file(self._category_file(category)):
            if existing.lower() == fact_lower:
                return True
            # Fuzzy: if 80%+ words overlap
            existing_words = set(existing.lower().split())
            fact_words = set(fact_lower.split())
            if existing_words and fact_words:
                overlap = len(existing_words & fact_words) / max(len(existing_words), len(fact_words))
                if overlap >= 0.8:
                    return True
        return False
