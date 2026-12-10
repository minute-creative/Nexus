"""Automation / Workflow system — named multi-step task templates.

A workflow is a saved YAML/JSON config with:
  - name, description, icon
  - steps: list of {tool, args_template} or {prompt} items
  - trigger: manual | schedule | on_clipboard | on_startup
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class WorkflowStep:
    kind: str         # "tool" | "prompt"
    tool: str = ""
    args_template: dict = field(default_factory=dict)
    prompt: str = ""


@dataclass
class Workflow:
    id: str
    name: str
    description: str = ""
    icon: str = "⚙️"
    steps: list[WorkflowStep] = field(default_factory=list)
    trigger: str = "manual"   # manual | schedule | on_clipboard | on_startup
    schedule: str = ""        # cron-ish for future scheduler integration
    enabled: bool = True
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "steps": [
                {
                    "kind": s.kind,
                    "tool": s.tool,
                    "args_template": s.args_template,
                    "prompt": s.prompt,
                }
                for s in self.steps
            ],
            "trigger": self.trigger,
            "schedule": self.schedule,
            "enabled": self.enabled,
            "created_at": self.created_at,
        }

    @staticmethod
    def from_dict(d: dict) -> "Workflow":
        steps = [
            WorkflowStep(
                kind=s.get("kind", "tool"),
                tool=s.get("tool", ""),
                args_template=s.get("args_template", {}),
                prompt=s.get("prompt", ""),
            )
            for s in d.get("steps", [])
        ]
        return Workflow(
            id=d["id"],
            name=d.get("name", ""),
            description=d.get("description", ""),
            icon=d.get("icon", "⚙️"),
            steps=steps,
            trigger=d.get("trigger", "manual"),
            schedule=d.get("schedule", ""),
            enabled=d.get("enabled", True),
            created_at=d.get("created_at", time.time()),
        )


BUILT_IN_WORKFLOWS: list[dict] = [
    {
        "id": "summarize_folder",
        "name": "Summarize a folder",
        "description": "List files in a folder and ask the model to summarise what's there.",
        "icon": "📂",
        "steps": [
            {"kind": "tool", "tool": "list_directory", "args_template": {"path": "{{folder}}"}},
            {"kind": "prompt", "prompt": "Here's what's in the folder. Give me a brief summary."},
        ],
        "trigger": "manual",
    },
    {
        "id": "search_and_summarize",
        "name": "Research a topic",
        "description": "Search the web for a topic and summarise the results.",
        "icon": "🔍",
        "steps": [
            {"kind": "tool", "tool": "web_search", "args_template": {"query": "{{topic}}"}},
            {"kind": "prompt", "prompt": "Summarise the search results above in 3 bullet points."},
        ],
        "trigger": "manual",
    },
]


class AutomationManager:
    def __init__(self, nexus_dir: Path | None = None):
        self._dir = (nexus_dir or (Path.home() / ".nexus")) / "workflows"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._workflows: dict[str, Workflow] = {}
        self._load()
        self._ensure_built_ins()

    # ── CRUD ─────────────────────────────────────────────────────────────────

    def all_workflows(self) -> list[Workflow]:
        return sorted(self._workflows.values(), key=lambda w: w.name)

    def get(self, wf_id: str) -> Workflow | None:
        return self._workflows.get(wf_id)

    def save(self, wf: Workflow):
        self._workflows[wf.id] = wf
        self._persist(wf)

    def delete(self, wf_id: str) -> bool:
        if wf_id not in self._workflows:
            return False
        self._workflows.pop(wf_id)
        path = self._dir / f"{wf_id}.json"
        if path.exists():
            path.unlink()
        return True

    # ── Execution ─────────────────────────────────────────────────────────────

    def execute(self, wf_id: str, variables: dict | None = None,
                agent_runner=None) -> list[str]:
        """Execute a workflow. Returns list of step outputs."""
        wf = self._workflows.get(wf_id)
        if not wf:
            return [f"Workflow not found: {wf_id}"]
        from backend.tool_executor import execute_tool
        outputs = []
        vars_ = variables or {}
        for step in wf.steps:
            if step.kind == "tool":
                args = {
                    k: v.replace("{{" + k + "}}", vars_.get(k, str(v)))
                       if isinstance(v, str) else v
                    for k, v in step.args_template.items()
                }
                # Substitute all variables
                resolved = {}
                for k, v in step.args_template.items():
                    if isinstance(v, str):
                        s = v
                        for var, val in vars_.items():
                            s = s.replace("{{" + var + "}}", str(val))
                        resolved[k] = s
                    else:
                        resolved[k] = v
                result = execute_tool(step.tool, resolved)
                outputs.append(result)
            elif step.kind == "prompt" and agent_runner:
                context = "\n".join(outputs)
                answer = agent_runner.run(step.prompt + "\n\nContext:\n" + context)
                outputs.append(answer)
        return outputs

    # ── Persistence ──────────────────────────────────────────────────────────

    def _load(self):
        for path in self._dir.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                wf = Workflow.from_dict(data)
                self._workflows[wf.id] = wf
            except Exception:
                continue

    def _persist(self, wf: Workflow):
        path = self._dir / f"{wf.id}.json"
        path.write_text(json.dumps(wf.to_dict(), indent=2), encoding="utf-8")

    def _ensure_built_ins(self):
        for d in BUILT_IN_WORKFLOWS:
            if d["id"] not in self._workflows:
                self._workflows[d["id"]] = Workflow.from_dict(d)
