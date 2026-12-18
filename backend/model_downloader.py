import os
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from backend.model_recommender import all_versions


def default_models_dir() -> Path:
    return Path.home() / ".nexus" / "models"

FEATURED_MODELS = all_versions()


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
