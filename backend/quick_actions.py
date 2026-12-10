from dataclasses import dataclass


@dataclass
class QuickAction:
    id: str
    label: str
    icon: str
    system_prompt: str
    user_template: str  # {text} replaced with clipboard/selection


BUILT_IN_ACTIONS: list[QuickAction] = [
    QuickAction(
        "summarize", "Summarize", "📋",
        "You are a concise summarizer.",
        "Summarize this in 2-3 sentences:\n\n{text}",
    ),
    QuickAction(
        "translate", "Translate to English", "🔄",
        "You are a translator. Translate to English. Output only the translation.",
        "{text}",
    ),
    QuickAction(
        "fix_grammar", "Fix Grammar", "✏️",
        "Fix grammar and spelling. Output only the corrected text.",
        "{text}",
    ),
    QuickAction(
        "explain_code", "Explain Code", "💻",
        "Explain this code clearly and concisely.",
        "Explain this code:\n\n```\n{text}\n```",
    ),
    QuickAction(
        "eli5", "Explain Simply", "💡",
        "Explain like I'm 5 years old. Use simple words and analogies.",
        "Explain this simply:\n\n{text}",
    ),
]


def get_action(action_id: str) -> QuickAction | None:
    for a in BUILT_IN_ACTIONS:
        if a.id == action_id:
            return a
    return None


def build_messages(action: QuickAction, text: str) -> list[dict]:
    return [
        {"role": "system", "content": action.system_prompt},
        {"role": "user", "content": action.user_template.replace("{text}", text)},
    ]


def execute_action(action: QuickAction, text: str, model_manager) -> str:
    messages = build_messages(action, text)
    return model_manager.complete(messages, {"max_tokens": 1024, "temperature": 0.3})
