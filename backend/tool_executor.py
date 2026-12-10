"""Tool executor — file operations, web search, calculator, shell commands.

Each tool follows the OpenAI function-calling schema so the model can
invoke them via JSON tool calls in the message stream.
"""

from __future__ import annotations

import ast
import json
import math
import operator
import os
import re
import subprocess
from pathlib import Path
from typing import Any


# ── Tool registry ─────────────────────────────────────────────────────────────

TOOLS: list[dict] = []


def _tool(name: str, description: str, parameters: dict):
    """Decorator to register a tool."""
    def decorator(fn):
        TOOLS.append({
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters,
            },
            "_fn": fn,
        })
        return fn
    return decorator


def get_tool_schemas() -> list[dict]:
    return [{"type": t["type"], "function": t["function"]} for t in TOOLS]


def execute_tool(name: str, args: dict) -> str:
    """Execute a registered tool by name. Returns string result."""
    for tool in TOOLS:
        if tool["function"]["name"] == name:
            try:
                return str(tool["_fn"](**args))
            except Exception as exc:
                return f"Error: {exc}"
    return f"Unknown tool: {name}"


# ── File operations ───────────────────────────────────────────────────────────

@_tool(
    "read_file",
    "Read the contents of a file. Returns up to 10 KB.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Absolute or relative file path"},
        },
        "required": ["path"],
    },
)
def read_file(path: str) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"File not found: {path}"
    if p.stat().st_size > 10_240:
        return p.read_text(encoding="utf-8", errors="replace")[:10_240] + "\n… (truncated)"
    return p.read_text(encoding="utf-8", errors="replace")


@_tool(
    "write_file",
    "Write text to a file, creating it if needed.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"},
        },
        "required": ["path", "content"],
    },
)
def write_file(path: str, content: str) -> str:
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"Written {len(content)} chars to {path}"


@_tool(
    "list_directory",
    "List files and folders in a directory.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Directory path"},
            "pattern": {"type": "string", "description": "Glob pattern, e.g. *.py"},
        },
        "required": ["path"],
    },
)
def list_directory(path: str, pattern: str = "*") -> str:
    p = Path(path).expanduser()
    if not p.is_dir():
        return f"Not a directory: {path}"
    items = sorted(p.glob(pattern))
    lines = []
    for item in items[:200]:
        prefix = "📁 " if item.is_dir() else "📄 "
        lines.append(f"{prefix}{item.name}")
    if len(items) > 200:
        lines.append(f"… and {len(items) - 200} more")
    return "\n".join(lines) or "(empty)"


@_tool(
    "search_files",
    "Recursively search files for a text pattern.",
    {
        "type": "object",
        "properties": {
            "folder": {"type": "string"},
            "pattern": {"type": "string", "description": "Regex pattern to search for"},
            "file_glob": {"type": "string", "description": "Filter files, e.g. *.py"},
        },
        "required": ["folder", "pattern"],
    },
)
def search_files(folder: str, pattern: str, file_glob: str = "*") -> str:
    root = Path(folder).expanduser()
    hits = []
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as e:
        return f"Invalid regex: {e}"
    for f in root.rglob(file_glob):
        if not f.is_file():
            continue
        try:
            for i, line in enumerate(
                f.read_text(encoding="utf-8", errors="replace").splitlines(), 1
            ):
                if regex.search(line):
                    hits.append(f"{f}:{i}: {line.strip()}")
                    if len(hits) >= 50:
                        break
        except Exception:
            continue
        if len(hits) >= 50:
            break
    return "\n".join(hits) if hits else "No matches found."


# ── Calculator ────────────────────────────────────────────────────────────────

_SAFE_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.Pow: operator.pow, ast.USub: operator.neg,
    ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
}


def _eval_expr(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.BinOp):
        op = _SAFE_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"Unsupported op: {node.op}")
        return op(_eval_expr(node.left), _eval_expr(node.right))
    if isinstance(node, ast.UnaryOp):
        op = _SAFE_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"Unsupported op: {node.op}")
        return op(_eval_expr(node.operand))
    if isinstance(node, ast.Call):
        fname = node.func.id if isinstance(node.func, ast.Name) else None
        allowed = {"sqrt", "abs", "log", "log2", "log10", "sin", "cos", "tan",
                   "ceil", "floor", "round", "factorial"}
        if fname in allowed:
            args = [_eval_expr(a) for a in node.args]
            return getattr(math, fname)(*args) if hasattr(math, fname) else abs(*args)
    raise ValueError(f"Unsupported expression: {ast.dump(node)}")


@_tool(
    "calculator",
    "Evaluate a mathematical expression safely.",
    {
        "type": "object",
        "properties": {
            "expression": {"type": "string", "description": "Math expression, e.g. sqrt(2)*3+1"},
        },
        "required": ["expression"],
    },
)
def calculator(expression: str) -> str:
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        result = _eval_expr(tree.body)
        return str(result)
    except Exception as exc:
        return f"Error: {exc}"


# ── Web search (DuckDuckGo Instant Answer) ────────────────────────────────────

@_tool(
    "web_search",
    "Search the web and return a brief summary of results.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
        },
        "required": ["query"],
    },
)
def web_search(query: str) -> str:
    try:
        import urllib.request
        import urllib.parse
        url = "https://api.duckduckgo.com/?q=" + urllib.parse.quote(query) + "&format=json&no_html=1"
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read().decode())
        lines = []
        if data.get("AbstractText"):
            lines.append(data["AbstractText"])
        for r in data.get("RelatedTopics", [])[:5]:
            if isinstance(r, dict) and r.get("Text"):
                lines.append(r["Text"])
        return "\n".join(lines) if lines else "No results found."
    except Exception as exc:
        return f"Search failed: {exc}"
