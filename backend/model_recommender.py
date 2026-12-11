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
    description: str        # one-liner for the UI
    min_ram_gb: float       # minimum RAM required


# Model catalog — ordered best → smallest (2026 models)
_CATALOG = [
    {
        "name": "Qwen3 8B",
        "quant": "Q4_K_M",
        "repo_id": "Qwen/Qwen3-8B-GGUF",
        "filename": "qwen3-8b-q4_k_m.gguf",
        "size_gb": 5.0,
        "min_ram_gb": 7.0,
        "quality_tier": "best",
        "base_tps": 28.0,
        "description": "Best overall — fast, smart, latest reasoning capabilities.",
    },
    {
        "name": "Gemma 3 9B",
        "quant": "Q4_K_M",
        "repo_id": "google/gemma-3-9b-it-GGUF",
        "filename": "gemma-3-9b-it-q4_k_m.gguf",
        "size_gb": 5.4,
        "min_ram_gb": 7.5,
        "quality_tier": "best",
        "base_tps": 25.0,
        "description": "Excellent for writing, analysis, and instruction following.",
    },
    {
        "name": "Qwen3 4B",
        "quant": "Q5_K_M",
        "repo_id": "Qwen/Qwen3-4B-GGUF",
        "filename": "qwen3-4b-q5_k_m.gguf",
        "size_gb": 2.9,
        "min_ram_gb": 4.5,
        "quality_tier": "balanced",
        "base_tps": 55.0,
        "description": "Great balance — twice as fast as 8B with solid quality.",
    },
    {
        "name": "Llama 3.2 3B",
        "quant": "Q4_K_M",
        "repo_id": "bartowski/Llama-3.2-3B-Instruct-GGUF",
        "filename": "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "size_gb": 2.0,
        "min_ram_gb": 3.5,
        "quality_tier": "lightweight",
        "base_tps": 70.0,
        "description": "Very fast on CPU. Good for quick questions and tasks.",
    },
    {
        "name": "Qwen3 1.7B",
        "quant": "Q5_K_M",
        "repo_id": "Qwen/Qwen3-1.7B-GGUF",
        "filename": "qwen3-1.7b-q5_k_m.gguf",
        "size_gb": 1.2,
        "min_ram_gb": 2.5,
        "quality_tier": "minimal",
        "base_tps": 110.0,
        "description": "Runs on any PC. Lightweight and surprisingly capable.",
    },
]

_TIER_ORDER = {"best": 0, "balanced": 1, "lightweight": 2, "minimal": 3}


def _build_reason(model: dict, fits_vram: bool, ram_gb: float) -> str:
    tier = model["quality_tier"]
    name = model["name"]
    if tier == "best":
        if fits_vram:
            return f"{name} — highest quality, fully GPU-accelerated on your system"
        return f"{name} — highest quality model that fits your {ram_gb:.0f} GB RAM"
    if tier == "balanced":
        if fits_vram:
            return f"{name} — fast and capable, runs on your GPU"
        return f"{name} — best balance of speed and quality for your RAM"
    if tier == "lightweight":
        return f"{name} — fast CPU inference, great for everyday tasks"
    return f"{name} — works on any PC, even with limited RAM"


def recommend(hw: SystemInfo, top_n: int = 4) -> list[ModelRecommendation]:
    """Return up to top_n models ranked by quality that fit this hardware."""
    ram_gb = (hw.ram_available_mb or hw.ram_total_mb) / 1024
    vram_mb = 0
    if hw.gpus and hw.recommended_gpu_index >= 0:
        gpu = hw.gpus[hw.recommended_gpu_index]
        if not gpu.is_integrated:
            vram_mb = gpu.vram_mb

    results = []
    for model in _CATALOG:
        fits_ram = model["min_ram_gb"] <= ram_gb
        fits_vram = vram_mb > 0 and (model["size_gb"] * 1024) <= vram_mb * 0.85

        if not fits_ram:
            continue

        # GPU-offloaded is ~3-4x faster
        tps = model["base_tps"] * (3.5 if fits_vram else 1.0)

        rec = ModelRecommendation(
            name=f"{model['name']} {model['quant']}",
            repo_id=model["repo_id"],
            filename=model["filename"],
            size_gb=model["size_gb"],
            quality_tier=model["quality_tier"],
            reason=_build_reason(model, fits_vram, ram_gb),
            fits_in_ram=fits_ram,
            fits_in_vram=fits_vram,
            estimated_tps=tps,
            description=model["description"],
            min_ram_gb=model["min_ram_gb"],
        )
        results.append(rec)

    # Always offer the minimal model as a fallback
    if not results:
        m = _CATALOG[-1]
        results.append(ModelRecommendation(
            name=f"{m['name']} {m['quant']}",
            repo_id=m["repo_id"],
            filename=m["filename"],
            size_gb=m["size_gb"],
            quality_tier=m["quality_tier"],
            reason="Lightest available model — works on any PC",
            fits_in_ram=False,
            fits_in_vram=False,
            estimated_tps=m["base_tps"],
            description=m["description"],
            min_ram_gb=m["min_ram_gb"],
        ))

    return results[:top_n]
