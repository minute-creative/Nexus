"""Conversation branch tree model — builds a tree structure from a conversation's branch dict."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BranchNode:
    branch_id: str
    label: str
    parent_id: str | None
    children: list["BranchNode"] = field(default_factory=list)
    message_count: int = 0
    is_current: bool = False


def build_tree(conv: dict) -> BranchNode:
    """Return a BranchNode tree rooted at 'main'."""
    branches: dict = conv.get("branches", {})
    current = conv.get("current_branch", "main")

    nodes: dict[str, BranchNode] = {}
    for bid, bdata in branches.items():
        label = bdata.get("name", bid)
        parent = bdata.get("parent_branch")
        msgs = bdata.get("messages", [])
        msg_count = sum(1 for m in msgs if m.get("role") in ("user", "assistant"))
        nodes[bid] = BranchNode(
            branch_id=bid,
            label=label,
            parent_id=parent,
            message_count=msg_count,
            is_current=(bid == current),
        )

    # Wire children
    root = nodes.get("main") or BranchNode("main", "main", None, is_current=(current == "main"))
    for node in nodes.values():
        if node.branch_id == "main":
            continue
        parent_node = nodes.get(node.parent_id or "main", root)
        parent_node.children.append(node)

    return root
