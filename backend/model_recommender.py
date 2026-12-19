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
    description: str        # one-liner for the UI
    memory_gb: float        # memory used while running


# Each model comes in near-lossless versions only. Measured on Qwen3 1.7B against the
# full version: Q8_0 picks the same next word 98% of the time at 47% less memory, Q6_K
# 95% at 59% less, and Q4_K_M, the usual default elsewhere, 89%.
# Best to smallest. Sizes are the real file sizes. kv_gb is chat memory at 4,096 tokens.
_CATALOG = [
    {
        "name": "Qwen3 14B",
        "repo_id": "Qwen/Qwen3-14B-GGUF",
        "versions": [("Q8_0", "Qwen3-14B-Q8_0.gguf", 15.7), ("Q6_K", "Qwen3-14B-Q6_K.gguf", 12.1)],
        "kv_gb": 0.7,
        "quality_tier": "best",
        "needs_gpu": True,
        "description": "Deepest reasoning. For computers with a large graphics card.",
    },
    {
        "name": "Qwen3 8B",
        "repo_id": "Qwen/Qwen3-8B-GGUF",
        "versions": [("Q8_0", "Qwen3-8B-Q8_0.gguf", 8.7), ("Q6_K", "Qwen3-8B-Q6_K.gguf", 6.7)],
        "kv_gb": 0.6,
        "quality_tier": "best",
        "description": "Best overall for a 16 GB computer.",
    },
    {
        "name": "Gemma 2 9B",
        "repo_id": "bartowski/gemma-2-9b-it-GGUF",
        "versions": [("Q8_0", "gemma-2-9b-it-Q8_0.gguf", 9.8), ("Q6_K", "gemma-2-9b-it-Q6_K.gguf", 7.6)],
        "kv_gb": 0.7,
        "quality_tier": "best",
        "description": "Good for writing and analysis.",
    },
    {
        "name": "Qwen3 4B",
        "repo_id": "Qwen/Qwen3-4B-GGUF",
        "versions": [("Q8_0", "Qwen3-4B-Q8_0.gguf", 4.3), ("Q6_K", "Qwen3-4B-Q6_K.gguf", 3.3)],
        "kv_gb": 0.6,
        "quality_tier": "balanced",
        "description": "Stronger than the 3B. On an 8 GB computer, close other apps first.",
    },
    {
        "name": "Llama 3.2 3B",
        "repo_id": "bartowski/Llama-3.2-3B-Instruct-GGUF",
        "versions": [("Q8_0", "Llama-3.2-3B-Instruct-Q8_0.gguf", 3.4),
                     ("Q6_K", "Llama-3.2-3B-Instruct-Q6_K.gguf", 2.6)],
        "kv_gb": 0.45,
        "quality_tier": "lightweight",
        "description": "Best fit for an 8 GB computer with other apps open.",
    },
    {
        "name": "Qwen3 1.7B",
        "repo_id": "Qwen/Qwen3-1.7B-GGUF",
        "versions": [("Q8_0", "Qwen3-1.7B-Q8_0.gguf", 1.8)],
        "kv_gb": 0.45,
        "quality_tier": "minimal",
        "description": "Smallest and fastest. Can be misled by text inside files.",
    },
]

# A model may use this share of the computer's memory. The rest is for Windows and other apps.
_RAM_SHARE = 0.5
_WORKING_GB = 0.7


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


def all_versions() -> list[dict]:
    """Every catalog download, for lists that do not depend on this computer."""
    return [
        {"name": f"{m['name']} {quant}", "repo": m["repo_id"], "filename": filename, "size_gb": size_gb,
         "description": f"{m['description']} Uses about {memory_needed_gb(size_gb, m['kv_gb']):.1f} GB of memory.",
         "source": "huggingface"}
        for m in _CATALOG for quant, filename, size_gb in m["versions"]
    ]


def memory_needed_gb(size_gb: float, kv_gb: float) -> float:
    return size_gb + kv_gb + _WORKING_GB


def recommend(hw: SystemInfo, top_n: int = 4) -> list[ModelRecommendation]:
    """Return up to top_n models, best first, each in its best version that fits.

    Based on the computer's total memory: what happens to be free during setup
    would give a different answer every time.
    """
    ram_gb = (hw.ram_total_mb or hw.ram_available_mb) * 1024 ** 2 / 1e9
    vram_gb = 0.0
    if hw.gpus and hw.recommended_gpu_index >= 0:
        gpu = hw.gpus[hw.recommended_gpu_index]
        if not gpu.is_integrated:
            vram_gb = gpu.vram_mb * 1024 ** 2 / 1e9 * 0.85

    results = []
    for model in _CATALOG:
        for quant, filename, size_gb in model["versions"]:
            need = memory_needed_gb(size_gb, model["kv_gb"])
            fits_ram, fits_vram = need <= ram_gb * _RAM_SHARE, need <= vram_gb
            if fits_vram or (fits_ram and not model.get("needs_gpu")):
                results.append(_make(model, quant, filename, size_gb, need, fits_ram, fits_vram, ram_gb))
                break
    if not results:
        model = _CATALOG[-1]
        quant, filename, size_gb = model["versions"][-1]
        results.append(_make(model, quant, filename, size_gb, memory_needed_gb(size_gb, model["kv_gb"]),
                             False, False, ram_gb))
    return results[:top_n]


def _make(model, quant, filename, size_gb, need, fits_ram, fits_vram, ram_gb) -> ModelRecommendation:
    return ModelRecommendation(
        name=f"{model['name']} {quant}", repo_id=model["repo_id"], filename=filename,
        size_gb=size_gb, quality_tier=model["quality_tier"],
        reason=_build_reason(model, fits_vram, ram_gb),
        fits_in_ram=fits_ram, fits_in_vram=fits_vram,
        description=model["description"], memory_gb=round(need, 1))
