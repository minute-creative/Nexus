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
from backend.embedding_engine import embed, is_installed
from backend.vector_store import VectorStore


# Raised when chunks are made differently, so files indexed earlier are read again.
_FORMAT = 2

# Below these scores a chunk has nothing to do with the question (tests/eval/search_eval.py).
_MIN_WORDS = 0.3
_MIN_MEANING = 0.2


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

            if doc_id in self._meta and self._meta[doc_id]["hash"] == current_hash \
                    and not self._is_outdated(self._meta[doc_id]):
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
                    rows.append((idx, embed(chunk), {
                        "file_path": str(f),
                        "file_name": f.name,
                        "chunk_text": chunk,
                        "chunk_index": idx,
                        "total_chunks": len(chunks),
                    }))
                # One step: a failure above leaves the earlier version searchable.
                self._store.add_many(doc_id, rows, replace=True)
                self._meta[doc_id] = {
                    "hash": current_hash,
                    "file_path": str(f),
                    "indexed_at": time.time(),
                    "format": _FORMAT,
                    "meaning": bool(rows and rows[0][1]),
                }
                self._save_meta()
                added += 1
            except Exception:
                failed += 1

        if not (stop_flag and stop_flag()):
            self._forget(Path(folder), keep={_doc_id(f) for f in files})
        return {"total": total, "added": added, "skipped": skipped, "failed": failed}

    def remove_file(self, path: Path):
        doc_id = _doc_id(path)
        self._store.remove_document(doc_id)
        self._meta.pop(doc_id, None)
        self._save_meta()

    def remove_folder(self, folder: Path):
        """Take every file under *folder* out of search."""
        self._forget(Path(folder), keep=set())

    def _forget(self, folder: Path, keep: set[str]):
        gone = [doc_id for doc_id, entry in self._meta.items()
                if doc_id not in keep and Path(entry.get("file_path", "")).is_relative_to(folder)]
        for doc_id in gone:
            self._store.remove_document(doc_id)
            del self._meta[doc_id]
        if gone:
            self._save_meta()

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """Return the chunks that fit the question by its words or by its meaning."""
        if not self._store.chunk_count():
            return []
        found: dict[str, dict] = {}
        for hits, least in (
            (self._store.search_words(query, top_k * 2), _MIN_WORDS),
            (self._store.search(embed(query), top_k * 2), _MIN_MEANING),
        ):
            for hit in hits:
                if hit["score"] >= least:
                    score = hit["score"] + found.get(hit["id"], {}).get("score", 0.0)
                    found[hit["id"]] = {**hit, "score": score}
        return sorted(found.values(), key=lambda hit: -hit["score"])[:top_k]

    def stats(self) -> dict:
        return {
            "documents": self._store.document_count(),
            "chunks": self._store.chunk_count(),
            "indexed_files": len(self._meta),
            "outdated_files": sum(map(self._is_outdated, self._meta.values())),
        }

    @staticmethod
    def _is_outdated(entry: dict) -> bool:
        return entry.get("format") != _FORMAT or (is_installed() and not entry.get("meaning"))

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
