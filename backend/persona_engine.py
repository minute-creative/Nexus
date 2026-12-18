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


def build_system_prefix(vault: "MemoryVault", query: str, base_prompt: str = "") -> str:
    """Return a system prompt that prepends relevant memories to base_prompt.

    If the vault is empty or query yields nothing, returns base_prompt unchanged.
    """
    facts = vault.recall(query, top_k=5)
    if not facts:
        return base_prompt

    # Trim to budget
    budget = _MAX_MEMORY_CHARS
    selected: list[str] = []
    for f in facts:
        if len(f) + 2 <= budget:
            selected.append(f)
            budget -= len(f) + 2
        if budget <= 0:
            break

    if not selected:
        return base_prompt

    mem_block = "[Remembered about you]\n" + "\n".join(f"- {f}" for f in selected)
    if base_prompt:
        return f"{mem_block}\n\n{base_prompt}"
    return mem_block


def inject_into_messages(
    messages: list[dict],
    vault: "MemoryVault",
    query: str,
    base_system: str = "",
) -> list[dict]:
    """Return a new messages list with memory context injected as the system message.

    Does not mutate the input list.
    """
    has_system = bool(messages) and messages[0].get("role") == "system"
    existing = messages[0].get("content", "") if has_system else ""
    # Callers often pass the current system message as base_system: add it once.
    base = "" if base_system.strip() == existing.strip() else base_system
    prefix = build_system_prefix(vault, query, base)
    if not prefix:
        return messages

    result = []
    if has_system:
        # Replace existing system message with memory-enriched version
        merged = f"{prefix}\n\n{existing}" if existing else prefix
        result.append({"role": "system", "content": merged})
        result.extend(messages[1:])
    else:
        result.append({"role": "system", "content": prefix})
        result.extend(messages)
    return result


def should_extract(text: str) -> bool:
    """Quick heuristic: does this text likely contain extractable user facts?"""
    return any(p.search(text) for p in _EXTRACT_PATTERNS)
