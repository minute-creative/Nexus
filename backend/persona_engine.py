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
    prefix = build_system_prefix(vault, query, base_system)
    if not prefix:
        return messages

    result = []
    has_system = messages and messages[0].get("role") == "system"
    if has_system:
        # Replace existing system message with memory-enriched version
        existing = messages[0].get("content", "")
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


def extract_facts_prompt(messages: list[dict]) -> str:
    """Build a one-shot extraction prompt to pass to the model.

    Returns a prompt string the caller should pass to ModelManager.complete().
    Returns empty string if the conversation is too short to extract from.
    """
    user_turns = [m["content"] for m in messages if m.get("role") == "user"]
    if len(user_turns) < 2:
        return ""
    # Last 4 turns of conversation
    snippet = "\n".join(
        f"{m['role'].upper()}: {m['content'][:200]}"
        for m in messages[-8:]
        if m.get("role") in ("user", "assistant")
    )
    return (
        "List up to 5 facts about the user from this conversation. "
        "Only include persistent preferences, background, or goals — not one-off requests. "
        "Format: one fact per line, starting with '-'. "
        "If none, reply with 'None'.\n\n"
        f"{snippet}"
    )


def parse_extracted_facts(model_output: str) -> list[str]:
    """Parse bullet-list model output into individual fact strings."""
    facts = []
    for line in model_output.splitlines():
        line = line.strip()
        if line.startswith("-"):
            fact = line.lstrip("- ").strip()
            if fact and fact.lower() != "none" and len(fact) > 8:
                facts.append(fact)
    return facts
