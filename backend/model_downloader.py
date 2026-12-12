import os
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal


def default_models_dir() -> Path:
    return Path.home() / ".nexus" / "models"

FEATURED_MODELS = [
    {
        "name": "Qwen3-8B Q4_K_M (recommended)",
        "repo": "Qwen/Qwen3-8B-GGUF",
        "filename": "Qwen3-8B-Q4_K_M.gguf",
        "size_gb": 5.0,
        "description": "Best daily driver. Fast, smart, native thinking tokens.",
        "source": "huggingface",
    },
    {
        "name": "Qwen3-4B Q5_K_M (fast)",
        "repo": "Qwen/Qwen3-4B-GGUF",
        "filename": "Qwen3-4B-Q5_K_M.gguf",
        "size_gb": 2.9,
        "description": "Fastest option. Great for quick answers.",
        "source": "huggingface",
    },
    {
        "name": "Qwen3-14B Q4_K_M (smart)",
        "repo": "Qwen/Qwen3-14B-GGUF",
        "filename": "Qwen3-14B-Q4_K_M.gguf",
        "size_gb": 9.0,
        "description": "Deeper reasoning. Needs RAM+SSD mode.",
        "source": "huggingface",
    },
    {
        "name": "Gemma-2-9B Q4_K_M",
        "repo": "bartowski/gemma-2-9b-it-GGUF",
        "filename": "gemma-2-9b-it-Q4_K_M.gguf",
        "size_gb": 5.4,
        "description": "Great for creative writing and instruction following.",
        "source": "huggingface",
    },
    {
        "name": "Gemma-2-2B Q4_K_M",
        "repo": "bartowski/gemma-2-2b-it-GGUF",
        "filename": "gemma-2-2b-it-Q4_K_M.gguf",
        "size_gb": 1.7,
        "description": "Compact and capable.",
        "source": "huggingface",
    },
    {
        "name": "Llama-3.2-3B Q4_K_M",
        "repo": "bartowski/Llama-3.2-3B-Instruct-GGUF",
        "filename": "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "size_gb": 2.0,
        "description": "Meta Llama 3.2, very fast on CPU.",
        "source": "huggingface",
    },
    {
        "name": "Mistral-7B Q4_K_M",
        "repo": "TheBloke/Mistral-7B-Instruct-v0.2-GGUF",
        "filename": "mistral-7b-instruct-v0.2.Q4_K_M.gguf",
        "size_gb": 4.4,
        "description": "Reliable all-rounder.",
        "source": "huggingface",
    },
]


def _resolve_url(url: str) -> str:
    """Convert HuggingFace repo paths and short forms to full download URLs."""
    url = url.strip()
    # HuggingFace repo format: "owner/repo/filename.gguf"
    if url.count("/") == 2 and not url.startswith("http"):
        parts = url.split("/")
        return f"https://huggingface.co/{parts[0]}/{parts[1]}/resolve/main/{parts[2]}"
    # HuggingFace blob URL → resolve URL
    if "huggingface.co" in url and "/blob/" in url:
        return url.replace("/blob/", "/resolve/")
    # llama.cpp releases or any direct URL
    return url


class DownloadWorker(QThread):
    progress = Signal(int, str)   # percent, speed_str
    finished = Signal(str)         # local path
    error = Signal(str)

    def __init__(self, url: str, dest_path: str):
        super().__init__()
        self.url = _resolve_url(url)
        self.dest_path = dest_path
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        import httpx
        import time

        dest = Path(self.dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        if dest.exists():
            self.finished.emit(str(dest))
            return

        try:
            start = time.time()
            downloaded = 0
            tmp_path = Path(str(dest) + ".part")

            with httpx.stream("GET", self.url, follow_redirects=True, timeout=30) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length", 0))
                with open(tmp_path, "wb") as f:
                    for chunk in r.iter_bytes(chunk_size=1024 * 1024):
                        if self._stop:
                            tmp_path.unlink(missing_ok=True)
                            self.error.emit("Cancelled")
                            return
                        f.write(chunk)
                        downloaded += len(chunk)
                        elapsed = time.time() - start
                        speed = downloaded / max(elapsed, 0.1)
                        pct = int(downloaded / max(total, 1) * 100) if total else 0
                        mb_done = downloaded / (1024 * 1024)
                        mb_tot = total / (1024 * 1024)
                        parts = [f"{speed / (1024*1024):.1f} MB/s"]
                        if total > 0:
                            parts.insert(0, f"{mb_done:.0f}/{mb_tot:.0f} MB")
                            if speed > 0:
                                rem = int((total - downloaded) / speed)
                                m, s = divmod(rem, 60)
                                parts.append(f"{m}m {s:02d}s left")
                        self.progress.emit(pct, "  ·  ".join(parts))

            tmp_path.rename(dest)
            self.finished.emit(str(dest))
        except Exception as e:
            Path(str(dest) + ".part").unlink(missing_ok=True)
            self.error.emit(str(e))
