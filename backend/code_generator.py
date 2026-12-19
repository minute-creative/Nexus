"""Self-development code generator — uses a loaded GGUF model (e.g. Qwen 3B)
to generate new Nexus modules, following the project's own conventions.

Indexes the Nexus source tree via RAG so the model sees real examples of how
backend modules, UI panels, tools, and plugins are structured.  Generated code
is syntax-checked and optionally written to disk as a staging step before the
user reviews and integrates it.
"""

from __future__ import annotations

import ast
import re
import textwrap
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QThread, Signal


# ── Nexus source indexing ────────────────────────────────────────────────────

_NEXUS_ROOT = Path(__file__).resolve().parent.parent

_RE_CLASS = re.compile(r"^class\s+(\w+)")
_RE_DEF = re.compile(r"^def\s+(\w+)")
_RE_IMPORT = re.compile(r"^(?:from\s+([\w.]+)\s+)?import\s+(.+)")


def _summarize_module(path: Path) -> dict:
    """Extract a lightweight summary of a Python module."""
    text = path.read_text(encoding="utf-8", errors="replace")
    classes, functions, imports = [], [], []
    for line in text.splitlines():
        m = _RE_CLASS.match(line)
        if m:
            classes.append(m.group(1))
            continue
        m = _RE_DEF.match(line)
        if m:
            functions.append(m.group(1))
            continue
        m = _RE_IMPORT.match(line)
        if m:
            imports.append(line.strip())
    docstring = ""
    try:
        tree = ast.parse(text)
        docstring = ast.get_docstring(tree) or ""
    except SyntaxError:
        pass
    return {
        "path": str(path.relative_to(_NEXUS_ROOT)),
        "docstring": docstring[:200],
        "classes": classes,
        "functions": functions,
        "imports": imports[:20],
        "lines": text.count("\n") + 1,
        "source": text,
    }


def index_nexus_source() -> list[dict]:
    """Return summaries of every Python module in the Nexus source tree."""
    modules = []
    for py in sorted(_NEXUS_ROOT.rglob("*.py")):
        if py.name.startswith("__") and py.name != "__init__.py":
            continue
        if ".git" in py.parts or "venv" in py.parts:
            continue
        try:
            modules.append(_summarize_module(py))
        except Exception:
            continue
    return modules


def _build_source_context(modules: list[dict], category: str) -> str:
    """Pick the most relevant source files for the requested module category."""
    category_lower = category.lower()
    relevance = {
        "backend": ["backend/"],
        "ui": ["ui/"],
        "tool": ["backend/tool_executor.py"],
        "plugin": ["backend/plugin_manager.py"],
    }
    prefixes = relevance.get(category_lower, ["backend/", "ui/"])

    selected = []
    for mod in modules:
        if any(mod["path"].startswith(p) for p in prefixes):
            selected.append(mod)

    parts = []
    budget = 6000
    for mod in selected[:12]:
        snippet = mod["source"][:budget // len(selected[:12])]
        parts.append(
            f"### {mod['path']}\n"
            f"Classes: {', '.join(mod['classes']) or 'none'}\n"
            f"Functions: {', '.join(mod['functions']) or 'none'}\n"
            f"```python\n{snippet}\n```"
        )
    return "\n\n".join(parts)


# ── Code validation ──────────────────────────────────────────────────────────

def validate_generated_code(code: str) -> dict:
    """Check generated Python code for syntax errors and basic style issues."""
    issues = []

    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {"valid": False, "issues": [f"Syntax error line {e.lineno}: {e.msg}"]}

    # Single-pass security scan: find dangerous calls regardless of import style
    found_os_system = False
    found_shell_true = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        # os.system(...)
        if (isinstance(func, ast.Attribute) and func.attr == "system"
                and isinstance(func.value, ast.Name) and func.value.id == "os"):
            found_os_system = True
        # system(...) via from os import system
        if isinstance(func, ast.Name) and func.id == "system":
            found_os_system = True
        # subprocess.run(..., shell=True) or run(..., shell=True)
        if isinstance(func, (ast.Attribute, ast.Name)):
            attr = func.attr if isinstance(func, ast.Attribute) else func.id
            if attr == "run":
                for kw in node.keywords:
                    if (kw.arg == "shell"
                            and isinstance(kw.value, ast.Constant)
                            and kw.value.value):
                        found_shell_true = True
    if found_os_system:
        issues.append("Security: os.system() found — use subprocess with list args")
    if found_shell_true:
        issues.append("Security: subprocess shell=True — use list args")

    lines = code.splitlines()
    for i, line in enumerate(lines, 1):
        if len(line) > 120:
            issues.append(f"Line {i}: exceeds 120 chars ({len(line)})")

    if not ast.get_docstring(tree):
        issues.append("Style: missing module docstring")

    return {"valid": True, "issues": issues}


# ── Prompt construction ──────────────────────────────────────────────────────

_SYSTEM_PROMPT = textwrap.dedent("""\
    You are Nexus Dev, a code generator that writes Python modules for the Nexus
    desktop application.  Nexus is a PySide6 + llama-cpp-python app that runs
    local GGUF models on Windows.

    Rules you MUST follow:
    1. Output ONLY valid Python code.  No markdown fences, no explanation text.
    2. Start with a module docstring (one line).
    3. Imports at the top of the file.
    4. Use pathlib.Path for file paths, never hardcoded separators.
    5. No os.system() or shell=True — use subprocess with list args + timeout.
    6. On Windows subprocess calls: use CREATE_NO_WINDOW flag.
    7. No blocking I/O on the main thread — use QThread for heavy work.
    8. No emojis in code or comments.
    9. Minimal comments — only when the WHY is non-obvious.
    10. Dark theme: zinc palette (#0d0d0f bg, #f4f4f5 text, #27272a borders).
    11. Follow the patterns you see in the reference code below.

    You will receive:
    - A description of the module to create
    - The module category (backend, ui, tool, plugin)
    - Reference code from existing Nexus modules
""")


def build_generation_prompt(
    description: str,
    category: str,
    modules: list[dict],
    extra_context: str = "",
) -> list[dict]:
    """Build the message list for the code generation request."""
    source_ctx = _build_source_context(modules, category)

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Generate a Nexus {category} module.\n\n"
                f"Description: {description}\n\n"
                f"Reference code from existing Nexus modules:\n\n{source_ctx}"
                + (f"\n\nAdditional context:\n{extra_context}" if extra_context else "")
                + "\n\nWrite the complete Python module now."
            ),
        },
    ]
    return messages


# ── Generation worker (runs off main thread) ────────────────────────────────

class CodeGenWorker(QThread):
    """Generate a Nexus module using the currently loaded model."""

    token_received = Signal(str)
    finished = Signal(str)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, model_manager, description: str, category: str,
                 extra_context: str = ""):
        super().__init__()
        self._mm = model_manager
        self._description = description
        self._category = category
        self._extra_context = extra_context
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            if not self._mm.is_loaded():
                self.error.emit("No model loaded. Load a Qwen 3B GGUF first.")
                return

            self.progress.emit("Indexing Nexus source tree...")
            modules = index_nexus_source()

            self.progress.emit(f"Found {len(modules)} modules. Building prompt...")
            messages = build_generation_prompt(
                self._description,
                self._category,
                modules,
                self._extra_context,
            )

            self.progress.emit("Generating code...")
            gen_settings = {
                "temperature": 0.3,
                "top_p": 0.9,
                "min_p": 0.05,
                "max_tokens": 4096,
            }

            parts: list[str] = []
            for chunk in self._mm.stream(messages, gen_settings):
                if self._stop:
                    break
                parts.append(chunk)
                self.token_received.emit(chunk)

            full_code = "".join(parts)
            full_code = _strip_markdown_fences(full_code)

            self.progress.emit("Validating...")
            result = validate_generated_code(full_code)
            if not result["valid"]:
                self.error.emit(
                    f"Generated code has errors:\n"
                    + "\n".join(result["issues"])
                    + f"\n\n--- Raw output ---\n{full_code}"
                )
                return

            if result["issues"]:
                self.progress.emit(
                    f"Warnings: {len(result['issues'])} style issues"
                )

            self.finished.emit(full_code)
        except Exception as e:
            self.error.emit(str(e))


_RE_FENCED_BLOCK = re.compile(
    r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL
)


def _strip_markdown_fences(text: str) -> str:
    """Extract Python code from markdown fences if present."""
    text = text.strip()
    m = _RE_FENCED_BLOCK.search(text)
    if m:
        return m.group(1).strip()
    if text.startswith("```python"):
        text = text[len("```python"):].strip()
    elif text.startswith("```"):
        text = text[3:].strip()
    if text.endswith("```"):
        text = text[:-3].strip()
    return text


# ── Convenience: generate and save ──────────────────────────────────────────

def module_path(filename: str, category: str = "backend",
                overwrite: bool = False) -> Path:
    """Return where a generated module goes. Raises if the name is unsafe or taken."""
    target_dirs = {
        "backend": _NEXUS_ROOT / "backend",
        "ui": _NEXUS_ROOT / "ui",
        "tool": _NEXUS_ROOT / "backend",
        "plugin": _NEXUS_ROOT / "plugins",
    }
    target = target_dirs.get(category, _NEXUS_ROOT / "backend")

    if not filename.endswith(".py"):
        filename += ".py"

    path = (target / filename).resolve()
    if not path.is_relative_to(_NEXUS_ROOT.resolve()):
        raise ValueError(f"Filename escapes project directory: {filename}")
    if path.exists() and not overwrite:
        raise FileExistsError(f"File already exists: {path.name}")
    return path


def save_generated_module(code: str, filename: str,
                          category: str = "backend",
                          overwrite: bool = False) -> Path:
    """Write generated code to the appropriate Nexus directory."""
    path = module_path(filename, category, overwrite)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code, encoding="utf-8")
    return path


# ── Tool registration (for the AI to call via tool_executor pattern) ────────

CODEGEN_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "generate_nexus_module",
        "description": (
            "Generate a new Python module for the Nexus application. "
            "The module is generated following Nexus conventions, validated, "
            "and saved to the appropriate directory."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "description": {
                    "type": "string",
                    "description": "What the module should do",
                },
                "category": {
                    "type": "string",
                    "enum": ["backend", "ui", "tool", "plugin"],
                    "description": "Module category",
                },
                "filename": {
                    "type": "string",
                    "description": "Output filename (e.g. 'my_feature.py')",
                },
            },
            "required": ["description", "category", "filename"],
        },
    },
}
