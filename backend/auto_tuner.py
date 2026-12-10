"""Auto-tune model loading parameters using actual GGUF metadata + hardware info."""
import os
from dataclasses import dataclass, field
from backend.hardware_detector import SystemInfo


@dataclass
class TuneResult:
    n_ctx: int = 4096
    n_threads: int = 4
    n_threads_batch: int = 0
    n_batch: int = 512
    n_gpu_layers: int = 0
    use_mmap: bool = True
    use_mlock: bool = False
    flash_attn: bool = False
    backend: str = "cpu"
    gpu_name: str = ""
    explanation: list = None

    def __post_init__(self):
        if self.explanation is None:
            self.explanation = []


def _read_gguf_info(path: str) -> dict:
    """Read actual GGUF metadata for accurate tuning."""
    from backend.machine_detector import read_gguf_meta
    meta = read_gguf_meta(path)
    file_size_mb = 0
    try:
        file_size_mb = os.path.getsize(path) // (1024 * 1024)
    except OSError:
        pass
    meta["file_size_mb"] = file_size_mb
    return meta


def _estimate_layer_vram_mb(file_size_mb: int, block_count: int, embedding_dim: int) -> float:
    """Estimate VRAM per layer from actual model data, not filename guessing."""
    if block_count <= 0:
        return 0
    # Each layer's weight size ≈ file_size / (block_count + 2)
    # The +2 accounts for embedding and output layers
    return file_size_mb / (block_count + 2)


def _snap_ctx(n: int) -> int:
    for snap in [2048, 4096, 8192, 16384, 32768, 65536, 131072]:
        if n <= snap:
            return snap
    return 131072


def auto_tune(hw: SystemInfo, model_name: str = "",
              model_path: str = "") -> TuneResult:
    """Calculate optimal inference settings from hardware + GGUF metadata."""
    result = TuneResult()
    result.explanation = []

    # ── Read actual GGUF metadata if path is available ────────────────────
    block_count = 32
    embedding_dim = 4096
    model_ctx_limit = 8192
    file_size_mb = 0

    if model_path and os.path.isfile(model_path):
        try:
            meta = _read_gguf_info(model_path)
            block_count = meta.get("block_count", 32)
            embedding_dim = meta.get("embedding_length", 4096)
            model_ctx_limit = meta.get("context_length", 8192)
            file_size_mb = meta.get("file_size_mb", 0)
            arch = meta.get("architecture", "unknown")
            result.explanation.append(
                f"Model: {arch}, {block_count} layers, {embedding_dim}d, "
                f"{file_size_mb} MB, max ctx {model_ctx_limit}"
            )
        except Exception:
            result.explanation.append("Could not read GGUF metadata, using estimates")

    # ── Threads ───────────────────────────────────────────────────────────
    # On hybrid CPUs (Intel 12th+): use P-cores only for inference
    # P-cores are much faster for GEMM operations
    if hw.cpu.is_hybrid and hw.cpu.p_cores > 0:
        result.n_threads = max(2, hw.cpu.p_cores)
        result.n_threads_batch = max(result.n_threads, hw.cpu.p_cores + hw.cpu.e_cores)
        result.explanation.append(
            f"Threads: {result.n_threads} gen / {result.n_threads_batch} batch "
            f"(P-cores only for gen, all cores for prompt eval, "
            f"{hw.cpu.p_cores}P + {hw.cpu.e_cores}E hybrid CPU)"
        )
    else:
        phys = hw.cpu.cores_physical
        result.n_threads = max(2, phys - 1) if phys > 1 else max(1, phys)
        result.n_threads_batch = max(result.n_threads, phys)
        result.explanation.append(
            f"Threads: {result.n_threads} gen / {result.n_threads_batch} batch "
            f"(of {phys} physical cores)"
        )

    # ── Batch size ────────────────────────────────────────────────────────
    # Larger batch = faster prompt processing, but uses more memory
    ram_mb = hw.ram_available_mb or hw.ram_total_mb
    if ram_mb >= 32000:
        result.n_batch = 2048
    elif ram_mb >= 16000:
        result.n_batch = 1024
    elif ram_mb >= 8000:
        result.n_batch = 512
    else:
        result.n_batch = 256
    result.explanation.append(f"Batch size: {result.n_batch}")

    # ── Context size ─────────────────────────────────────────────────────
    # Balance between model's max context and available RAM
    # KV cache memory ≈ 2 * n_layers * d_model * n_ctx * 2 bytes (FP16)
    kv_per_token_mb = (2 * block_count * embedding_dim * 2) / (1024 * 1024)

    # Reserve RAM for model weights + system (keep 2GB free)
    ram_for_ctx = max(0, ram_mb - file_size_mb - 2048)
    max_ctx_by_ram = int(ram_for_ctx / max(kv_per_token_mb, 0.001)) if kv_per_token_mb > 0 else 8192

    # Don't exceed model's trained context limit or RAM budget
    target_ctx = min(model_ctx_limit, max(2048, max_ctx_by_ram))
    snapped = _snap_ctx(target_ctx)
    # Don't snap above what RAM actually allows
    if snapped > max_ctx_by_ram and target_ctx < snapped:
        snapped = _snap_ctx(target_ctx >> 1) if target_ctx > 2048 else 2048
    result.n_ctx = max(2048, snapped)
    result.explanation.append(
        f"Context: {result.n_ctx} tokens "
        f"(model max: {model_ctx_limit}, RAM allows: ~{max_ctx_by_ram})"
    )

    # ── mmap / flash attention ──────────────────────────────────────────
    result.use_mmap = True
    result.use_mlock = False
    result.flash_attn = bool(hw.gpus and hw.recommended_gpu_index >= 0)

    # ── GPU layers ───────────────────────────────────────────────────────
    if not hw.gpus or hw.recommended_gpu_index < 0:
        result.backend = "cpu"
        result.n_gpu_layers = 0
        result.explanation.append("GPU: none detected, CPU-only inference")
        return result

    gpu = hw.gpus[hw.recommended_gpu_index]
    result.gpu_name = gpu.name
    result.backend = hw.recommended_backend

    gpu_vram = gpu.vram_mb
    if gpu_vram <= 0:
        result.backend = "cpu"
        result.n_gpu_layers = 0
        result.explanation.append(f"GPU: {gpu.name} (VRAM unknown, using CPU)")
        return result

    result.explanation.append(f"GPU: {gpu.name} ({gpu_vram} MB VRAM)")

    if file_size_mb <= 0:
        # No model loaded yet — estimate a reasonable default
        result.n_gpu_layers = 0
        result.explanation.append("No model loaded, GPU layers will be set on model load")
        return result

    # Calculate per-layer VRAM from actual file size
    layer_mb = _estimate_layer_vram_mb(file_size_mb, block_count, embedding_dim)

    # Reserve VRAM for KV cache + activations + overhead
    # KV cache on GPU ≈ same formula but scaled by layers on GPU
    kv_reserve_mb = min(500, gpu_vram * 0.15)  # 15% or 500MB max
    overhead_mb = 200  # driver + allocator overhead
    usable_vram = gpu_vram - kv_reserve_mb - overhead_mb

    if usable_vram <= 0 or layer_mb <= 0:
        result.n_gpu_layers = 0
        result.explanation.append("Not enough VRAM for GPU offloading")
        result.backend = "cpu"
        return result

    max_layers = int(usable_vram / layer_mb)
    result.n_gpu_layers = min(max_layers, block_count)

    if result.n_gpu_layers >= block_count:
        result.explanation.append(
            f"Full GPU offload: all {block_count} layers "
            f"({layer_mb:.1f} MB/layer, {usable_vram:.0f} MB usable)"
        )
    elif result.n_gpu_layers > 0:
        pct = int(result.n_gpu_layers * 100 / block_count)
        result.explanation.append(
            f"Partial GPU offload: {result.n_gpu_layers}/{block_count} layers ({pct}%) "
            f"({layer_mb:.1f} MB/layer, {usable_vram:.0f} MB usable)"
        )
    else:
        result.explanation.append("Model too large for GPU, using CPU-only")
        result.backend = "cpu"

    return result


def format_tune_result(r: TuneResult) -> str:
    lines = [
        f"Backend: {r.backend.upper()}" + (f" ({r.gpu_name})" if r.gpu_name else ""),
        f"GPU layers: {r.n_gpu_layers}",
        f"Flash attention: {r.flash_attn}",
        f"Threads: {r.n_threads} gen / {r.n_threads_batch} batch",
        f"Batch size: {r.n_batch}",
        f"Context: {r.n_ctx}",
        f"mmap: {r.use_mmap}",
    ]
    if r.explanation:
        lines.append("")
        lines.extend(r.explanation)
    return "\n".join(lines)
