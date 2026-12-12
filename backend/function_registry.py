"""Custom function calling — lets users define JSON tools the model can invoke.

Tool definitions follow the OpenAI function-calling schema:
{
  "name": "get_weather",
  "description": "Get current weather for a city",
  "parameters": {
    "type": "object",
    "properties": {
      "city": {"type": "string", "description": "City name"}
    },
    "required": ["city"]
  },
  "implementation": {
    "type": "shell",          # or "python" | "http"
    "command": "curl ...",    # for shell
    "code": "...",            # for python
    "url": "...",             # for http
    "method": "GET"
  }
}
"""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    _CREATE_NO_WINDOW = 0x08000000
else:
    _CREATE_NO_WINDOW = 0

_TIMEOUT = 15


class FunctionRegistry:
    """Load, save, validate, and execute user-defined tools."""

    def __init__(self, store_path: Path):
        self._path = Path(store_path)
        self._tools: dict[str, dict] = {}
        if self._path.exists():
            try:
                self._tools = json.loads(self._path.read_text("utf-8"))
            except Exception:
                self._tools = {}

    # ── CRUD ──────────────────────────────────────────────────────────────────

    def add_tool(self, definition: dict) -> str | None:
        """Validate and register a tool. Returns error string or None on success."""
        err = self._validate(definition)
        if err:
            return err
        self._tools[definition["name"]] = definition
        self._save()
        return None

    def remove_tool(self, name: str) -> bool:
        if name not in self._tools:
            return False
        del self._tools[name]
        self._save()
        return True

    def get_tool(self, name: str) -> dict | None:
        return self._tools.get(name)

    def list_tools(self) -> list[dict]:
        return list(self._tools.values())

    def openai_schemas(self) -> list[dict]:
        """Return tool definitions in OpenAI function-calling format for the model."""
        result = []
        for t in self._tools.values():
            schema = {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("parameters", {"type": "object", "properties": {}}),
                },
            }
            result.append(schema)
        return result

    # ── Execution ─────────────────────────────────────────────────────────────

    def execute(self, name: str, arguments: dict) -> dict:
        """Execute a tool call. Returns {result, error, success}."""
        tool = self._tools.get(name)
        if not tool:
            return {"result": None, "error": f"Unknown tool: {name}", "success": False}

        impl = tool.get("implementation", {})
        impl_type = impl.get("type", "shell")

        try:
            if impl_type == "shell":
                return self._exec_shell(impl, arguments)
            elif impl_type == "python":
                return self._exec_python(impl, arguments)
            elif impl_type == "http":
                return self._exec_http(impl, arguments)
            else:
                return {"result": None, "error": f"Unknown impl type: {impl_type}", "success": False}
        except Exception as e:
            return {"result": None, "error": str(e), "success": False}

    def _exec_shell(self, impl: dict, args: dict) -> dict:
        cmd = impl.get("command", "")
        # The command template is user-authored, but arg values are model-generated
        # and therefore untrusted: shell-quote each one so it cannot break out of its
        # argument position and inject additional commands.
        for k, v in args.items():
            cmd = cmd.replace(f"{{{k}}}", shlex.quote(str(v)))
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            timeout=_TIMEOUT,
            creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        out = result.stdout.decode("utf-8", errors="replace").strip()
        err = result.stderr.decode("utf-8", errors="replace").strip()
        success = result.returncode == 0
        return {"result": out, "error": err if not success else None, "success": success}

    def _exec_python(self, impl: dict, args: dict) -> dict:
        code = impl.get("code", "")
        # Inject args as local variables
        preamble = f"_args = {json.dumps(args)}\n"
        full_code = preamble + code
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(full_code)
            tmp = f.name
        try:
            result = subprocess.run(
                [sys.executable, "-I", tmp],
                capture_output=True,
                timeout=_TIMEOUT,
                creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            out = result.stdout.decode("utf-8", errors="replace").strip()
            err = result.stderr.decode("utf-8", errors="replace").strip()
            success = result.returncode == 0
            return {"result": out, "error": err if not success else None, "success": success}
        finally:
            Path(tmp).unlink(missing_ok=True)

    def _exec_http(self, impl: dict, args: dict) -> dict:
        try:
            import httpx
        except ImportError:
            return {"result": None, "error": "httpx not installed", "success": False}

        url = impl.get("url", "")
        method = impl.get("method", "GET").upper()
        for k, v in args.items():
            url = url.replace(f"{{{k}}}", str(v))

        resp = httpx.request(method, url, timeout=_TIMEOUT)
        return {
            "result": resp.text[:8192],
            "error": None if resp.is_success else f"HTTP {resp.status_code}",
            "success": resp.is_success,
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _validate(self, t: dict) -> str | None:
        if not t.get("name"):
            return "Tool must have a 'name'"
        name = t["name"]
        if not name.replace("_", "").replace("-", "").isalnum():
            return "Tool name must be alphanumeric with _ or -"
        impl = t.get("implementation")
        if not impl:
            return "Tool must have an 'implementation'"
        if impl.get("type") not in ("shell", "python", "http"):
            return "implementation.type must be 'shell', 'python', or 'http'"
        return None

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._tools, indent=2), "utf-8")
