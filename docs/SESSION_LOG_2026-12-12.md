# Session Log — 2026-12-12

Hardware-validation + CUDA packaging + tuner-fix session. Work done on branch
`claude/sharp-brahmagupta-vfvk1n` (PR #2). Validated against two real laptops.

## Test hardware

| Machine | CPU | GPU | Backend |
|---|---|---|---|
| Laptop A | Intel Core Ultra 5 225H (hybrid: 6P/8E/2LP, no HT) | Intel Arc 130T (8 GB, unified) | Vulkan |
| Laptop B | AMD Ryzen 5 4600H (Zen 2, no AVX-512) | NVIDIA GTX 1650 (4 GB) | CUDA |

Benchmarks via `tools/bench.py` with Qwen2.5-3B Q4_K_M.

## Verified results

- **Arc (Vulkan):** 24–25 tok/s, 36/36 layers offloaded, flash_attn on, Q8 KV.
- Tuner fixes confirmed live on Arc: generation threads `13 → 4` (P-core pinning),
  `n_ctx 2048 → 8192` (VRAM-aware context sizing).
- **GTX 1650 (CUDA):** GPU path reached; exposed two packaging blockers (below).

## Shipped (merged into branch)

### Performance / auto-tuner
- `333264a` size context by VRAM, not system RAM, when model is fully GPU-offloaded.
- `9cdd4f8` thorough GPU warmup on load (prompt-eval + decode) — moves the ~10s
  first-run Vulkan shader-compile stall into load time, off time-to-first-token.
- `d6e4693` single-pool budgeting on unified memory (integrated GPUs): stop
  double-counting VRAM and system RAM when they are the same physical pool.
- `hardware_detector` P/E detection via Windows efficiency-class API (fixes
  HT-less hybrids like the 225H).

### CUDA packaging (the big one)
- `0fd4955` CUDA variant builds llama-cpp-python **from source** with an **AVX2
  baseline** (`GGML_NATIVE=off`, `GGML_AVX512=off`) and **bundles the CUDA runtime
  DLLs** (`cudart`, `cublas`, `cublasLt`).
- Toolchain fixes to make the source build work on GitHub runners: Ninja generator,
  `windows-2022` host compiler, `nvml_dev` sub-package, MSVC env, cmd quoting.
- `3f2532e` CI speed: `dorny/paths-filter` dynamic matrix (gate CUDA to
  build-relevant changes), trim CUDA archs `8 → 4` (61;75;86;89 =
  Pascal/Turing/Ampere/Ada), and cache the compiled CUDA wheel.
- `8ae753d` PyInstaller: bundle `llama_cpp` via `--collect-binaries`/`--collect-data`
  + explicit hidden-imports (import-free, works on the driverless CUDA runner).

### Content / catalog
- `45c8a60` fix 404 model-download URLs in both catalogs (every filename was guessed):
  Qwen casing, Qwen3-14B had no Q3 quant, Qwen3-1.7B only ships Q8_0, Google Gemma
  GGUF repos gated/missing → public bartowski Gemma-2. All 12 URLs HEAD-verified 200.
- `7c64d3e` ROADMAP "Competitive Learnings" (Hermes Desktop).

## Build pipeline — proven

Final green run (`48966166486`, all three variants). The CUDA **wheel cache hit** on
that run (82-min compile skipped), proving the fast-build path works.

## Key learnings (for future packaging work)

1. **Prebuilt pip CUDA wheels are not shippable to end users.** They (a) omit the
   CUDA runtime DLLs and (b) assume AVX-512. Laptop B hit both: "could not find
   module" then `0xC000001D` illegal-instruction on Zen 2. Nexus must build its own
   llama.cpp with a conservative CPU baseline and bundle the runtime. (Memory notes:
   `nexus-cuda-wheel-missing-runtime`, `nexus-cuda-wheel-avx512-crash`.)
2. **Unified memory needs single-pool budgeting.** Integrated GPUs report "VRAM"
   that is a slice of system RAM; treating the two as additive over-commits.
3. **PyInstaller `--collect-all` imports the package** to discover submodules, which
   fails on a driverless CUDA runner. Use import-free collection.
4. **The path-gate only skips CUDA after merge to main.** On a long-lived PR, the
   workflow file itself differs from the base, so the filter always matches. The
   wheel cache is what keeps PR builds cheap until then.

## Open issues (carried to backlog)

- **Packaged exe fails model load — `[WinError 3]` on a `_MEI` temp path.** Loading
  from source (`python main.py`, full requirements) works; only the PyInstaller
  onefile fails. A bundled file is missing. Needs the full error path from the exe
  to name the exact file. **Blocks distribution.**
- **Code signing** not yet wired (unsigned exes trigger SmartScreen). See
  `docs/CODE_SIGNING.md` — recommended route is Azure Trusted Signing.
- **First-run Vulkan warmup** fix is logic-verified; confirm the cold-start
  `ttft_s` improvement on the Arc with a fresh bench after `git pull`.
- **CUDA runtime** on end-user NVIDIA machines: the bundle fix is in CI but
  untested on real hardware (Laptop B blocked first by missing runtime, then by the
  AVX-512 crash). Validate once the exe load bug is fixed.
