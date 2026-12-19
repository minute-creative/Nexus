# Nexus — Development Guardrails

## What This Is
Windows-native AI chat app. Runs GGUF models locally via llama-cpp-python + PySide6 UI.
Target: average Windows users with Intel/AMD/NVIDIA hardware, 8-32GB RAM.

## Vision
Nexus isn't a chat app — it's the AI layer for your entire Windows experience.
See **ROADMAP.md** for the full phased plan. Currently building toward **Phase 1 (v1.0)**.
Next priority: zero-friction onboarding (first-run wizard → model recommendation → one-click download).

## Architecture
```
main.py                    # Entry point
backend/
  model_manager.py         # Llama model load/stream/state (InferenceWorker thread)
  hardware_detector.py     # CPU/GPU/RAM detection (Windows kernel API + PowerShell)
  auto_tuner.py            # Auto-tune n_ctx/n_threads/n_batch/n_gpu_layers from GGUF metadata
  machine_detector.py      # GGUF metadata reader (block_count, embedding_length, context_length)
  context_manager.py       # Conversation branching, KV cache save/restore, compression
  project_system.py        # Project data model (instructions, skills, files)
  api_server.py            # FastAPI OpenAI-compatible local API at localhost:1234/v1
  auto_updater.py          # GitHub releases check/download/restart
  mcp_client.py            # MCP server connections
  model_downloader.py      # HuggingFace model downloader
  conversation_import.py   # Import JSON/MD conversations
  transcriber.py           # Audio transcription (whisper)
  browser_tool.py          # Browser integration
  document_indexer.py      # Document search by words, plus meaning if the search model is installed
  vector_store.py          # SQLite index (FTS5 words, optional vectors)
  embedding_engine.py      # Optional 25 MB search model, downloaded only when the user asks
  rag_engine.py            # Adds file text to a question, drops orders hidden in files
config/
  settings_manager.py      # JSON settings persistence
ui/
  main_window.py           # Main window, menu bar, model combo, shortcuts
  chat_widget.py           # Chat bubbles, input, welcome screen, model/effort picker
  settings_dialog.py       # Model, API, MCP, Appearance, Hardware tabs
  sidebar.py               # Icon rail navigation, conversation list, branch tree
  project_panel.py         # Right-side project editor
  download_dialog.py       # Model download UI
  theme.py                 # Dark theme stylesheet
  app_icon.py              # Programmatic icon generation
  browser_window.py        # Browser tool window
  prompt_library.py        # Saved prompts
  markdown_html.py         # Draws replies, escapes model output
  privacy_panel.py         # Internet switches
  compare_window.py        # Compares models one at a time
  changelog_panel.py       # Agent file changes with reason, diff and undo
```

## Critique Council (reviewing, coding, debugging)

Apply these on every task. Full personas, rubrics and scoring: `.claude/skills/frontier-council/` (load the `frontier-council` skill for reviews, critiques and non-trivial changes).

- **Evidence first**: reproduce a bug or read the actual prompt, context and trace before proposing a fix. Fix the root cause.
- **Context**: keep untrusted text (imports, files, MCP, browser, API requests) separate from instructions. Stale history must not override current facts. Handle empty results and timeouts visibly.
- **Evals**: no quality or speed claim without a repeatable test or measurement, stating what was measured.
- **UX**: never present a model guess as verified fact. Destructive or external actions need a preview or undo.
- **UI states**: check empty, loading, streaming, partial, overflow, error, stale and undo. A stopped or failed stream keeps the partial output. Do not pull the scroll away from a user reading above.
- **Power user**: the user can see what context was used, export output and use the keyboard.
- **Feedback style**: no padding or praise filler. State what breaks, how, and the replacement. Do not invent flaws.

## Code Quality Checklist

Run this checklist before committing ANY code change. Every item must pass.

### 1. Performance — Inference Speed
- [ ] **n_threads_batch separate from n_threads**: Prompt eval (batch) can use ALL cores. Token generation should use P-cores only on hybrid CPUs, or phys-1 on regular CPUs. Always set both.
- [ ] **flash_attn enabled with GPU**: When GPU layers > 0, enable `flash_attn=True` for 2x KV cache memory efficiency and faster attention.
- [ ] **min_p sampling enabled**: Use `min_p=0.05` alongside top_k/top_p — better quality filtering with less compute than top_k alone.
- [ ] **Precompiled regexes for hot paths**: Any regex used during token streaming (markdown rendering, think tag parsing) must be compiled at module level, not inside the function.
- [ ] **String building uses list+join, not concatenation**: In tight loops (token accumulation), append to a list and join at the end. `str += tok` creates a new object per token.
- [ ] **Scroll coalescing**: Use a single reusable QTimer for scroll-to-bottom. Never fire `QTimer.singleShot` per token.

### 1b. Performance — Resource Budget
- [ ] **GPU layers respect VRAM budget**: Never set n_gpu_layers without checking actual VRAM minus reserves (15% KV cache + 200MB overhead).
- [ ] **Context size respects RAM**: n_ctx must be bounded by `(available_ram - model_size - 2GB) / kv_per_token`. Never snap to a higher power-of-2 that exceeds the RAM budget.
- [ ] **Thread count uses P-cores only on hybrid CPUs**: Intel 12th+ gen must pin generation to P-cores. Batch processing can use all cores.
- [ ] **Subprocess calls have timeouts**: Every `subprocess.run` must have a timeout. Default 5-8s for detection, 30s for downloads.

### 1c. Performance — UI Responsiveness
- [ ] **No O(n^2) rendering**: Never call setHtml/setPlainText on every token. Batch UI updates with a QTimer (50ms debounce minimum).
- [ ] **No duplicate work**: If the same data is computed in multiple methods, extract to one shared method.
- [ ] **No dead code**: Every function, import, and variable must be referenced.
- [ ] **No blocking I/O on main thread**: KV cache save/load, model loading, hardware detection, network calls must all run off the UI thread.

### 2. Correctness
- [ ] **No deprecated Windows APIs**: Never use `wmic` (removed in Win11 24H2+). Use `Get-CimInstance` via PowerShell.
- [ ] **CPU flags from hardware, not name strings**: Use `ctypes.windll.kernel32.IsProcessorFeaturePresent()` on Windows, `/proc/cpuinfo` flags on Linux. Never guess from CPU model name.
- [ ] **GGUF metadata from actual file**: Use `machine_detector.read_gguf_meta()` for block_count, embedding_length, context_length. Never parse from filename.
- [ ] **iGPU VRAM is estimated, not reported**: Windows reports a wrong or capped figure for integrated GPUs. Use half of system RAM, which is what Windows allows them, and let `auto_tuner` limit it to free RAM. `shares_system_ram()` decides what is integrated (Core Ultra "Arc 130T" is, "Arc A770" is not).
- [ ] **All model load paths auto-tune**: Every path that calls `model_manager.load()` must go through `_load_model_with_autotune()`. Check: settings dialog load, quick-switch combo, model/effort picker, download dialog load.
- [ ] **n_batch is passed to Llama()**: The `n_batch` parameter must be in every `model_manager.load()` call. It affects prompt processing speed.
- [ ] **Imports at top of file**: No `import` statements at the bottom of a file or in the middle of a class.

### 3. Windows Compatibility
- [ ] **CREATE_NO_WINDOW flag**: All subprocess calls on Windows must use `creationflags=CREATE_NO_WINDOW` to prevent console popups.
- [ ] **PowerShell -NoProfile**: All PowerShell calls must use `-NoProfile` to avoid user profile slowdown.
- [ ] **Path handling**: Use `pathlib.Path` for all file paths. Never hardcode `/` or `\` separators.
- [ ] **nvidia-smi fallback**: NVIDIA detection must gracefully handle `nvidia-smi` not being on PATH.
- [ ] **vulkaninfo fallback**: Vulkan detection must gracefully handle `vulkaninfo` not installed.

### 4. UI/UX
- [ ] **No freezing the main thread**: All inference, hardware detection, file I/O, and network calls must run on QThread or background thread. Never block the UI thread.
- [ ] **Welcome screen toggles with messages**: Empty conversation shows WelcomeScreen, first message switches to scroll area.
- [ ] **Context percentage updates after every message**: Call `_update_ctx()` after `_on_finished` and `_on_regen_finished`.
- [ ] **Stop button works**: InferenceWorker checks `_stop` flag in its loop. Stop button must be visible during generation.

### 5. Security
- [ ] **No command injection**: Never interpolate user input into subprocess commands. Use list-form arguments.
- [ ] **API key stored separately**: API key for local server uses `setEchoMode(Password)`. Never log it.
- [ ] **No secrets in settings.json**: Conversation data, model paths, UI preferences only. No API keys in plain JSON (except the optional local API key).

### 6. CI / Build
- [ ] **3 separate builds**: CPU, Vulkan, CUDA. Each has its own llama-cpp-python wheel. Matrix strategy in ci.yml.
- [ ] **Lint step checks imports**: CI must verify `hardware_detector` and `auto_tuner` can be imported.
- [ ] **PyInstaller --onefile**: Each build produces a single .exe with `--name Nexus-{variant}`.

## Common Mistakes to Avoid
1. Guessing CPU capabilities from the model name string instead of querying hardware
2. Using `wmic` which is deprecated/removed on modern Windows
3. Parsing GGUF quantization from filename (e.g., "Q4_K_M") instead of reading metadata
4. Setting n_gpu_layers without knowing actual VRAM
5. Re-rendering full HTML on every streaming token (O(n^2))
6. Duplicating model scanning logic across multiple methods
7. Forgetting to pass n_batch to llama-cpp-python Llama() constructor
8. Snapping context size to a power-of-2 that exceeds available RAM
9. Loading a model without auto-tuning first (skipping hardware detection)
10. Running hardware detection on the main UI thread (causes freeze)
11. Using same thread count for generation and batch — batch (prompt eval) should use all cores
12. Not enabling flash_attn when GPU is available — halves KV cache memory, faster attention
13. Compiling regexes inside functions called per-token during streaming
14. Using `full_text += token` in tight loops instead of list append + join
15. Firing `QTimer.singleShot` per token for scrolling instead of a single reusable timer
16. Not passing `min_p` to llama-cpp — better quality filtering than top_k alone

## Style
- Colours, fonts and sizes come from `ui/theme.py` (dark and light). Do not write colours in other files: use a `class` property, or `theme.current()` for HTML.
- Fonts ship in `ui/assets/fonts`: Plus Jakarta Sans for headings, Inter for text, JetBrains Mono for code.
- Replies are drawn by `ui/markdown_html.py`, which escapes everything the model writes.
- The app shows "Local only", so nothing may go online unless the user starts it or it has a switch in `ui/privacy_panel.py`.
- No emojis in code or comments
- Minimal comments — only when the WHY is non-obvious
