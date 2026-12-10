"""Simple flat-file vector store with cosine similarity search.

Stores embeddings as JSON on disk — no external dependencies.
Fast enough for personal document collections (<50k chunks).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from backend.embedding_engine import cosine_similarity


class VectorStore:
    """Persist and search document chunk embeddings."""

    def __init__(self, store_dir: Path):
        self._dir = Path(store_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._index_path = self._dir / "index.json"
        self._data: dict[str, dict] = {}  # id → {embedding, metadata}
        self._load()

    # ── Write ────────────────────────────────────────────────────────────────

    def add(self, doc_id: str, chunk_index: int, embedding: list[float],
            metadata: dict) -> str:
        """Store one chunk. Returns the entry id."""
        entry_id = f"{doc_id}_{chunk_index}"
        self._data[entry_id] = {
            "embedding": embedding,
            "metadata": metadata,
            "added_at": time.time(),
        }
        self._save()
        return entry_id

    def remove_document(self, doc_id: str):
        """Remove all chunks belonging to *doc_id*."""
        prefix = f"{doc_id}_"
        to_delete = [k for k in self._data if k.startswith(prefix)]
        for k in to_delete:
            del self._data[k]
        if to_delete:
            self._save()

    def clear(self):
        self._data = {}
        self._save()

    # ── Read ─────────────────────────────────────────────────────────────────

    def search(self, query_embedding: list[float], top_k: int = 5,
               filter_doc_id: str | None = None) -> list[dict]:
        """Return top-k most similar chunks sorted by score desc."""
        results = []
        for entry_id, entry in self._data.items():
            if filter_doc_id and not entry_id.startswith(f"{filter_doc_id}_"):
                continue
            score = cosine_similarity(query_embedding, entry["embedding"])
            results.append({
                "id": entry_id,
                "score": score,
                **entry["metadata"],
            })
        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]

    def has_document(self, doc_id: str) -> bool:
        return any(k.startswith(f"{doc_id}_") for k in self._data)

    def document_count(self) -> int:
        seen: set[str] = set()
        for k in self._data:
            seen.add(k.rsplit("_", 1)[0])
        return len(seen)

    def chunk_count(self) -> int:
        return len(self._data)

    # ── Persistence ──────────────────────────────────────────────────────────

    def _save(self):
        self._index_path.write_text(
            json.dumps(self._data, separators=(",", ":")),
            encoding="utf-8",
        )

    def _load(self):
        if self._index_path.exists():
            try:
                self._data = json.loads(self._index_path.read_text(encoding="utf-8"))
            except Exception:
                self._data = {}
