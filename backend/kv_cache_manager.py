"""KV cache file validation and repair."""

from __future__ import annotations

import os
from pathlib import Path


_KV_DIR = Path.home() / ".nexus" / "cache"
_MAGIC = b"ggufkv"   # expected prefix for valid cache files (placeholder)
_MIN_SIZE = 32        # a valid cache file must be larger than this


def cache_dir() -> Path:
    _KV_DIR.mkdir(parents=True, exist_ok=True)
    return _KV_DIR


def kv_path(conv_id: str, branch: str = "main") -> Path:
    return cache_dir() / f"{conv_id}_{branch}.kvcache"


def is_valid(path: Path) -> bool:
    """Heuristic validity check: file exists, non-empty, not zero-padded."""
    try:
        if not path.exists():
            return False
        size = path.stat().st_size
        if size < _MIN_SIZE:
            return False
        # Check for zero-filled (truncated write) or obviously corrupt file
        with open(path, "rb") as f:
            header = f.read(64)
        if header == b"\x00" * len(header):
            return False
        return True
    except OSError:
        return False


def repair_or_delete(path: Path) -> bool:
    """Delete an invalid cache file. Returns True if deleted."""
    if not is_valid(path):
        try:
            path.unlink(missing_ok=True)
            return True
        except OSError:
            pass
    return False


def scan_and_repair() -> list[str]:
    """Scan all cache files, delete corrupted ones. Returns list of deleted paths."""
    deleted = []
    for f in cache_dir().glob("*.kvcache"):
        if repair_or_delete(f):
            deleted.append(str(f))
    return deleted


def clear_all() -> int:
    """Delete all KV cache files. Returns count deleted."""
    count = 0
    for f in cache_dir().glob("*.kvcache"):
        try:
            f.unlink()
            count += 1
        except OSError:
            pass
    return count


def cache_size_mb() -> float:
    total = sum(f.stat().st_size for f in cache_dir().glob("*.kvcache") if f.exists())
    return round(total / (1024 * 1024), 1)
