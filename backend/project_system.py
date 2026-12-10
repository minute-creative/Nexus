"""Project system — group conversations with shared instructions, skills, and file context."""
import json
import uuid
from pathlib import Path
from typing import List, Optional


class Project:
    def __init__(self, data: dict):
        self.id: str = data.get("id", str(uuid.uuid4()))
        self.name: str = data.get("name", "Untitled Project")
        self.instructions: str = data.get("instructions", "")
        self.conversation_ids: List[str] = data.get("conversation_ids", [])
        self.skills: List[dict] = data.get("skills", [])
        self.files: List[str] = data.get("files", [])
        self.connectors: List[dict] = data.get("connectors", [])
        self.plugins: List[dict] = data.get("plugins", [])
        self.icon_color: str = data.get("icon_color", "#2563eb")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "instructions": self.instructions,
            "conversation_ids": self.conversation_ids,
            "skills": self.skills,
            "files": self.files,
            "connectors": self.connectors,
            "plugins": self.plugins,
            "icon_color": self.icon_color,
        }

    def system_prompt(self) -> str:
        parts = []
        if self.instructions:
            parts.append(f"# Project: {self.name}\n\n{self.instructions}")
        for skill in self.skills:
            if skill.get("active", True):
                parts.append(f"\n## Skill: {skill['name']}\n{skill.get('prompt', '')}")
        return "\n\n".join(parts)


class ProjectManager:
    def __init__(self, base_dir: Path):
        self._dir = base_dir / "projects"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._projects: dict[str, Project] = {}
        self._load_all()

    def _load_all(self):
        for p in self._dir.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                proj = Project(data)
                self._projects[proj.id] = proj
            except Exception:
                pass

    def _save(self, proj: Project):
        path = self._dir / f"{proj.id}.json"
        path.write_text(json.dumps(proj.to_dict(), indent=2), encoding="utf-8")

    def list_projects(self) -> List[Project]:
        return list(self._projects.values())

    def get(self, project_id: str) -> Optional[Project]:
        return self._projects.get(project_id)

    def create(self, name: str) -> Project:
        proj = Project({"name": name})
        self._projects[proj.id] = proj
        self._save(proj)
        return proj

    def update(self, proj: Project):
        self._projects[proj.id] = proj
        self._save(proj)

    def delete(self, project_id: str):
        self._projects.pop(project_id, None)
        path = self._dir / f"{project_id}.json"
        if path.exists():
            path.unlink()

    def add_conversation(self, project_id: str, conv_id: str):
        proj = self._projects.get(project_id)
        if proj and conv_id not in proj.conversation_ids:
            proj.conversation_ids.append(conv_id)
            self._save(proj)

    def remove_conversation(self, project_id: str, conv_id: str):
        proj = self._projects.get(project_id)
        if proj and conv_id in proj.conversation_ids:
            proj.conversation_ids.remove(conv_id)
            self._save(proj)

    def project_for_conversation(self, conv_id: str) -> Optional[Project]:
        for proj in self._projects.values():
            if conv_id in proj.conversation_ids:
                return proj
        return None

    def add_skill(self, project_id: str, name: str, prompt: str):
        proj = self._projects.get(project_id)
        if proj:
            proj.skills.append({
                "id": str(uuid.uuid4()),
                "name": name,
                "prompt": prompt,
                "active": True,
            })
            self._save(proj)

    def remove_skill(self, project_id: str, skill_id: str):
        proj = self._projects.get(project_id)
        if proj:
            proj.skills = [s for s in proj.skills if s.get("id") != skill_id]
            self._save(proj)

    def add_connector(self, project_id: str, connector: dict):
        proj = self._projects.get(project_id)
        if proj:
            proj.connectors.append(connector)
            self._save(proj)

    def add_plugin(self, project_id: str, plugin: dict):
        proj = self._projects.get(project_id)
        if proj:
            proj.plugins.append(plugin)
            self._save(proj)

    def add_file(self, project_id: str, path: str):
        proj = self._projects.get(project_id)
        if proj and path not in proj.files:
            proj.files.append(path)
            self._save(proj)

    def remove_file(self, project_id: str, path: str):
        proj = self._projects.get(project_id)
        if proj and path in proj.files:
            proj.files.remove(path)
            self._save(proj)
