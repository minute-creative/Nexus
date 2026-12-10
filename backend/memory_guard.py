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


def estimate_load_mb(model_size_mb: int, n_ctx: int, n_gpu_layers: int = 0) -> float:
    """Rough estimate of RAM needed to load and run this model.

    With mmap enabled (default), model weights are demand-paged so only a fraction
    is resident. KV cache is fully resident because it is written every token.

    Rough formula (conservative):
        kv_cache = 2 * n_ctx * hidden_dim * num_layers * element_size
    We approximate hidden_dim * num_layers from model size:
        A 7B-param model at 4-bit ≈ 4GB → kv_cache ≈ n_ctx * 0.5 KB/layer
    Use 0.25 MB per 1024 context tokens as a simple per-model heuristic.
    """
    kv_cache_mb = (n_ctx / 1024) * 0.25 * max(model_size_mb / 1024, 1)
    if n_gpu_layers == 0:
        # CPU-only: ~30% of model weights stay resident due to mmap + OS page cache
        weights_resident_mb = model_size_mb * 0.3
    else:
        # GPU-offloaded: weights on VRAM, almost nothing on RAM from weights
        weights_resident_mb = model_size_mb * 0.05
    baseline_mb = 400  # process overhead, tokenizer, Python runtime
    return kv_cache_mb + weights_resident_mb + baseline_mb


def check_before_load(model_size_mb: int, n_ctx: int,
                      n_gpu_layers: int = 0) -> dict:
    """Check if loading a model is safe.

    Returns:
        {"safe": bool, "reason": str, "suggestion": str,
         "estimated_mb": float, "available_mb": float}
    """
    available = _available_ram_mb()
    estimated = estimate_load_mb(model_size_mb, n_ctx, n_gpu_layers)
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

    if headroom < 1024:
        if n_ctx > 4096:
            suggestion = f"Try reducing context window from {n_ctx} to 4096 tokens"
        elif model_size_mb > 4000:
            suggestion = "Try a smaller quantization (Q4 instead of Q6) or fewer parameters"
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
