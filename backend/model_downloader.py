import os
import threading
from pathlib import Path
from typing import Optional, Callable

from PySide6.QtCore import QThread, Signal

FEATURED_MODELS = [
    {
        "name": "Qwen3-8B Q4_K_M (recommended)",
        "repo": "Qwen/Qwen3-8B-GGUF",
        "filename": "qwen3-8b-q4_k_m.gguf",
        "size_gb": 5.0,
        "description": "Best daily driver. Fast, smart, native thinking tokens.",
    },
    {
        "name": "Qwen3-4B Q5_K_M (fast)",
        "repo": "Qwen/Qwen3-4B-GGUF",
        "filename": "qwen3-4b-q5_k_m.gguf",
        "size_gb": 2.9,
        "description": "Fastest option. Great for quick answers.",
    },
    {
        "name": "Qwen3-14B Q3_K_M (smart)",
        "repo": "Qwen/Qwen3-14B-GGUF",
        "filename": "qwen3-14b-q3_k_m.gguf",
        "size_gb": 6.2,
        "description": "Deeper reasoning. Needs RAM+SSD mode.",
    },
    {
        "name": "Gemma-3-9B Q4_K_M",
        "repo": "google/gemma-3-9b-it-GGUF",
        "filename": "gemma-3-9b-it-q4_k_m.gguf",
        "size_gb": 5.4,
        "description": "Great for creative writing and instruction following.",
    },
    {
        "name": "Gemma-3-4B Q5_K_M",
        "repo": "google/gemma-3-4b-it-GGUF",
        "filename": "gemma-3-4b-it-q5_k_m.gguf",
        "size_gb": 3.1,
        "description": "Compact and capable.",
    },
]


class DownloadWorker(QThread):
    progress = Signal(int, str)   # percent, speed_str
    finished = Signal(str)         # local path
    error = Signal(str)

    def __init__(self, repo: str, filename: str, dest_dir: str):
        super().__init__()
        self.repo = repo
        self.filename = filename
        self.dest_dir = dest_dir
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            from huggingface_hub import hf_hub_download, HfFileSystem
            import time

            dest = Path(self.dest_dir)
            dest.mkdir(parents=True, exist_ok=True)
            out_path = dest / self.filename

            if out_path.exists():
                self.finished.emit(str(out_path))
                return

            # Stream download with progress
            import httpx
            url = f"https://huggingface.co/{self.repo}/resolve/main/{self.filename}"
            start = time.time()
            downloaded = 0

            with httpx.stream("GET", url, follow_redirects=True, timeout=30) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length", 0))
                with open(out_path, "wb") as f:
                    for chunk in r.iter_bytes(chunk_size=1024 * 1024):
                        if self._stop:
                            out_path.unlink(missing_ok=True)
                            self.error.emit("Cancelled")
                            return
                        f.write(chunk)
                        downloaded += len(chunk)
                        elapsed = time.time() - start
                        speed = downloaded / max(elapsed, 0.1)
                        pct = int(downloaded / max(total, 1) * 100) if total else 0
                        speed_str = f"{speed / (1024*1024):.1f} MB/s"
                        self.progress.emit(pct, speed_str)

            self.finished.emit(str(out_path))
        except Exception as e:
            self.error.emit(str(e))
