"""Pre-load memory check and during-inference monitoring to prevent OOM crashes."""
from pathlib import Path


def _available_ram_mb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().available / (1024 * 1024)
    except ImportError:
        pass
    # Fallback: read /proc/meminfo on Linux
    try:
        import re
        with open("/proc/meminfo") as f:
            m = re.search(r"MemAvailable:\s+(\d+)", f.read())
        return int(m.group(1)) / 1024 if m else 0.0
    except Exception:
        return 0.0


_KV_BYTES_PER_VALUE = {1: 2.0, 8: 1.0625}  # F16, Q8_0


def kv_cache_mb(model_path: str, n_ctx: int, type_k: int = 1) -> float:
    """Chat memory size from the GGUF file's own layer and head counts. 0 if unknown."""
    from backend.machine_detector import read_gguf_meta
    try:
        meta = read_gguf_meta(model_path)
        per_token = 2 * meta["block_count"] * meta["kv_width"] * _KV_BYTES_PER_VALUE.get(type_k, 2.0)
        return per_token * n_ctx / (1024 * 1024)
    except Exception:
        return 0.0


def estimate_load_mb(model_size_mb: int, n_ctx: int, n_gpu_layers: int = 0,
                     kv_mb: float = 0.0, shared_gpu: bool = False) -> float:
    """Rough estimate of RAM needed to load and run this model.

    With mmap enabled (default), model weights are demand-paged so only a fraction
    is resident. KV cache is fully resident because it is written every token.

    Pass *kv_mb* from kv_cache_mb() when the model file is known. Without it we
    scale from Qwen3-8B Q4: a 5 GB file needs 144 MB per 1,024 tokens at F16.
    """
    if kv_mb <= 0:
        kv_mb = (n_ctx / 1024) * 144 * max(model_size_mb / 5000, 0.3)
    if n_gpu_layers > 0 and shared_gpu:
        # Measured: Qwen3 1.7B Q8 took 3,345 MB for 1,749 MB of weights and 896 MB of KV.
        return model_size_mb + kv_mb + 700
    if n_gpu_layers == 0:
        # CPU-only: ~30% of model weights stay resident due to mmap + OS page cache
        weights_resident_mb = model_size_mb * 0.3
    else:
        # GPU-offloaded: weights on VRAM, almost nothing on RAM from weights
        weights_resident_mb = model_size_mb * 0.05
        # The KV cache sits with the offloaded layers; some stays in system RAM.
        kv_mb *= 0.25
    baseline_mb = 400  # process overhead, tokenizer, Python runtime
    return kv_mb + weights_resident_mb + baseline_mb


def check_before_load(model_size_mb: int, n_ctx: int,
                      n_gpu_layers: int = 0, kv_mb: float = 0.0, shared_gpu: bool = False) -> dict:
    """Check if loading a model is safe.

    Returns:
        {"safe": bool, "reason": str, "suggestion": str,
         "estimated_mb": float, "available_mb": float}
    """
    available = _available_ram_mb()
    estimated = estimate_load_mb(model_size_mb, n_ctx, n_gpu_layers, kv_mb, shared_gpu)
    headroom = available - estimated

    if available == 0:
        # Cannot determine available RAM — allow load but warn
        return {
            "safe": True,
            "reason": "Could not determine available RAM",
            "suggestion": "",
            "estimated_mb": estimated,
            "available_mb": 0,
        }

    # The shared-GPU figure is measured, so it needs less slack than the rough ones.
    if headroom < (512 if shared_gpu and n_gpu_layers > 0 else 1024):
        if n_ctx > 4096:
            suggestion = f"Try reducing context window from {n_ctx} to 4096 tokens"
        elif model_size_mb > 4000:
            suggestion = "Try a smaller model"
        else:
            suggestion = "Close other applications to free RAM before loading"

        return {
            "safe": False,
            "reason": (
                f"Estimated {estimated:.0f} MB needed but only "
                f"{available:.0f} MB available ({headroom:.0f} MB headroom)"
            ),
            "suggestion": suggestion,
            "estimated_mb": estimated,
            "available_mb": available,
        }

    return {
        "safe": True,
        "reason": "",
        "suggestion": "",
        "estimated_mb": estimated,
        "available_mb": available,
    }


def model_size_mb(model_path: str) -> int:
    """Return file size of model in MB, or 0 if not found."""
    try:
        return Path(model_path).stat().st_size // (1024 * 1024)
    except Exception:
        return 0


def memory_pressure() -> float:
    """Return system RAM usage as a percentage (0–100). 0 if unavailable."""
    try:
        import psutil
        return psutil.virtual_memory().percent
    except ImportError:
        return 0.0


def is_critical() -> bool:
    """Return True if RAM is critically low (>95%). Call during long inference."""
    return memory_pressure() > 95.0
