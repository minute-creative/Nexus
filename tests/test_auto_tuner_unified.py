"""Unified-memory budgeting checks for auto_tuner.

On integrated GPUs (Apple Silicon, AMD APUs, Intel iGPU/Arc) the GPU's "VRAM"
is a slice of the same system RAM, not a separate pool. The tuner must budget
GPU allocations (weights + KV + compute) against the single shared pool so it
cannot over-commit it. These tests pin that behaviour and the discrete-GPU
control that must stay unaffected.
"""
import backend.auto_tuner as at
from backend.hardware_detector import SystemInfo, CPUInfo, GPUInfo

# Synthetic ~3B model (Qwen2.5-3B-ish): 36 layers, 2048-dim, ~1.9 GB file.
_META = {
    "block_count": 36,
    "embedding_length": 2048,
    "context_length": 32768,
    "file_size_mb": 1900,
    "architecture": "qwen2",
}
_FILE_MB = _META["file_size_mb"]
_OVERHEAD = 150  # matches auto_tuner overhead_mb


def _kv_mb(n_ctx: int, type_k: int) -> float:
    factor = {1: 1.0, 8: 0.5, 2: 0.25}[type_k]
    per_tok = (2 * _META["block_count"] * _META["embedding_length"] * 2) / (1024 * 1024)
    return per_tok * n_ctx * factor


def _hw(*, integrated: bool, ram_available_mb: int, vram_mb: int = 8192) -> SystemInfo:
    return SystemInfo(
        cpu=CPUInfo(vendor="intel", cores_physical=8, cores_logical=16, is_hybrid=False),
        gpus=[GPUInfo(name="Test GPU", vendor="intel" if integrated else "nvidia",
                      vram_mb=vram_mb, is_integrated=integrated,
                      cuda_available=not integrated, vulkan_available=True)],
        ram_total_mb=15700,
        ram_available_mb=ram_available_mb,
        recommended_backend="vulkan" if integrated else "cuda",
        recommended_gpu_index=0,
    )


def _tune(tmp_path, monkeypatch, hw):
    monkeypatch.setattr(at, "_read_gguf_info", lambda p: dict(_META))
    # auto_tune gates GGUF read on os.path.isfile(model_path); give it a real file.
    f = tmp_path / "model.gguf"
    f.write_bytes(b"\x00")
    return at.auto_tune(hw, model_path=str(f))


def test_unified_memory_does_not_overcommit_shared_pool(tmp_path, monkeypatch):
    # Integrated GPU reports an 8 GB slice, but only 4700 MB of system RAM is free.
    # The naive path (85% of 8192 ~= 6963 MB) would hand llama.cpp a budget the
    # physical pool cannot satisfy. The implied GPU footprint must fit free RAM.
    free_ram = 4700
    r = _tune(tmp_path, monkeypatch, _hw(integrated=True, ram_available_mb=free_ram))

    weights = _FILE_MB if r.n_gpu_layers > 0 else 0
    footprint = weights + _kv_mb(r.n_ctx, r.type_k) + _OVERHEAD
    assert footprint <= free_ram, (
        f"unified over-commit: footprint {footprint:.0f} MB > {free_ram} MB free RAM "
        f"(n_gpu_layers={r.n_gpu_layers}, n_ctx={r.n_ctx}, type_k={r.type_k})\n"
        + "\n".join(r.explanation)
    )


def test_unified_memory_scales_with_free_ram(tmp_path, monkeypatch):
    # With lots of free RAM the integrated GPU should get a larger budget (more
    # context and/or full offload) than when RAM is tight. Proves the branch reads
    # actual free RAM, not just the nominal slice.
    low = _tune(tmp_path, monkeypatch, _hw(integrated=True, ram_available_mb=4700))
    high = _tune(tmp_path, monkeypatch, _hw(integrated=True, ram_available_mb=14000))

    low_fp = (_FILE_MB if low.n_gpu_layers > 0 else 0) + _kv_mb(low.n_ctx, low.type_k)
    high_fp = (_FILE_MB if high.n_gpu_layers > 0 else 0) + _kv_mb(high.n_ctx, high.type_k)
    assert high_fp >= low_fp
    # And the high-RAM case must still fit its own (larger) pool.
    assert high_fp + _OVERHEAD <= 14000 - 2048 + 1  # +1 for rounding slack


def test_discrete_gpu_unaffected_by_low_system_ram(tmp_path, monkeypatch):
    # Control: a discrete 8 GB card has its own VRAM pool. Low system RAM must NOT
    # shrink the GPU budget the way it does for integrated. _get_free_vram_mb falls
    # back to 85% of total when nvidia-smi is unavailable (as here).
    monkeypatch.setattr(at, "_get_free_vram_mb", lambda total, idx=0: int(total * 0.85))
    r = _tune(tmp_path, monkeypatch, _hw(integrated=False, ram_available_mb=4700))

    # 1.9 GB weights + KV fit easily in ~6.9 GB of dedicated VRAM -> full offload.
    assert r.n_gpu_layers == _META["block_count"] + 1, "\n".join(r.explanation)
    # Footprint is allowed to exceed free *system* RAM because VRAM is separate.
    footprint = _FILE_MB + _kv_mb(r.n_ctx, r.type_k) + _OVERHEAD
    assert footprint <= int(8192 * 0.85) + 1
