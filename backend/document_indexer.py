"""Document indexer — walk folders, parse files, embed chunks, store in VectorStore.

Runs in a background QThread so the UI stays responsive.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Callable, Optional

from backend.document_parser import chunk_text, is_indexable, parse_file
from backend.embedding_engine import embed
from backend.vector_store import VectorStore


def _file_hash(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


class DocumentIndexer:
    """Index a folder tree into a VectorStore."""

    def __init__(self, store_dir: Path):
        self._store = VectorStore(store_dir / "vectors")
        self._meta_path = store_dir / "file_meta.json"
        self._meta: dict[str, dict] = {}  # file_path → {hash, indexed_at}
        self._load_meta()

    # ── Public API ───────────────────────────────────────────────────────────

    def index_folder(
        self,
        folder: Path,
        progress_cb: Callable[[int, int, str], None] | None = None,
        stop_flag: Callable[[], bool] | None = None,
    ) -> dict:
        """Index all indexable files under *folder*. Returns stats."""
        files = [f for f in Path(folder).rglob("*") if f.is_file() and is_indexable(f)]
        total = len(files)
        added = skipped = failed = 0

        for i, f in enumerate(files):
            if stop_flag and stop_flag():
                break
            if progress_cb:
                progress_cb(i + 1, total, str(f.name))

            doc_id = _doc_id(f)
            current_hash = _file_hash(f)

            if doc_id in self._meta and self._meta[doc_id]["hash"] == current_hash:
                skipped += 1
                continue

            try:
                text = parse_file(f)
                if not text.strip():
                    skipped += 1
                    continue
                chunks = chunk_text(text)
                rows = []
                for idx, chunk in enumerate(chunks):
                    vec = embed(chunk)
                    if vec:
                        rows.append((idx, vec, {
                            "file_path": str(f),
                            "file_name": f.name,
                            "chunk_text": chunk[:500],
                            "chunk_index": idx,
                            "total_chunks": len(chunks),
                        }))
                # One step: a failure above leaves the earlier version searchable.
                self._store.add_many(doc_id, rows, replace=True)
                self._meta[doc_id] = {
                    "hash": current_hash,
                    "file_path": str(f),
                    "indexed_at": time.time(),
                }
                self._save_meta()
                added += 1
            except Exception:
                failed += 1

        return {"total": total, "added": added, "skipped": skipped, "failed": failed}

    def remove_file(self, path: Path):
        doc_id = _doc_id(path)
        self._store.remove_document(doc_id)
        self._meta.pop(doc_id, None)
        self._save_meta()

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """Semantic search over indexed docs."""
        vec = embed(query)
        if not vec:
            return []
        return self._store.search(vec, top_k=top_k)

    def stats(self) -> dict:
        return {
            "documents": self._store.document_count(),
            "chunks": self._store.chunk_count(),
            "indexed_files": len(self._meta),
        }

    def clear_index(self):
        self._store.clear()
        self._meta = {}
        self._save_meta()

    # ── Persistence ──────────────────────────────────────────────────────────

    def _load_meta(self):
        if self._meta_path.exists():
            try:
                self._meta = json.loads(self._meta_path.read_text(encoding="utf-8"))
            except Exception:
                self._meta = {}

    def _save_meta(self):
        self._meta_path.parent.mkdir(parents=True, exist_ok=True)
        self._meta_path.write_text(
            json.dumps(self._meta, indent=2), encoding="utf-8"
        )


def _doc_id(path: Path) -> str:
    return hashlib.md5(str(path.resolve()).encode()).hexdigest()


# ── Background worker ────────────────────────────────────────────────────────

try:
    from PySide6.QtCore import QThread, Signal

    class IndexWorker(QThread):
        progress   = Signal(int, int, str)   # (current, total, filename)
        finished   = Signal(dict)             # stats
        error      = Signal(str)

        def __init__(self, indexer: DocumentIndexer, folder: Path, parent=None):
            super().__init__(parent)
            self._indexer = indexer
            self._folder  = folder
            self._stop    = False

        def run(self):
            try:
                stats = self._indexer.index_folder(
                    self._folder,
                    progress_cb=self.progress.emit,
                    stop_flag=lambda: self._stop,
                )
                self.finished.emit(stats)
            except Exception as exc:
                self.error.emit(str(exc))

        def stop(self):
            self._stop = True

except ImportError:
    pass
