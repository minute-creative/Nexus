"""Auto-tune model loading parameters based on hardware + GGUF metadata."""
from dataclasses import dataclass
from backend.hardware_detector import SystemInfo


@dataclass
class TuneResult:
    n_ctx: int = 4096
    n_threads: int = 4
    n_gpu_layers: int = 0
    use_mmap: bool = True
    use_mlock: bool = False
    backend: str = "cpu"
    gpu_name: str = ""
    explanation: list = None

    def __post_init__(self):
        if self.explanation is None:
            self.explanation = []


# Rough per-layer VRAM estimates by quantization (MB per layer for a ~7B model)
_VRAM_PER_LAYER = {
    "Q2_K": 1.5, "Q3_K_S": 2.0, "Q3_K_M": 2.2, "Q3_K_L": 2.5,
    "Q4_0": 2.8, "Q4_K_S": 3.0, "Q4_K_M": 3.2,
    "Q5_0": 3.5, "Q5_K_S": 3.8, "Q5_K_M": 4.0,
    "Q6_K": 4.5, "Q8_0": 6.0, "F16": 10.0, "F32": 20.0,
}

# Scale factor for different model sizes (relative to 7B)
_SIZE_SCALE = {
    "0.5B": 0.07, "1B": 0.14, "1.5B": 0.21, "2B": 0.28, "3B": 0.43,
    "4B": 0.57, "7B": 1.0, "8B": 1.14, "13B": 1.86, "14B": 2.0,
    "27B": 3.86, "32B": 4.57, "70B": 10.0,
}


def _guess_model_params(model_name: str) -> tuple[str, float, int]:
    """From GGUF filename, guess quantization, size scale, and layer count."""
    name = model_name.upper()

    # Detect quantization
    quant = "Q4_K_M"
    for q in sorted(_VRAM_PER_LAYER.keys(), key=len, reverse=True):
        if q.replace("_", "") in name.replace("_", "").replace("-", ""):
            quant = q
            break

    # Detect model size
    scale = 1.0
    n_layers = 32
    for size_key, s in _SIZE_SCALE.items():
        num = size_key.replace("B", "")
        # Match patterns like "7B", "7b", "-7b-", "_7B_"
        import re
        if re.search(rf"[\-_.]?{re.escape(num)}[Bb][\-_.]?", model_name):
            scale = s
            # Estimate layers from model size
            size_num = float(num)
            if size_num <= 1:
                n_layers = 16
            elif size_num <= 3:
                n_layers = 24
            elif size_num <= 8:
                n_layers = 32
            elif size_num <= 14:
                n_layers = 40
            elif size_num <= 32:
                n_layers = 48
            else:
                n_layers = 80
            break

    return quant, scale, n_layers


def auto_tune(hw: SystemInfo, model_name: str = "",
              model_size_mb: int = 0, model_layers: int = 0) -> TuneResult:
    """Calculate optimal inference settings for the given hardware and model."""
    result = TuneResult()
    result.explanation = []

    # ── Threads ───────────────────────────────────────────────────────────
    # Use physical cores, leave 1-2 for the system
    phys = hw.cpu.cores_physical
    result.n_threads = max(2, phys - 1) if phys > 2 else phys
    result.explanation.append(f"Threads: {result.n_threads} (of {phys} physical cores)")

    # ── Context size ─────────────────────────────────────────────────────
    ram_mb = hw.ram_available_mb or hw.ram_total_mb
    if ram_mb >= 32000:
        result.n_ctx = 16384
    elif ram_mb >= 16000:
        result.n_ctx = 8192
    elif ram_mb >= 8000:
        result.n_ctx = 4096
    else:
        result.n_ctx = 2048
    result.explanation.append(f"Context: {result.n_ctx} tokens (RAM: {ram_mb} MB available)")

    # ── mmap ─────────────────────────────────────────────────────────────
    result.use_mmap = True
    if ram_mb < 8000:
        result.use_mlock = False
    else:
        result.use_mlock = False  # mlock can cause issues on some systems

    # ── GPU layers ───────────────────────────────────────────────────────
    if not hw.gpus or hw.recommended_gpu_index < 0:
        result.backend = "cpu"
        result.n_gpu_layers = 0
        result.explanation.append("GPU: none detected, using CPU-only")
        return result

    gpu = hw.gpus[hw.recommended_gpu_index]
    result.gpu_name = gpu.name
    result.backend = hw.recommended_backend

    if gpu.vram_mb <= 0:
        # VRAM unknown (common with integrated GPUs reporting via wmic)
        # Estimate based on GPU type
        if gpu.is_integrated:
            # Integrated GPUs share system RAM; estimate shared VRAM
            estimated_vram = min(ram_mb // 4, 4096)  # up to 1/4 of RAM, max 4GB
            gpu_vram = estimated_vram
            result.explanation.append(
                f"GPU: {gpu.name} (integrated, estimated {estimated_vram} MB shared VRAM)"
            )
        else:
            result.n_gpu_layers = 0
            result.backend = "cpu"
            result.explanation.append(f"GPU: {gpu.name} (VRAM unknown, falling back to CPU)")
            return result
    else:
        gpu_vram = gpu.vram_mb
        result.explanation.append(f"GPU: {gpu.name} ({gpu_vram} MB VRAM)")

    # Calculate how many layers fit
    quant, scale, est_layers = _guess_model_params(model_name)
    if model_layers > 0:
        est_layers = model_layers

    per_layer_mb = _VRAM_PER_LAYER.get(quant, 3.2) * scale

    # Reserve 300MB for KV cache + overhead
    usable_vram = gpu_vram - 300
    if usable_vram <= 0:
        result.n_gpu_layers = 0
        result.explanation.append("Not enough VRAM for GPU offloading")
        return result

    max_layers = int(usable_vram / per_layer_mb)
    result.n_gpu_layers = min(max_layers, est_layers)

    if result.n_gpu_layers >= est_layers:
        result.explanation.append(f"Full GPU offload: {result.n_gpu_layers}/{est_layers} layers")
    elif result.n_gpu_layers > 0:
        result.explanation.append(
            f"Partial GPU offload: {result.n_gpu_layers}/{est_layers} layers "
            f"({per_layer_mb:.1f} MB/layer, {usable_vram:.0f} MB usable)"
        )
    else:
        result.explanation.append("Model too large for GPU, using CPU-only")
        result.backend = "cpu"

    return result


def format_tune_result(r: TuneResult) -> str:
    lines = [
        f"Backend: {r.backend.upper()}" + (f" ({r.gpu_name})" if r.gpu_name else ""),
        f"GPU layers: {r.n_gpu_layers}",
        f"Threads: {r.n_threads}",
        f"Context: {r.n_ctx}",
        f"mmap: {r.use_mmap}",
    ]
    if r.explanation:
        lines.append("")
        lines.extend(r.explanation)
    return "\n".join(lines)
