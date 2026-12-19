"""Agentic loop — repeatedly calls the model + executes tool calls until done.

The model is given the tool schemas and runs steps until it produces a
final response with no tool calls (or hits the step limit).
"""

from __future__ import annotations

import json
from typing import Callable, Iterator

from backend import agent_changelog
from backend.tool_executor import execute_tool, get_tool_schemas


MAX_STEPS = 10


class AgentStep:
    def __init__(self, step: int, tool_name: str | None, tool_args: dict,
                 tool_result: str | None, model_text: str):
        self.step = step
        self.tool_name = tool_name
        self.tool_args = tool_args
        self.tool_result = tool_result
        self.model_text = model_text

    def as_dict(self) -> dict:
        return {
            "step": self.step,
            "tool_name": self.tool_name,
            "tool_args": self.tool_args,
            "tool_result": self.tool_result,
            "model_text": self.model_text,
        }


class AgentRunner:
    """Run an agentic loop, yielding AgentStep objects."""

    def __init__(self, model_manager, settings_manager):
        self._mm = model_manager
        self._sm = settings_manager

    def run(
        self,
        task: str,
        system_prompt: str = "",
        on_step: Callable[[AgentStep], None] | None = None,
        stop_flag: Callable[[], bool] | None = None,
    ) -> str:
        """Run the agentic loop. Returns the final answer."""
        log = agent_changelog.shared()
        log.begin_task(task)
        answer, status = "", "failed"
        try:
            answer = self._run_steps(task, system_prompt, on_step, stop_flag)
            status = "stopped" if stop_flag and stop_flag() else "done"
        finally:
            log.end_task(answer, status)
        return answer

    def _run_steps(self, task, system_prompt, on_step, stop_flag) -> str:
        tools = get_tool_schemas()
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": task})

        final_answer = ""
        text = ""

        for step in range(1, MAX_STEPS + 1):
            if stop_flag and stop_flag():
                break

            response = self._call_model(messages, tools)
            text = response.get("text", "")
            tool_calls = response.get("tool_calls", [])

            if not tool_calls:
                # No more tool calls — done
                final_answer = text
                agent_step = AgentStep(step, None, {}, None, text)
                if on_step:
                    on_step(agent_step)
                break

            # Execute each tool call
            for tc in tool_calls:
                tool_name = tc.get("name", "")
                tool_args = tc.get("arguments", {})
                if isinstance(tool_args, str):
                    try:
                        tool_args = json.loads(tool_args)
                    except Exception:
                        tool_args = {}

                tool_result = execute_tool(tool_name, tool_args)
                agent_step = AgentStep(step, tool_name, tool_args, tool_result, text)
                if on_step:
                    on_step(agent_step)

                # Add assistant + tool result to messages
                messages.append({"role": "assistant", "content": text or ""})
                messages.append({
                    "role": "tool",
                    "name": tool_name,
                    "content": tool_result,
                })

        return final_answer or text

    def _call_model(self, messages: list[dict], tools: list[dict]) -> dict:
        """Call the model and parse tool calls from the response."""
        if not self._mm.is_loaded():
            return {"text": "[No model loaded]", "tool_calls": []}

        # Build a tool-use prompt since llama-cpp doesn't natively handle
        # OpenAI-style tool call schemas — inject as system context
        tool_desc = _build_tool_desc(tools)
        augmented = list(messages)
        sys_injection = {
            "role": "system",
            "content": (
                "You have access to these tools. To call a tool, respond with "
                "EXACTLY this JSON on its own line: "
                '{"tool": "<name>", "args": {<key>: <value>}}\n\n'
                f"{tool_desc}\n\n"
                "When you have enough information to answer, respond normally "
                "without a tool call."
            ),
        }
        if augmented and augmented[0].get("role") == "system":
            augmented[0] = {
                "role": "system",
                "content": augmented[0]["content"] + "\n\n" + sys_injection["content"],
            }
        else:
            augmented.insert(0, sys_injection)

        # Collect full response
        gen = self._sm.get("generation", {}) if self._sm else {}
        full_text = ""
        try:
            for chunk in self._mm.stream(augmented, gen):
                full_text += chunk
        except Exception as exc:
            return {"text": f"[Model error: {exc}]", "tool_calls": []}

        # Parse tool calls from text
        tool_calls = _extract_tool_calls(full_text)
        return {"text": full_text, "tool_calls": tool_calls}


def _build_tool_desc(tools: list[dict]) -> str:
    lines = ["Available tools:"]
    for t in tools:
        fn = t["function"]
        params = ", ".join(fn["parameters"].get("properties", {}).keys())
        lines.append(f"- {fn['name']}({params}): {fn['description']}")
    return "\n".join(lines)


def _extract_tool_calls(text: str) -> list[dict]:
    """Extract JSON tool calls embedded in model output."""
    calls = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{") and '"tool"' in line:
            try:
                obj = json.loads(line)
                if "tool" in obj:
                    calls.append({
                        "name": obj["tool"],
                        "arguments": obj.get("args", {}),
                    })
            except Exception:
                continue
    return calls


# ── Background QThread wrapper ────────────────────────────────────────────────

try:
    from PySide6.QtCore import QThread, Signal

    class AgentWorker(QThread):
        step_completed = Signal(dict)    # AgentStep.as_dict()
        finished       = Signal(str)     # final answer
        error          = Signal(str)

        def __init__(self, runner: AgentRunner, task: str,
                     system_prompt: str = "", parent=None):
            super().__init__(parent)
            self._runner = runner
            self._task   = task
            self._system = system_prompt
            self._stop   = False

        def run(self):
            try:
                answer = self._runner.run(
                    self._task,
                    system_prompt=self._system,
                    on_step=lambda s: self.step_completed.emit(s.as_dict()),
                    stop_flag=lambda: self._stop,
                )
                self.finished.emit(answer)
            except Exception as exc:
                self.error.emit(str(exc))

        def stop(self):
            self._stop = True

except ImportError:
    pass
