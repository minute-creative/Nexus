"""Persistent artifact storage (~/.nexus/artifacts/<id>.json)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path


class ArtifactStore:
    def __init__(self, base_dir: Path | str | None = None):
        self.dir = Path(base_dir) if base_dir else Path.home() / ".nexus" / "artifacts"
        self.dir.mkdir(parents=True, exist_ok=True)

    def save(self, title: str, artifact_type: str, content: str) -> str:
        aid = uuid.uuid4().hex[:12]
        data = {
            "id": aid,
            "title": title.strip() or f"{artifact_type.capitalize()} Artifact",
            "type": artifact_type.strip() or "markdown",
            "content": content,
            "ts": datetime.now(UTC).isoformat(),
        }
        (self.dir / f"{aid}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        return aid

    def list_all(self) -> list[dict]:
        items: list[dict] = []
        for p in self.dir.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                items.append(
                    {
                        "id": data.get("id", p.stem),
                        "title": data.get("title", p.stem),
                        "type": data.get("type", "markdown"),
                        "ts": data.get("ts", ""),
                    }
                )
            except Exception:
                continue
        items.sort(key=lambda x: x.get("ts", ""), reverse=True)
        return items

    def load(self, artifact_id: str) -> dict:
        p = self.dir / f"{artifact_id}.json"
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def delete(self, artifact_id: str) -> bool:
        p = self.dir / f"{artifact_id}.json"
        if p.exists():
            p.unlink()
            return True
        return False


_default_store: ArtifactStore | None = None


def _store() -> ArtifactStore:
    global _default_store
    if _default_store is None:
        _default_store = ArtifactStore()
    return _default_store


def save(title: str, artifact_type: str, content: str) -> str:
    return _store().save(title, artifact_type, content)


def list_all() -> list[dict]:
    return _store().list_all()


def load(artifact_id: str) -> dict:
    return _store().load(artifact_id)


def delete(artifact_id: str) -> bool:
    return _store().delete(artifact_id)
