"""Automatic system-prompt personalisation — builds a dynamic system prefix from MemoryVault."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.memory_vault import MemoryVault

# Max characters injected into system prompt from memories
_MAX_MEMORY_CHARS = 800

# Sentences that signal user-preference facts to extract from assistant turns
_EXTRACT_PATTERNS = [
    re.compile(r"\b(I (prefer|like|love|hate|work|live|use|study|need|want|am)|I'm|my (name|job|team|project|wife|husband|partner|company))\b", re.I),
    re.compile(r"\buser (prefers?|likes?|wants?|hates?|dislikes?|loves?)\b", re.I),
    re.compile(r"\byou (mentioned|said|told me|prefer|like|want)\b", re.I),
    re.compile(r"\bremember (that|when|how)\b", re.I),
]


def memory_block(vault: "MemoryVault", query: str) -> str:
    """Return the memories that fit *query*, or a short overview if none match."""
    budget = _MAX_MEMORY_CHARS
    selected: list[str] = []
    for fact in vault.recall(query, top_k=5):
        if len(fact) + 2 <= budget:
            selected.append(f"- {fact}")
            budget -= len(fact) + 2
    if selected:
        return "Facts the user told you in earlier chats:\n" + "\n".join(selected)
    return vault.build_context(_MAX_MEMORY_CHARS)


def add_memories(messages: list[dict], vault: "MemoryVault", query: str) -> list[dict]:
    """Return a new list with memories placed before the last user message.

    They change with each question. In the system message they would make the
    model read the whole chat again every turn.
    """
    block = memory_block(vault, query)
    if not block:
        return messages
    result = list(messages)
    for i in range(len(result) - 1, -1, -1):
        if result[i].get("role") != "user":
            continue
        content = result[i].get("content", "")
        note = f"{block}\n\nUse these facts when the message below touches on them.\n\n"
        result[i] = {**result[i], "content": (
            [{"type": "text", "text": note}] + content if isinstance(content, list) else note + content)}
        return result
    return result


def should_extract(text: str) -> bool:
    """Quick heuristic: does this text likely contain extractable user facts?"""
    return any(p.search(text) for p in _EXTRACT_PATTERNS)
