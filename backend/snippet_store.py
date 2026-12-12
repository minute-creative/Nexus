"""Persistent code snippet storage (~/.nexus/snippets/<id>.json)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path


class SnippetStore:
    def __init__(self, base_dir: Path | str | None = None):
        self.dir = Path(base_dir) if base_dir else Path.home() / ".nexus" / "snippets"
        self.dir.mkdir(parents=True, exist_ok=True)

    def save(self, name: str, language: str, code: str) -> str:
        sid = uuid.uuid4().hex[:12]
        data = {
            "id": sid,
            "name": name.strip() or "Snippet",
            "language": language.strip() or "python",
            "code": code,
            "ts": datetime.now(UTC).isoformat(),
        }
        (self.dir / f"{sid}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        return sid

    def list_all(self) -> list[dict]:
        items: list[dict] = []
        for p in self.dir.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                items.append(
                    {
                        "id": data.get("id", p.stem),
                        "name": data.get("name", p.stem),
                        "language": data.get("language", "python"),
                        "ts": data.get("ts", ""),
                    }
                )
            except Exception:
                continue
        items.sort(key=lambda x: x.get("ts", ""), reverse=True)
        return items

    def load(self, snippet_id: str) -> dict:
        p = self.dir / f"{snippet_id}.json"
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def delete(self, snippet_id: str) -> bool:
        p = self.dir / f"{snippet_id}.json"
        if p.exists():
            p.unlink()
            return True
        return False


_default_store: SnippetStore | None = None


def _store() -> SnippetStore:
    global _default_store
    if _default_store is None:
        _default_store = SnippetStore()
    return _default_store


def save(name: str, language: str, code: str) -> str:
    return _store().save(name, language, code)


def list_all() -> list[dict]:
    return _store().list_all()


def load(snippet_id: str) -> dict:
    return _store().load(snippet_id)


def delete(snippet_id: str) -> bool:
    return _store().delete(snippet_id)
