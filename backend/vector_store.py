"""Document chunks in SQLite, searched by words and, if they have vectors, by meaning.

Vectors are stored as float32 and searched as one in-memory matrix. A chunk without a
vector is still found by its words.
An index.json from an older version is imported once and kept as a backup.
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

import numpy as np


# Words too common to say what a question is about.
_STOP_WORDS = frozenset(
    "a about all also am an and any are as at be been but by can could did do does for from "
    "get give had has have how i if in into is it its just let like make me my no not of on "
    "one or our please say should show so some tell than that the their them then there "
    "these they this to up us was we were what when where which who why will with would you "
    "your".split())


class VectorStore:
    """Persist and search document chunk embeddings."""

    def __init__(self, store_dir: Path):
        self._dir = Path(store_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._matrix: dict[int, tuple[list[str], list[str], np.ndarray]] | None = None
        # Indexing runs on a worker thread while search runs on another.
        self._db = sqlite3.connect(self._dir / "index.db", check_same_thread=False)
        with self._lock, self._db:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS chunks (id TEXT PRIMARY KEY, doc_id TEXT NOT NULL, "
                "embedding BLOB NOT NULL, metadata TEXT NOT NULL, added_at REAL NOT NULL)")
            self._db.execute("CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id)")
            self._db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(text, tokenize='porter unicode61')")
        self._import_json()
        if self._scalar("SELECT COUNT(*) FROM chunks") and not self._scalar("SELECT COUNT(*) FROM words"):
            with self._lock, self._db:
                self._add_words("1")

    # ── Write ────────────────────────────────────────────────────────────────

    def add(self, doc_id: str, chunk_index: int, embedding: list[float],
            metadata: dict) -> str:
        """Store one chunk. Returns the entry id."""
        self.add_many(doc_id, [(chunk_index, embedding, metadata)])
        return f"{doc_id}_{chunk_index}"

    def add_many(self, doc_id: str, chunks: list[tuple[int, list[float], dict]],
                 replace: bool = False) -> None:
        """Store (chunk_index, embedding, metadata) rows in one transaction.

        With *replace*, the document's earlier chunks are removed in the same step.
        """
        now = time.time()
        rows = [(f"{doc_id}_{i}", doc_id, np.asarray(vec, dtype=np.float32).tobytes(),
                 json.dumps(meta), now) for i, vec, meta in chunks]
        with self._lock:
            with self._db:
                if replace:
                    self._delete("doc_id=?", (doc_id,))
                for row in rows:
                    self._delete("id=?", row[:1])
                    self._db.execute("INSERT INTO chunks VALUES (?, ?, ?, ?, ?)", row)
                    self._add_words("id=?", row[:1])
            self._matrix = None

    def remove_document(self, doc_id: str):
        """Remove all chunks belonging to *doc_id*."""
        with self._lock:
            with self._db:
                self._delete("doc_id=?", (doc_id,))
            self._matrix = None

    def clear(self):
        with self._lock:
            with self._db:
                self._db.execute("DELETE FROM chunks")
                self._db.execute("DELETE FROM words")
            self._matrix = None

    def close(self):
        with self._lock:
            self._db.close()

    # ── Read ─────────────────────────────────────────────────────────────────

    def search(self, query_embedding: list[float], top_k: int = 5,
               filter_doc_id: str | None = None) -> list[dict]:
        """Return top-k most similar chunks sorted by score desc."""
        query = np.asarray(query_embedding, dtype=np.float32)
        norm = float(np.linalg.norm(query))
        if not norm:
            return []
        with self._lock:
            # Chunks made by a different embedding model have another length and are skipped.
            ids, docs, matrix = self._load_matrix().get(query.size, ([], [], None))
            if matrix is None:
                return []
            scores = matrix @ (query / norm)
            if filter_doc_id:
                scores = np.where(np.array(docs) == filter_doc_id, scores, -np.inf)
            order = np.argsort(-scores, kind="stable")[:top_k]
            results = []
            for i in order:
                if not np.isfinite(scores[i]):
                    break
                meta = self._db.execute("SELECT metadata FROM chunks WHERE id=?", (ids[i],)).fetchone()
                results.append({"id": ids[i], "score": float(scores[i]), **json.loads(meta[0])})
        return results

    def search_words(self, query: str, top_k: int = 5) -> list[dict]:
        """Return the chunks holding the largest share of the question's words.

        A rare word counts for more than a common one. The score is 1 when a chunk has
        every word. Word endings are ignored, so "invoices" finds "invoice".
        """
        terms = set(re.findall(r"\w+", query.lower())) - _STOP_WORDS
        with self._lock:
            count = self.chunk_count()
            if not count:
                return []
            scores: dict[int, float] = {}
            total = 0.0
            for term in terms:
                found = self._db.execute(
                    "SELECT rowid FROM words WHERE words MATCH ?", (f'"{term}"',)).fetchall()
                weight = math.log(1 + count / (1 + len(found)))
                total += weight
                for (row,) in found:
                    scores[row] = scores.get(row, 0.0) + weight
            results = []
            for row in sorted(scores, key=scores.get, reverse=True)[:top_k]:
                cid, meta = self._db.execute("SELECT id, metadata FROM chunks WHERE rowid=?", (row,)).fetchone()
                results.append({"id": cid, "score": scores[row] / total, **json.loads(meta)})
        return results

    def has_document(self, doc_id: str) -> bool:
        return self._scalar("SELECT EXISTS(SELECT 1 FROM chunks WHERE doc_id=?)", (doc_id,)) == 1

    def document_count(self) -> int:
        return self._scalar("SELECT COUNT(DISTINCT doc_id) FROM chunks")

    def chunk_count(self) -> int:
        return self._scalar("SELECT COUNT(*) FROM chunks")

    # ── Internals ────────────────────────────────────────────────────────────

    def _delete(self, where: str, args: tuple) -> None:
        self._db.execute(f"DELETE FROM words WHERE rowid IN (SELECT rowid FROM chunks WHERE {where})", args)
        self._db.execute(f"DELETE FROM chunks WHERE {where}", args)

    def _add_words(self, where: str, args: tuple = ()) -> None:
        self._db.execute(
            "INSERT INTO words(rowid, text) SELECT rowid, coalesce(json_extract(metadata, '$.file_name'), '') || ' ' || "
            f"coalesce(json_extract(metadata, '$.chunk_text'), '') FROM chunks WHERE {where}", args)

    def _scalar(self, sql: str, args: tuple = ()) -> int:
        with self._lock:
            return self._db.execute(sql, args).fetchone()[0]

    def _load_matrix(self) -> dict[int, tuple[list[str], list[str], np.ndarray]]:
        if self._matrix is None:
            groups: dict[int, tuple[list, list, list]] = {}
            for cid, doc, blob in self._db.execute("SELECT id, doc_id, embedding FROM chunks ORDER BY rowid"):
                vec = np.frombuffer(blob, dtype=np.float32)
                if not vec.size:
                    continue
                norm = float(np.linalg.norm(vec))
                ids, docs, vecs = groups.setdefault(vec.size, ([], [], []))
                ids.append(cid)
                docs.append(doc)
                vecs.append(vec / norm if norm else vec)
            self._matrix = {size: (ids, docs, np.vstack(vecs)) for size, (ids, docs, vecs) in groups.items()}
        return self._matrix

    def _import_json(self):
        old = self._dir / "index.json"
        if not old.exists():
            return
        try:
            data = json.loads(old.read_text(encoding="utf-8"))
            rows = [(k, k.rsplit("_", 1)[0], np.asarray(e["embedding"], dtype=np.float32).tobytes(),
                     json.dumps(e["metadata"]), e.get("added_at", 0.0)) for k, e in data.items()]
        except Exception:
            return  # Unreadable: leave the file alone, re-indexing rebuilds the store.
        with self._lock, self._db:
            self._db.executemany("INSERT OR IGNORE INTO chunks VALUES (?, ?, ?, ?, ?)", rows)
        os.replace(old, self._dir / "index.json.bak")
