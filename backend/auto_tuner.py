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
    # KV cache precision: 1=F16 (full), 8=Q8_0 (~50% VRAM)
    type_k: int = 1
    type_v: int = 1
    backend: str = "cpu"
    gpu_name: str = ""
    # The GPU uses the computer's own RAM, so weights on it still count against RAM.
    shared_gpu: bool = False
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


def _get_free_vram_mb(total_vram_mb: int, gpu_index: int = 0) -> int:
    """Query live free VRAM from nvidia-smi; fall back to 85% of total."""
    try:
        import subprocess
        result = subprocess.run(
            ["nvidia-smi", f"--id={gpu_index}",
             "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            free = int(result.stdout.strip().splitlines()[0].strip())
            return free
    except Exception:
        pass
    return int(total_vram_mb * 0.85)


def _estimate_layer_vram_mb(file_size_mb: int, block_count: int, embedding_dim: int) -> float:
    """Estimate VRAM per layer from actual model data, not filename guessing."""
    if block_count <= 0:
        return 0
    # Each layer's weight size ≈ file_size / (block_count + 2)
    # The +2 accounts for embedding and output layers
    return file_size_mb / (block_count + 2)


def _fit_ctx(limit: int) -> int:
    """Largest context size within *limit*.

    8,192 is the automatic maximum: more costs memory in every chat, and longer
    chats are summarized. A bigger size can still be set by hand.
    """
    return next((n for n in (8192, 6144, 4096, 3072) if n <= limit), 2048)


def auto_tune(hw: SystemInfo, model_name: str = "",
              model_path: str = "") -> TuneResult:
    """Calculate optimal inference settings from hardware + GGUF metadata."""
    result = TuneResult()
    result.explanation = []

    # ── Read actual GGUF metadata if path is available ────────────────────
    block_count = 32
    embedding_dim = 4096
    kv_width = 0
    model_ctx_limit = 8192
    file_size_mb = 0

    if model_path and os.path.isfile(model_path):
        try:
            meta = _read_gguf_info(model_path)
            block_count = meta.get("block_count", 32)
            embedding_dim = meta.get("embedding_length", 4096)
            kv_width = meta.get("kv_width", 0)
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
    # KV cache memory = 2 * n_layers * kv_width * n_ctx * 2 bytes (FP16)
    # Most models share key and value heads, so the width is smaller than d_model.
    kv_width = kv_width or embedding_dim
    kv_per_token_mb = (2 * block_count * kv_width * 2) / (1024 * 1024)

    # Reserve RAM for model weights + system (keep 2GB free)
    ram_for_ctx = max(0, ram_mb - file_size_mb - 2048)
    max_ctx_by_ram = int(ram_for_ctx / max(kv_per_token_mb, 0.001)) if kv_per_token_mb > 0 else 8192

    result.n_ctx = _fit_ctx(min(model_ctx_limit, max_ctx_by_ram))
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

    gpu_vram_total = gpu.vram_mb
    if gpu_vram_total <= 0:
        result.backend = "cpu"
        result.n_gpu_layers = 0
        result.explanation.append(f"GPU: {gpu.name} (VRAM unknown, using CPU)")
        return result

    # Budget for GPU allocations (weights + KV + compute buffers).
    result.shared_gpu = bool(gpu.is_integrated)
    if gpu.is_integrated:
        # Unified memory: the GPU's "VRAM" is a slice of the SAME system RAM, not a
        # separate pool (Apple Silicon, AMD APUs, Intel iGPU/Arc integrated).
        # Budgeting against the nominal slice while the context path separately
        # budgets against system RAM double-counts the same bytes and can
        # over-commit the shared pool -> allocation failure or swapping. Budget
        # against ACTUAL free system RAM (one pool), capped by the nominal slice
        # the driver exposes. Hold back the same 2 GB reserve the context path uses.
        shared_reserve = 2048
        shared_free = max(0, ram_mb - shared_reserve)
        gpu_vram = min(gpu_vram_total, shared_free)
        result.explanation.append(
            f"GPU: {gpu.name} INTEGRATED (unified memory) — budget {gpu_vram} MB "
            f"= min({gpu_vram_total} MB slice, {shared_free} MB free RAM after "
            f"{shared_reserve} MB reserve); shares one pool with the CPU, "
            f"not a separate VRAM pool"
        )
    else:
        # Discrete GPU: VRAM is its own pool. Use live free VRAM so other running
        # apps reduce our budget correctly.
        gpu_vram = _get_free_vram_mb(gpu_vram_total, hw.recommended_gpu_index)
        result.explanation.append(
            f"GPU: {gpu.name} ({gpu_vram} MB free / {gpu_vram_total} MB total VRAM)"
        )

    if file_size_mb <= 0:
        # No model loaded yet — estimate a reasonable default
        result.n_gpu_layers = 0
        result.explanation.append("No model loaded, GPU layers will be set on model load")
        return result

    # Calculate per-layer VRAM from actual file size
    layer_mb = _estimate_layer_vram_mb(file_size_mb, block_count, embedding_dim)

    # Driver + allocator overhead (constant regardless of model)
    overhead_mb = 150

    # KV cache VRAM: at F16 precision = 2 * layers * kv_width * n_ctx * 2 bytes
    # At Q8: half that. We reserve for the target context length.
    kv_f16_mb = (2 * block_count * kv_width * result.n_ctx * 2) / (1024 * 1024)
    kv_q8_mb  = kv_f16_mb * 0.50

    usable_f16 = gpu_vram - overhead_mb - kv_f16_mb
    usable_q8  = gpu_vram - overhead_mb - kv_q8_mb

    if layer_mb <= 0:
        result.n_gpu_layers = 0
        result.explanation.append("Not enough VRAM for GPU offloading")
        result.backend = "cpu"
        return result

    layers_f16 = int(max(0, usable_f16) / layer_mb) if usable_f16 > 0 else 0
    layers_q8  = int(max(0, usable_q8)  / layer_mb) if usable_q8  > 0 else 0

    # Choose the precision that maximises layers on GPU
    # Q4 is never used: measured on Qwen3 1.7B it nearly doubled perplexity (19.6 to 35.2).
    if layers_f16 >= block_count:
        # Plenty of VRAM — full offload at F16
        result.n_gpu_layers = block_count
        result.type_k = 1
        result.type_v = 1
        result.explanation.append(
            f"Full GPU offload @ F16 KV: all {block_count} layers "
            f"({layer_mb:.1f} MB/layer, {gpu_vram} MB VRAM)"
        )
    elif layers_q8 >= block_count:
        # Q8 KV frees enough to fully offload
        result.n_gpu_layers = block_count
        result.type_k = 8
        result.type_v = 8
        result.explanation.append(
            f"Full GPU offload @ Q8 KV cache: all {block_count} layers "
            f"(KV saved {kv_f16_mb - kv_q8_mb:.0f} MB vs F16, {gpu_vram} MB VRAM)"
        )
    elif layers_q8 > layers_f16:
        # Partial offload — use Q8 to fit more layers
        result.n_gpu_layers = min(layers_q8, block_count)
        result.type_k = 8
        result.type_v = 8
        pct = int(result.n_gpu_layers * 100 / block_count)
        result.explanation.append(
            f"Partial GPU offload @ Q8 KV: {result.n_gpu_layers}/{block_count} layers ({pct}%) "
            f"— {layers_q8 - layers_f16} extra layers vs F16 KV"
        )
    elif layers_f16 > 0:
        result.n_gpu_layers = min(layers_f16, block_count)
        result.type_k = 1
        result.type_v = 1
        pct = int(result.n_gpu_layers * 100 / block_count)
        result.explanation.append(
            f"Partial GPU offload @ F16 KV: {result.n_gpu_layers}/{block_count} layers ({pct}%)"
        )
    else:
        result.n_gpu_layers = 0
        result.explanation.append(
            f"Model too large for GPU even with Q8 KV — CPU-only "
            f"(need {file_size_mb + overhead_mb + kv_q8_mb:.0f} MB, have {gpu_vram} MB)"
        )
        result.backend = "cpu"

    if result.n_gpu_layers >= block_count:
        # One more than the block count also moves the output layer to the GPU.
        result.n_gpu_layers = block_count + 1
    if result.n_gpu_layers > block_count or (result.shared_gpu and result.n_gpu_layers > 0):
        # The GPU gets its own copy of the weights, so a mapped file would be held twice.
        result.use_mmap = False

    # Always use flash attention when offloading to GPU — saves ~20% VRAM on activations
    if result.n_gpu_layers > 0:
        result.flash_attn = True

    # ── Context sizing for full GPU offload ───────────────────────────────
    # The context block above bounds n_ctx by SYSTEM RAM. But when the model is
    # fully offloaded, the KV cache lives in VRAM, not system RAM — so that bound
    # is wrong and leaves context on the table (e.g. 2048 on an 8GB GPU). Re-size
    # by VRAM headroom at the chosen KV precision. Only raises, never lowers.
    if result.n_gpu_layers >= block_count and file_size_mb > 0:
        # Reserve weights + driver overhead + a compute buffer (flash-attn, batch).
        compute_reserve = max(256, int(gpu_vram * 0.08))
        vram_for_kv = gpu_vram - overhead_mb - file_size_mb - compute_reserve
        for kv_type, share in ((1, 1.0), (8, 0.53)):
            fits = _fit_ctx(min(model_ctx_limit, int(vram_for_kv / (kv_per_token_mb * share))))
            if fits > result.n_ctx and (kv_type == result.type_k or result.n_ctx < 4096):
                result.explanation.append(
                    f"Context raised {result.n_ctx} -> {fits}: KV cache is in VRAM "
                    f"when fully offloaded ({vram_for_kv} MB free for KV, type_k={kv_type})"
                )
                result.n_ctx = fits
                result.type_k = result.type_v = kv_type

    return result


_KV_NAMES = {1: "F16 (full precision)", 8: "Q8_0 (−50% VRAM)"}


def format_tune_result(r: TuneResult) -> str:
    kv_label = _KV_NAMES.get(r.type_k, f"type {r.type_k}")
    lines = [
        f"Backend: {r.backend.upper()}" + (f" ({r.gpu_name})" if r.gpu_name else ""),
        f"GPU layers: {r.n_gpu_layers}",
        f"KV cache: {kv_label}",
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
