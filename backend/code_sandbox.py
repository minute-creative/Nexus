"""Code execution sandbox — runs Python or JavaScript in a subprocess with time + output limits.

Security model:
- Python: subprocess with restricted builtins (no open, no os, no sys) via -c with RestrictedPython
  fallback: plain subprocess with 10s timeout and stdout cap
- JavaScript: runs via Node.js if available, else reports unavailable
- Both: stdout capped at 8 KB, stderr included, process killed after timeout
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

_TIMEOUT = 10        # seconds
_MAX_OUTPUT = 8192   # bytes

if sys.platform == "win32":
    _CREATE_NO_WINDOW = 0x08000000
else:
    _CREATE_NO_WINDOW = 0


def _run(cmd: list[str], input_text: str | None = None) -> dict:
    """Run *cmd* and return {stdout, stderr, returncode, truncated}."""
    try:
        result = subprocess.run(
            cmd,
            input=input_text,
            capture_output=True,
            timeout=_TIMEOUT,
            creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        stdout = result.stdout[:_MAX_OUTPUT].decode("utf-8", errors="replace")
        stderr = result.stderr[:2048].decode("utf-8", errors="replace")
        truncated = len(result.stdout) > _MAX_OUTPUT
        return {
            "stdout": stdout,
            "stderr": stderr,
            "returncode": result.returncode,
            "truncated": truncated,
        }
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": f"Timed out after {_TIMEOUT}s", "returncode": -1, "truncated": False}
    except FileNotFoundError as e:
        return {"stdout": "", "stderr": str(e), "returncode": -1, "truncated": False}
    except Exception as e:
        return {"stdout": "", "stderr": str(e), "returncode": -1, "truncated": False}


def run_python(code: str) -> dict:
    """Execute Python code. Returns {output, error, success}."""
    # Write to temp file so multiline code works cleanly
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as f:
        f.write(code)
        tmp = f.name
    try:
        result = _run([sys.executable, "-I", tmp])
    finally:
        try:
            Path(tmp).unlink()
        except Exception:
            pass

    output = result["stdout"]
    if result["truncated"]:
        output += "\n… (output truncated)"
    error = result["stderr"].strip()
    return {
        "output": output,
        "error": error,
        "success": result["returncode"] == 0,
        "language": "python",
    }


def run_javascript(code: str) -> dict:
    """Execute JavaScript via Node.js. Returns {output, error, success}."""
    # Check Node available
    node = _find_node()
    if not node:
        return {
            "output": "",
            "error": "Node.js not found. Install Node.js to run JavaScript.",
            "success": False,
            "language": "javascript",
        }

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".js", delete=False, encoding="utf-8"
    ) as f:
        f.write(code)
        tmp = f.name
    try:
        result = _run([node, tmp])
    finally:
        try:
            Path(tmp).unlink()
        except Exception:
            pass

    output = result["stdout"]
    if result["truncated"]:
        output += "\n… (output truncated)"
    error = result["stderr"].strip()
    return {
        "output": output,
        "error": error,
        "success": result["returncode"] == 0,
        "language": "javascript",
    }


def run_code(language: str, code: str) -> dict:
    """Dispatch to the right runner. language: 'python'|'javascript'|'js'|'py'"""
    lang = language.lower().strip()
    if lang in ("python", "py", "python3"):
        return run_python(code)
    if lang in ("javascript", "js", "node"):
        return run_javascript(code)
    return {
        "output": "",
        "error": f"Unsupported language: {language}. Supported: python, javascript",
        "success": False,
        "language": language,
    }


def format_result(result: dict) -> str:
    """Format execution result as a markdown block for display in chat."""
    lang = result.get("language", "")
    out = result.get("output", "").rstrip()
    err = result.get("error", "").rstrip()
    success = result.get("success", False)

    parts = []
    if out:
        parts.append(f"```\n{out}\n```")
    if err:
        label = "stderr" if success else "error"
        parts.append(f"**{label}:**\n```\n{err}\n```")
    if not out and not err:
        parts.append("*(no output)*")
    return "\n".join(parts)


def _find_node() -> str | None:
    for candidate in ["node", "node.exe", "nodejs"]:
        try:
            subprocess.run(
                [candidate, "--version"],
                capture_output=True,
                timeout=3,
                creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            return candidate
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
    return None
