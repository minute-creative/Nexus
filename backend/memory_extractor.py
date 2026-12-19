"""Extract memorable facts from conversations using the loaded model."""

from __future__ import annotations

import json
import re


_EXTRACTION_PROMPT_TEMPLATE = """\
Analyze this conversation and extract facts worth remembering about the user.
Categories: preferences, people, projects, facts, style.
Output ONLY valid JSON — a list of objects: [{{"category": "...", "fact": "..."}}]
Only extract clear, specific facts. Skip greetings and generic statements.
If nothing worth remembering, return [].

Conversation:
{conversation}"""

EXTRACTION_PROMPT = _EXTRACTION_PROMPT_TEMPLATE


class MemoryExtractor:
    """Uses the loaded model to find facts to remember from a conversation."""

    def extract(self, messages: list[dict], model_manager) -> list[dict]:
        """Return [{category, fact}, ...] for memorable facts in *messages*.

        Skips extraction when no model is loaded or messages is empty.
        Returns [] on any error so callers never crash.
        """
        if not model_manager or not model_manager.is_loaded():
            return []
        if not messages:
            return []

        convo_text = self._format_conversation(messages)
        prompt = EXTRACTION_PROMPT.format(conversation=convo_text)

        try:
            result = model_manager.complete_background(
                [{"role": "user", "content": prompt}],
                {"max_tokens": 512, "temperature": 0.1},
            )
            return self._parse_result(result)
        except Exception:
            return []

    # ── Helpers ─────────────────────────────────────────────────────────────

    def _format_conversation(self, messages: list[dict]) -> str:
        lines = []
        for m in messages:
            role = m.get("role", "?").capitalize()
            content = str(m.get("content", "")).strip()
            if content:
                lines.append(f"{role}: {content[:500]}")
        return "\n".join(lines[:40])  # cap at 40 turns

    def _parse_result(self, text: str) -> list[dict]:
        # Pull JSON array out of the response (model may add prose)
        match = re.search(r"\[.*?\]", text, re.DOTALL)
        if not match:
            return []
        try:
            items = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []
        result = []
        for item in items:
            if isinstance(item, dict) and "category" in item and "fact" in item:
                cat = str(item["category"]).strip().lower()
                fact = str(item["fact"]).strip()
                if cat and fact:
                    result.append({"category": cat, "fact": fact})
        return result
