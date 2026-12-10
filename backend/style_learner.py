"""Writing style learner: analyse user message patterns and produce a style profile."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class StyleProfile:
    avg_message_length: float = 0.0   # characters
    formality_score: float = 0.5       # 0 = very casual, 1 = very formal
    uses_punctuation: bool = True
    uses_code_blocks: bool = False
    prefers_bullet_points: bool = False
    sample_count: int = 0
    tone_words: list[str] = field(default_factory=list)   # common distinctive words

    def as_system_instruction(self) -> str:
        """Return a terse instruction to append to the system prompt."""
        parts = []
        if self.formality_score < 0.3:
            parts.append("Be casual and conversational.")
        elif self.formality_score > 0.7:
            parts.append("Be formal and professional.")
        if self.avg_message_length < 60:
            parts.append("Keep responses concise.")
        elif self.avg_message_length > 300:
            parts.append("Detailed, thorough responses are welcome.")
        if self.prefers_bullet_points:
            parts.append("Use bullet points when listing items.")
        if self.uses_code_blocks:
            parts.append("Use code blocks for any code.")
        return " ".join(parts)


_FORMAL_MARKERS   = re.compile(r"\b(please|kindly|could you|would you|regarding|therefore|furthermore)\b", re.I)
_CASUAL_MARKERS   = re.compile(r"\b(hey|ok|okay|yeah|yep|nope|wanna|gonna|kinda|sorta|lol|haha)\b", re.I)
_BULLET_MARKERS   = re.compile(r"^\s*[-*•]\s", re.M)
_CODE_MARKERS     = re.compile(r"```|`[^`]+`")


class StyleLearner:
    """Accumulates user messages and builds a StyleProfile."""

    def __init__(self, profile_path: Path | None = None):
        self._path = profile_path or (Path.home() / ".nexus" / "settings" / "style_profile.json")
        self._profile = self._load()

    def observe(self, messages: list[dict]):
        """Update profile from a list of messages (only user turns used)."""
        user_texts = [
            str(m.get("content", ""))
            for m in messages
            if m.get("role") == "user" and isinstance(m.get("content"), str)
        ]
        if not user_texts:
            return

        for text in user_texts:
            self._update_from_text(text)
        self._save()

    def get_profile(self) -> StyleProfile:
        return self._profile

    def reset(self):
        self._profile = StyleProfile()
        self._save()

    # ── Internals ─────────────────────────────────────────────────────────

    def _update_from_text(self, text: str):
        p = self._profile
        n = p.sample_count

        # Running average length
        p.avg_message_length = (p.avg_message_length * n + len(text)) / (n + 1)

        # Formality: ratio of formal to casual markers
        formal = len(_FORMAL_MARKERS.findall(text))
        casual = len(_CASUAL_MARKERS.findall(text))
        total  = formal + casual
        if total:
            new_score = formal / total
            p.formality_score = (p.formality_score * n + new_score) / (n + 1)

        p.uses_punctuation  = p.uses_punctuation  or bool(re.search(r"[.!?]", text))
        p.uses_code_blocks  = p.uses_code_blocks  or bool(_CODE_MARKERS.search(text))
        p.prefers_bullet_points = p.prefers_bullet_points or bool(_BULLET_MARKERS.search(text))

        p.sample_count = n + 1

    def _load(self) -> StyleProfile:
        try:
            if self._path.exists():
                data = json.loads(self._path.read_text(encoding="utf-8"))
                return StyleProfile(**{k: v for k, v in data.items()
                                       if k in StyleProfile.__dataclass_fields__})
        except Exception:
            pass
        return StyleProfile()

    def _save(self):
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(asdict(self._profile), indent=2), encoding="utf-8")
        except Exception:
            pass
