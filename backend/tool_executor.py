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

from backend import agent_changelog, file_access

_settings = None


def configure(settings_manager) -> None:
    """Give the tools the app settings: folder permissions and compliance mode."""
    global _settings
    _settings = settings_manager
    file_access.configure(settings_manager)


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
    if not file_access.can_read(p):
        return file_access.denied_message(path, "read")
    if not p.exists():
        return f"File not found: {path}"
    if p.stat().st_size > 10_240:
        return p.read_text(encoding="utf-8", errors="replace")[:10_240] + "\n… (truncated)"
    return p.read_text(encoding="utf-8", errors="replace")


@_tool(
    "write_file",
    "Write text to a file, creating it if needed. Replaces the whole file. "
    "The change is recorded so the user can review and undo it.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"},
            "reason": {"type": "string", "description": "One short sentence: why this change is needed"},
        },
        "required": ["path", "content"],
    },
)
def write_file(path: str, content: str, reason: str = "") -> str:
    p = Path(path).expanduser()
    if not file_access.can_edit(p):
        return file_access.denied_message(path, "change")
    change = agent_changelog.shared().write_file(p, content.encode("utf-8"), reason)
    return f"{change['action']} {path} (+{change['added']} -{change['removed']} lines)"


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
    if not file_access.can_read(p):
        return file_access.denied_message(path, "list")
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
    if not file_access.can_read(root):
        return file_access.denied_message(folder, "search")
    hits = []
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as e:
        return f"Invalid regex: {e}"
    for f in root.rglob(file_glob):
        if not f.is_file() or not file_access.can_read(f):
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


# ── Web search ────────────────────────────────────────────────────────────────

@_tool(
    "web_search",
    "Search the web and return a list of relevant results with titles, URLs, and snippets.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The search query"},
            "num_results": {"type": "integer", "description": "Max results to return (1-10)", "default": 5},
        },
        "required": ["query"],
    },
)
def web_search(query: str, num_results: int = 5) -> str:
    from backend.compliance import is_enabled
    if is_enabled(_settings):
        return "Web search is off because Compliance Mode is on."
    if _settings is not None and _settings.get("agent.web_search", False) is not True:
        return "Web search is off. The user can turn it on in Settings, Privacy."
    num_results = max(1, min(10, int(num_results)))
    result = _search_ddg_html(query, num_results)
    if result:
        return result
    return _search_ddg_api(query, num_results)


def _search_ddg_html(query: str, num_results: int) -> str:
    """Scrape DuckDuckGo HTML search for real result snippets."""
    try:
        import urllib.request
        import urllib.parse
        import html
        import re as _re

        url = (
            "https://html.duckduckgo.com/html/?q="
            + urllib.parse.quote_plus(query)
        )
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; Nexus/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")

        # Extract result blocks: title, URL, snippet
        results: list[str] = []
        # Pattern matches DDG HTML result structure
        block_re = _re.compile(
            r'class="result__title"[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
            r'class="result__snippet"[^>]*>(.*?)</(?:a|span)>',
            _re.S,
        )
        for m in block_re.finditer(body):
            url_raw, title_raw, snippet_raw = m.group(1), m.group(2), m.group(3)
            title = html.unescape(_re.sub(r"<[^>]+>", "", title_raw)).strip()
            snippet = html.unescape(_re.sub(r"<[^>]+>", "", snippet_raw)).strip()
            # DDG wraps URLs — extract uddg param
            uddg = _re.search(r"uddg=([^&]+)", url_raw)
            display_url = urllib.parse.unquote(uddg.group(1)) if uddg else url_raw
            if title and snippet:
                results.append(f"**{title}**\n{display_url}\n{snippet}")
            if len(results) >= num_results:
                break

        if results:
            return f"Search results for '{query}':\n\n" + "\n\n".join(results)
        return ""
    except Exception:
        return ""


def _search_ddg_api(query: str, num_results: int) -> str:
    """Fallback: DuckDuckGo Instant Answer API."""
    try:
        import urllib.request
        import urllib.parse
        url = (
            "https://api.duckduckgo.com/?q="
            + urllib.parse.quote(query)
            + "&format=json&no_html=1&skip_disambig=1"
        )
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read().decode())
        lines: list[str] = []
        if data.get("AbstractText"):
            src = data.get("AbstractSource", "")
            lines.append(f"{data['AbstractText']}\nSource: {src}")
        for r in data.get("RelatedTopics", [])[:num_results]:
            if isinstance(r, dict) and r.get("Text"):
                link = r.get("FirstURL", "")
                lines.append(f"{r['Text']}\n{link}")
        return (
            f"Search results for '{query}':\n\n" + "\n\n".join(lines)
            if lines
            else "No results found."
        )
    except Exception as exc:
        return f"Search failed: {exc}"


# ── Code generation (self-dev) ───────────────────────────────────────────────

@_tool(
    "generate_nexus_module",
    "Generate a new Python module for Nexus following project conventions. "
    "Uses RAG over the existing codebase to produce idiomatic code. "
    "This is a long-running tool — generation may take several minutes.",
    {
        "type": "object",
        "properties": {
            "description": {
                "type": "string",
                "description": "What the module should do",
            },
            "category": {
                "type": "string",
                "enum": ["backend", "ui", "tool", "plugin"],
                "description": "Module category (determines target directory)",
            },
            "filename": {
                "type": "string",
                "description": "Output filename, e.g. 'thermal_monitor.py'",
            },
        },
        "required": ["description", "category", "filename"],
    },
)
def generate_nexus_module(description: str, category: str, filename: str) -> str:
    import threading
    from backend.code_generator import (
        index_nexus_source,
        build_generation_prompt,
        validate_generated_code,
        module_path,
        _strip_markdown_fences,
    )
    from backend import _shared_model_manager as mm
    if mm is None or not mm.is_loaded():
        return "Error: no model loaded. Load a GGUF model first."

    result_box: list[str] = []

    def _generate():
        try:
            modules = index_nexus_source()
            messages = build_generation_prompt(description, category, modules)
            gen_settings = {
                "temperature": 0.3, "top_p": 0.9,
                "min_p": 0.05, "max_tokens": 4096,
            }
            parts: list[str] = []
            for chunk in mm.stream(messages, gen_settings):
                parts.append(chunk)

            code = _strip_markdown_fences("".join(parts))
            vr = validate_generated_code(code)
            if not vr["valid"]:
                result_box.append(
                    "Generation failed — syntax errors:\n"
                    + "\n".join(vr["issues"])
                )
                return

            path = module_path(filename, category)
            path.parent.mkdir(parents=True, exist_ok=True)
            agent_changelog.shared().write_file(path, code.encode("utf-8"), description)
            warnings = ""
            if vr["issues"]:
                warnings = "\nWarnings: " + "; ".join(vr["issues"][:5])
            result_box.append(
                f"Module saved to {path} ({len(code.splitlines())} lines)"
                + warnings
            )
        except Exception as exc:
            result_box.append(f"Error: {exc}")

    worker = threading.Thread(target=_generate, daemon=True)
    worker.start()
    worker.join(timeout=300)
    if worker.is_alive():
        return "Error: generation timed out after 5 minutes."
    return result_box[0] if result_box else "Error: generation produced no output."
