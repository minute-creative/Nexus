"""Model router — smart model selector that picks the best loaded model for a task."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RoutingHint:
    task_type: str          # "code", "chat", "vision", "summary", "translation", etc.
    max_tokens: int = 2048  # rough budget
    needs_vision: bool = False
    language: str = "en"
    prefer_speed: bool = False


# Task classifiers: map regex patterns to task types
_TASK_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(code|function|def |class |import |fix this|debug|bug)\b", re.I), "code"),
    (re.compile(r"\b(translate|translation|en français|auf deutsch|en español)\b", re.I), "translation"),
    (re.compile(r"\b(summarize|summary|tldr|tl;dr|summarise)\b", re.I), "summary"),
    (re.compile(r"\b(image|photo|picture|screenshot|what.*see|describe.*image)\b", re.I), "vision"),
    (re.compile(r"\b(write|essay|article|blog|draft|story)\b", re.I), "writing"),
    (re.compile(r"\b(math|calculate|equation|solve|integral|derivative)\b", re.I), "math"),
]

# Model capability hints based on common naming conventions
_MODEL_CAPS: dict[str, list[str]] = {
    "code":        ["code", "coder", "deepseek-coder", "codellama", "starcoder", "qwen-coder"],
    "vision":      ["llava", "vision", "moondream", "cogvlm", "bakllava", "minicpm-v"],
    "translation": ["multilingual", "opus", "nllb", "mbart"],
    "summary":     ["instruct", "chat"],
    "math":        ["math", "deepseek-math", "mathstral"],
    "writing":     ["instruct", "chat", "hermes", "mistral"],
    "chat":        ["instruct", "chat", "hermes"],
}


def classify_task(prompt: str, has_image: bool = False) -> str:
    """Classify the user's prompt into a task type."""
    if has_image:
        return "vision"
    for pattern, task_type in _TASK_PATTERNS:
        if pattern.search(prompt):
            return task_type
    return "chat"


def score_model_for_task(model_path: str, task_type: str) -> int:
    """Return a 0-10 score for how well a model suits a task.

    Uses filename heuristics — not a guarantee, but better than random selection.
    """
    name = Path(model_path).name.lower()
    keywords = _MODEL_CAPS.get(task_type, _MODEL_CAPS["chat"])
    score = 0
    for kw in keywords:
        if kw in name:
            score += 3
    # Larger context windows are generally better
    if "128k" in name or "128k" in name:
        score += 1
    if "7b" in name or "8b" in name:
        score += 1  # good general-purpose size
    return min(score, 10)


class ModelRouter:
    """Routes inference requests to the best available model."""

    def __init__(self):
        self._available: list[str] = []  # list of loaded model paths

    def set_available(self, paths: list[str]):
        """Update the list of currently loaded / available model paths."""
        self._available = list(paths)

    def route(self, prompt: str, hint: RoutingHint | None = None) -> str | None:
        """Return the best model path for the given prompt, or None if no models available."""
        if not self._available:
            return None
        if len(self._available) == 1:
            return self._available[0]

        if hint is None:
            task_type = classify_task(prompt)
            hint = RoutingHint(task_type=task_type)

        task_type = hint.task_type or classify_task(prompt, hint.needs_vision)

        # Score each available model
        scored = [
            (score_model_for_task(p, task_type), p)
            for p in self._available
        ]
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]

    def route_with_reason(self, prompt: str, hint: RoutingHint | None = None) -> tuple[str | None, str]:
        """Return (model_path, reason_string) for transparency."""
        if not self._available:
            return None, "No models available."
        path = self.route(prompt, hint)
        if hint is None:
            task_type = classify_task(prompt)
        else:
            task_type = hint.task_type
        name = Path(path).name if path else "unknown"
        return path, f"Selected '{name}' for task type '{task_type}'"
