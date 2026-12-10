"""Lightweight local embedding engine — no external API needed.

Priority:
1. sentence-transformers (all-MiniLM-L6-v2) — 384-dim, ~80 MB
2. TF-IDF bag-of-words fallback — sparse but zero-dependency
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from pathlib import Path
from typing import Optional


# ── Sentence-transformer embeddings ─────────────────────────────────────────

_model = None
_USE_SBERT = None


def _try_load_sbert():
    global _model, _USE_SBERT
    if _USE_SBERT is not None:
        return _USE_SBERT
    try:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer("all-MiniLM-L6-v2")
        _USE_SBERT = True
    except Exception:
        _USE_SBERT = False
    return _USE_SBERT


def embed(text: str) -> list[float]:
    """Return a dense vector for *text*."""
    text = text.strip()
    if not text:
        return []
    if _try_load_sbert():
        return _model.encode(text, convert_to_numpy=True).tolist()
    return _tfidf_embed(text)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(x * x for x in b))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def backend_name() -> str:
    if _try_load_sbert():
        return "sentence-transformers/all-MiniLM-L6-v2"
    return "tfidf-fallback"


# ── TF-IDF fallback (sparse, vocab-free) ────────────────────────────────────

_TFIDF_DIM = 512


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _hash_token(token: str) -> int:
    return int(hashlib.md5(token.encode()).hexdigest(), 16) % _TFIDF_DIM


def _tfidf_embed(text: str) -> list[float]:
    tokens = _tokenize(text)
    if not tokens:
        return [0.0] * _TFIDF_DIM
    counts = Counter(tokens)
    total = len(tokens)
    vec = [0.0] * _TFIDF_DIM
    for token, count in counts.items():
        tf = count / total
        # Simple IDF approximation: longer tokens are rarer
        idf = 1.0 + math.log(1 + len(token))
        vec[_hash_token(token)] += tf * idf
    # L2-normalise
    mag = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / mag for x in vec]
