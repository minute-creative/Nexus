"""Recommend GGUF models based on hardware capabilities."""
from dataclasses import dataclass
from backend.hardware_detector import SystemInfo


@dataclass
class ModelRecommendation:
    name: str
    repo_id: str
    filename: str
    size_gb: float
    quality_tier: str       # "best", "balanced", "lightweight", "minimal"
    reason: str
    fits_in_ram: bool
    fits_in_vram: bool
    estimated_tps: float    # rough tokens/sec estimate


# Model catalog — ordered best → smallest
_CATALOG = [
    {
        "name": "Llama 3.1 8B Q6_K",
        "repo_id": "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF",
        "filename": "Meta-Llama-3.1-8B-Instruct-Q6_K.gguf",
        "size_gb": 6.6,
        "quality_tier": "best",
        "base_tps": 25.0,
    },
    {
        "name": "Llama 3.1 8B Q4_K_M",
        "repo_id": "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF",
        "filename": "Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf",
        "size_gb": 4.9,
        "quality_tier": "balanced",
        "base_tps": 35.0,
    },
    {
        "name": "Qwen2.5 3B Q5_K_M",
        "repo_id": "bartowski/Qwen2.5-3B-Instruct-GGUF",
        "filename": "Qwen2.5-3B-Instruct-Q5_K_M.gguf",
        "size_gb": 2.3,
        "quality_tier": "lightweight",
        "base_tps": 55.0,
    },
    {
        "name": "Qwen2.5 1.5B Q5_K_M",
        "repo_id": "bartowski/Qwen2.5-1.5B-Instruct-GGUF",
        "filename": "Qwen2.5-1.5B-Instruct-Q5_K_M.gguf",
        "size_gb": 1.1,
        "quality_tier": "minimal",
        "base_tps": 90.0,
    },
]


def _build_reason(model: dict, fits_vram: bool, ram_gb: float, vram_mb: int) -> str:
    tier = model["quality_tier"]
    if tier == "best":
        if fits_vram:
            return "Best quality — runs fully on your GPU"
        return "Best quality your RAM can handle"
    if tier == "balanced":
        if fits_vram:
            return "Great quality, fast on your GPU"
        return "Best balance of quality and speed for your RAM"
    if tier == "lightweight":
        return "Fast and capable — good fit for your RAM"
    return "Lightweight model — works on any PC"


def recommend(hw: SystemInfo, top_n: int = 4) -> list[ModelRecommendation]:
    """Return up to top_n models ranked by quality that fit this hardware."""
    ram_gb = (hw.ram_available_mb or hw.ram_total_mb) / 1024
    vram_mb = 0
    if hw.gpus and hw.recommended_gpu_index >= 0:
        vram_mb = hw.gpus[hw.recommended_gpu_index].vram_mb

    results = []
    for model in _CATALOG:
        # Need 30% headroom above model size for KV cache and OS
        fits_ram = model["size_gb"] * 1.3 <= ram_gb
        fits_vram = vram_mb > 0 and (model["size_gb"] * 1024) <= vram_mb * 0.85

        if not fits_ram:
            continue

        # Speed multiplier: GPU-offloaded is ~3x faster
        tps = model["base_tps"] * (3.0 if fits_vram else 1.0)

        rec = ModelRecommendation(
            name=model["name"],
            repo_id=model["repo_id"],
            filename=model["filename"],
            size_gb=model["size_gb"],
            quality_tier=model["quality_tier"],
            reason=_build_reason(model, fits_vram, ram_gb, vram_mb),
            fits_in_ram=fits_ram,
            fits_in_vram=fits_vram,
            estimated_tps=tps,
        )
        results.append(rec)

    # Fallback: always offer the minimal model even if RAM is very low
    if not results:
        m = _CATALOG[-1]
        results.append(ModelRecommendation(
            name=m["name"], repo_id=m["repo_id"], filename=m["filename"],
            size_gb=m["size_gb"], quality_tier=m["quality_tier"],
            reason="Lightest available model for your system",
            fits_in_ram=False, fits_in_vram=False,
            estimated_tps=m["base_tps"],
        ))

    return results[:top_n]
