"""Nexus inference benchmark — run on each target machine.

Loads a GGUF through the real auto-tuner + ModelManager (the same path the app
uses), then reports load time, time-to-first-token, generation speed, the tuned
parameters, and whether the GPU was actually engaged.

Usage:
    python tools/bench.py "C:\\path\\to\\model.gguf"
    python tools/bench.py "C:\\path\\to\\model.gguf" --tokens 300 --json

Run it on both machines and compare. On the GTX 1650 (4GB) watch that
n_gpu_layers is > 0 but the load does not OOM — that validates the VRAM budget.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _nvidia_vram_used_mb() -> int | None:
    """Best-effort NVIDIA VRAM-used read; None if nvidia-smi is unavailable."""
    import subprocess
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        if out.returncode == 0:
            return int(out.stdout.strip().splitlines()[0])
    except Exception:
        pass
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Benchmark Nexus inference on this machine.")
    ap.add_argument("model", help="Path to a .gguf model file.")
    ap.add_argument("--tokens", type=int, default=200, help="Tokens to generate (default 200).")
    ap.add_argument("--json", action="store_true", help="Also print a JSON results line.")
    args = ap.parse_args()

    model_path = str(Path(args.model))
    if not Path(model_path).is_file():
        print(f"ERROR: model not found: {model_path}", file=sys.stderr)
        return 1

    from backend.hardware_detector import detect_system
    from backend.auto_tuner import auto_tune
    from backend.model_manager import ModelManager

    print("=" * 60)
    print("NEXUS BENCHMARK")
    print("=" * 60)

    # 1. Hardware
    hw = detect_system()
    cpu_name = getattr(hw.cpu, "name", "unknown")
    gpu_name = hw.gpus[0].name if hw.gpus else "none"
    print(f"CPU:          {cpu_name}")
    print(f"GPU:          {gpu_name}")
    print(f"RAM:          {hw.ram_available_mb} / {hw.ram_total_mb} MB available/total")
    print(f"Backend:      {hw.recommended_backend}")

    # 2. Auto-tune
    tune = auto_tune(hw, model_path=model_path)
    print("-" * 60)
    print("TUNED PARAMETERS")
    print(f"  n_ctx:            {tune.n_ctx}")
    print(f"  n_gpu_layers:     {tune.n_gpu_layers}   {'(GPU engaged)' if tune.n_gpu_layers > 0 else '(CPU only)'}")
    print(f"  n_threads:        {tune.n_threads}   (generation)")
    print(f"  n_threads_batch:  {tune.n_threads_batch}   (prompt eval)")
    print(f"  n_batch:          {tune.n_batch}")
    print(f"  flash_attn:       {tune.flash_attn}")
    print(f"  kv cache (k/v):   {tune.type_k}/{tune.type_v}   (1=F16 8=Q8 2=Q4)")

    vram_before = _nvidia_vram_used_mb()

    # 3. Load
    mm = ModelManager()
    print("-" * 60)
    print("Loading model...")
    t0 = time.perf_counter()
    try:
        mm.load(
            model_path,
            n_ctx=tune.n_ctx, n_threads=tune.n_threads,
            n_gpu_layers=tune.n_gpu_layers, n_batch=tune.n_batch,
            n_threads_batch=tune.n_threads_batch,
            use_mmap=tune.use_mmap, use_mlock=tune.use_mlock,
            flash_attn=tune.flash_attn, type_k=tune.type_k, type_v=tune.type_v,
        )
    except Exception as e:
        print(f"LOAD FAILED: {e}", file=sys.stderr)
        return 2
    load_s = time.perf_counter() - t0
    print(f"Loaded in {load_s:.2f}s")

    vram_after = _nvidia_vram_used_mb()

    # 4. Generate — measure time-to-first-token and decode speed
    messages = [{"role": "user", "content": "Write a short paragraph about why local AI matters."}]
    gen = {"temperature": 0.7, "top_p": 0.95, "top_k": 40, "min_p": 0.05,
           "max_tokens": args.tokens}

    print("-" * 60)
    print(f"Generating {args.tokens} tokens...")
    tokens = 0
    t_start = time.perf_counter()
    t_first = None
    try:
        for piece in mm.stream(messages, gen):
            if t_first is None:
                t_first = time.perf_counter()
            if piece:
                tokens += 1
    except Exception as e:
        print(f"GENERATION FAILED: {e}", file=sys.stderr)
        return 3
    t_end = time.perf_counter()

    ttft = (t_first - t_start) if t_first else 0.0
    decode_s = (t_end - t_first) if t_first else 0.0
    tok_s = (tokens / decode_s) if decode_s > 0 else 0.0

    print("=" * 60)
    print("RESULTS")
    print(f"  Model load:          {load_s:.2f} s")
    print(f"  Time to first token: {ttft:.3f} s   (prompt-eval proxy)")
    print(f"  Generation speed:    {tok_s:.1f} tok/s   ({tokens} tokens in {decode_s:.2f}s)")
    if vram_before is not None and vram_after is not None:
        print(f"  VRAM used by model:  {vram_after - vram_before} MB   (nvidia-smi delta)")
    print("=" * 60)

    if args.json:
        print("JSON " + json.dumps({
            "cpu": cpu_name, "gpu": gpu_name,
            "ram_total_mb": hw.ram_total_mb,
            "n_ctx": tune.n_ctx, "n_gpu_layers": tune.n_gpu_layers,
            "n_threads": tune.n_threads, "n_threads_batch": tune.n_threads_batch,
            "n_batch": tune.n_batch, "flash_attn": tune.flash_attn,
            "load_s": round(load_s, 2), "ttft_s": round(ttft, 3),
            "tok_s": round(tok_s, 1), "tokens": tokens,
            "vram_used_mb": (vram_after - vram_before) if (vram_before is not None and vram_after is not None) else None,
        }))

    mm.unload()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
