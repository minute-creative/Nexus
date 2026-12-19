"""Optional search by meaning: a 25 MB model run by the same engine as the chat model.

Nothing here goes online. `is_installed` is False until the user downloads the model in
Settings, and document search then works by words alone.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

# all-MiniLM-L6-v2 at 8 bits. Same vectors as the original (cosine 0.9997) for a
# fraction of the memory that sentence-transformers and torch need.
MODEL_URL = ("https://huggingface.co/second-state/All-MiniLM-L6-v2-Embedding-GGUF/"
             "resolve/main/all-MiniLM-L6-v2-Q8_0.gguf")
MODEL_SHA256 = "263215c3cadd6e16740741a7624ab4cbb6c8e777688bd5331ecfbf5681c2f8ed"
MODEL_MB = 25

_model = None
_lock = threading.Lock()


def model_path() -> Path:
    # Outside the models folder, so it is not offered as a chat model.
    return Path.home() / ".nexus" / "search" / "all-MiniLM-L6-v2-Q8_0.gguf"


def is_installed() -> bool:
    return model_path().exists()


def install(download: Path) -> bool:
    """Move a finished download into place if it is the exact file we expect."""
    ok = hashlib.sha256(download.read_bytes()).hexdigest() == MODEL_SHA256
    if ok:
        download.replace(model_path())
    else:
        download.unlink()
    return ok


def remove() -> None:
    global _model
    with _lock:
        if _model is not None:
            _model.close()
            _model = None
        model_path().unlink(missing_ok=True)


def embed(text: str) -> list[float]:
    """Return the normalised vector for *text*, or [] if the model is not installed."""
    global _model
    text = text.strip()
    if not text or not is_installed():
        return []
    with _lock:
        if _model is None:
            import llama_cpp

            _model = llama_cpp.Llama(
                str(model_path()), embedding=True, n_ctx=512, n_batch=512, n_ubatch=512,
                n_gpu_layers=0, offload_kqv=False, op_offload=False,
                pooling_type=llama_cpp.LLAMA_POOLING_TYPE_MEAN, verbose=False,
            )
        return _model.embed(text, normalize=True, truncate=True)
