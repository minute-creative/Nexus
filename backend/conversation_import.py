"""Import conversations from Claude.ai, ChatGPT, and plain JSON/Markdown exports."""
import json
import re
import uuid
from pathlib import Path
from typing import List, Dict


def _new_conv(title: str, messages: List[Dict]) -> dict:
    conv_id = str(uuid.uuid4())
    return {
        "id": conv_id,
        "title": title[:80],
        "messages": messages,
        "current_branch": "main",
        "branches": {"main": {"name": "main", "messages": messages, "fork_at": 0}},
        "messages_by_branch": {"main": messages},
    }


def import_claude_export(path: str) -> List[dict]:
    """Import from Claude.ai data export (conversations.json)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    convs = []
    items = data if isinstance(data, list) else data.get("conversations", [data])
    for item in items:
        title = item.get("name") or item.get("title") or "Imported from Claude"
        messages = []
        for turn in item.get("chat_messages", item.get("messages", [])):
            role = turn.get("sender", turn.get("role", ""))
            if role == "human":
                role = "user"
            elif role == "assistant":
                role = "assistant"
            else:
                continue
            content_parts = turn.get("content", turn.get("text", ""))
            if isinstance(content_parts, list):
                text = " ".join(
                    p.get("text", "") if isinstance(p, dict) else str(p)
                    for p in content_parts
                )
            else:
                text = str(content_parts)
            if text.strip():
                messages.append({"role": role, "content": text.strip()})
        if messages:
            convs.append(_new_conv(title, messages))
    return convs


def import_chatgpt_export(path: str) -> List[dict]:
    """Import from ChatGPT data export (conversations.json)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    convs = []
    items = data if isinstance(data, list) else [data]
    for item in items:
        title = item.get("title", "Imported from ChatGPT")
        mapping = item.get("mapping", {})
        messages = []

        # Build ordered message list from mapping — iterative BFS to avoid
        # hitting Python's recursion limit on long exports (1000+ nodes).
        all_children: set = set()
        for node in mapping.values():
            for c in node.get("children", []):
                all_children.add(c)
        roots = [nid for nid in mapping if nid not in all_children]

        from collections import deque
        queue: deque = deque(roots)
        visited: set = set()
        while queue:
            node_id = queue.popleft()
            if node_id in visited or node_id not in mapping:
                continue
            visited.add(node_id)
            node = mapping[node_id]
            msg = node.get("message")
            if msg:
                role = msg.get("author", {}).get("role", "")
                if role in ("user", "assistant"):
                    parts = msg.get("content", {}).get("parts", [])
                    text = " ".join(str(p) for p in parts if isinstance(p, str))
                    if text.strip():
                        messages.append({"role": role, "content": text.strip()})
            for child_id in node.get("children", []):
                queue.append(child_id)

        if messages:
            convs.append(_new_conv(title, messages))
    return convs


def import_markdown(path: str) -> List[dict]:
    """Import a Markdown file as a single conversation."""
    with open(path, encoding="utf-8") as f:
        text = f.read()

    title = Path(path).stem.replace("_", " ").replace("-", " ").title()
    # Try to get title from first heading
    m = re.match(r"^#\s+(.+)$", text, re.MULTILINE)
    if m:
        title = m.group(1).strip()

    messages = []
    # Pattern: ## You / ## Human → user, ## Nexus / ## Assistant → assistant
    pattern = re.split(r"^##\s+(.+)$", text, flags=re.MULTILINE)
    i = 1
    while i < len(pattern) - 1:
        heading = pattern[i].strip().lower()
        content = pattern[i + 1].strip()
        if heading in ("you", "human", "user"):
            messages.append({"role": "user", "content": content})
        elif heading in ("nexus", "assistant", "ai", "claude", "chatgpt"):
            messages.append({"role": "assistant", "content": content})
        i += 2

    if not messages and text.strip():
        messages = [{"role": "user", "content": text.strip()}]

    return [_new_conv(title, messages)] if messages else []


def import_json_generic(path: str) -> List[dict]:
    """Import a generic JSON array of {role, content} messages."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    title = Path(path).stem.replace("_", " ").title()
    if isinstance(data, list) and data and "role" in data[0]:
        messages = [m for m in data if m.get("role") in ("user", "assistant", "system")]
        return [_new_conv(title, messages)] if messages else []

    # Try Claude/ChatGPT format automatically
    try:
        result = import_claude_export(path)
        if result:
            return result
    except Exception:
        pass
    try:
        result = import_chatgpt_export(path)
        if result:
            return result
    except Exception:
        pass
    return []


def auto_import(path: str) -> List[dict]:
    """Detect format and import."""
    p = Path(path)
    if p.suffix.lower() == ".md":
        return import_markdown(path)
    if p.suffix.lower() == ".json":
        return import_json_generic(path)
    return []
