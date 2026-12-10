# Nexus — Implementation Roadmap V2

> **Status:** Phases 1–5 shipped as v1.0.0 on 2026-12-10.  
> **Target executor:** Claude Sonnet 4.6 (task sizes calibrated accordingly).  
> **Constraint:** Every task must pass the CLAUDE.md checklist before commit.

---

## Completed: Phases 1–5 (v1.0.0)

| Phase | Deliverable | Status |
|-------|-------------|--------|
| 1 | Core chat, model manager, hardware detector, auto-tuner, first-run wizard | ✅ |
| 2 | Context manager, conversation branching, KV cache save/restore, context compression | ✅ |
| 3 | FastAPI server, MCP client, project system, settings dialog, theme | ✅ |
| 4 | RAG: document indexer, embedding engine, vector store, RAG engine, file chat | ✅ |
| 5 | Agents: agent runner, tool executor, automation manager, agent panel | ✅ |

---

## Phase 6 — Windows Shell Integration (v1.1)

**Goal:** Make Nexus feel like a first-class Windows citizen — available from anywhere, without opening the main window.

### 6.1  Fix `wmic` deprecation in `machine_detector.py` and `hardware_detector.py`

**Problem:** `machine_detector.detect_machine()` calls `wmic path win32_VideoController` which is removed in Windows 11 24H2+. `hardware_detector.py` has the same bug for NVIDIA and AMD GPU detection.

**Files:** `backend/machine_detector.py`, `backend/hardware_detector.py`

**Tasks:**

1. Replace `wmic` GPU query in `machine_detector.detect_machine()` with PowerShell `Get-CimInstance`:
   ```python
   cmd = [
       "powershell", "-NoProfile", "-NonInteractive", "-Command",
       "Get-CimInstance Win32_VideoController | "
       "Select-Object Name,AdapterRAM | ConvertTo-Json -Compress"
   ]
   result = subprocess.run(cmd, capture_output=True, text=True, timeout=8,
                           creationflags=CREATE_NO_WINDOW)
   ```
   Parse the JSON response (may be a list or single object).

2. Replace every `wmic` call in `hardware_detector.py` with equivalent `Get-CimInstance` calls. Add `CREATE_NO_WINDOW = 0x08000000` constant at module top. All `subprocess.run` calls must pass `creationflags=CREATE_NO_WINDOW` on Windows.

3. Add Linux path: on Linux use `/sys/class/drm/*/device/vendor` + `/proc/driver/nvidia/gpus/` + `lspci -mm` to detect GPU.

4. Keep existing `read_gguf_meta()` function (it doesn't use wmic).

**Edge cases:**
- PowerShell not on PATH (rare, but possible in Server editions): fall back to `ctypes.windll.kernel32` for basic info.
- Multi-GPU returns a JSON array, not an object: handle both.
- `AdapterRAM` is 0 for iGPUs: estimate `min(system_ram // 4, 4096)` MB.

**Tests to add in `tests/test_backend.py`:**
```python
class TestMachineDetector:
    def test_read_gguf_meta_nonexistent(self):
        meta = read_gguf_meta("/nonexistent.gguf")
        assert meta["architecture"] == "unknown"

    def test_detect_machine_returns_dict(self, monkeypatch):
        monkeypatch.setattr(subprocess, "run", lambda *a, **kw: ...)
        info = detect_machine()
        assert "ram_gb" in info and "cpu_cores" in info
```

---

### 6.2  Quick-Bar (`ui/quick_bar.py`)

**What it is:** A floating, dismissible input bar that pops up anywhere on screen via global hotkey (Ctrl+Space). User types a question, gets an answer inline, can pin the answer as a note or send it to the main window.

**New file:** `ui/quick_bar.py`

**Class:** `QuickBar(QWidget)`

```python
class QuickBar(QWidget):
    answer_ready = Signal(str)      # streamed answer text
    send_to_main = Signal(str, str) # (question, answer) → open main window

    def __init__(self, model_manager, settings_manager, parent=None): ...
    def show_at_center(self): ...   # centre on active screen, focus input
    def hide_and_clear(self): ...
    def _submit(self): ...          # start InferenceWorker with 512-token budget
    def _on_token(self, tok: str): ...
    def _on_finished(self, text: str): ...
    def _on_send_to_main(self): ...
```

**UI:** 460×80px translucent frame (WindowFlags: Tool | FramelessWindowHint | WindowStaysOnTopHint). Input on left, spinner while generating, answer bubble below (auto-expands up to 300px height), "Open in Nexus" link bottom-right.

**Integration in `main_window.py`:**
- Replace stub `self._quick_bar` reference with real `QuickBar(self._mm, self._sm)`.
- Connect `answer_ready` to tray notification for single-line answers.
- `send_to_main` → open main window + populate a new conversation.

**Tests (`tests/test_ui_smoke.py`):**
```python
class TestQuickBar:
    def test_instantiates(self, qapp):
        from ui.quick_bar import QuickBar
        bar = QuickBar(MockMM(), MockSM())
        assert bar is not None

    def test_has_input(self, qapp):
        bar = QuickBar(MockMM(), MockSM())
        assert bar._input is not None

    def test_show_then_hide(self, qapp):
        bar = QuickBar(MockMM(), MockSM())
        bar.show_at_center()
        bar.hide_and_clear()
        assert not bar.isVisible()
```

---

### 6.3  Screen Capture + OCR (`ui/screen_capture.py`, `backend/ocr_engine.py`)

**What it is:** Select a region of screen → extract text via OCR → paste into chat input.

**New files:** `ui/screen_capture.py`, `backend/ocr_engine.py`

**`backend/ocr_engine.py`:**
```python
class OcrEngine:
    def extract_text(self, image_bytes: bytes) -> str:
        # Try pytesseract first; fall back to Windows.Media.Ocr via ctypes
        # on systems without tesseract installed
        ...
```

**`ui/screen_capture.py`:**
```python
class ScreenCaptureOverlay(QWidget):
    captured = Signal(bytes, str)   # (png_bytes, ocr_text)

    def start(self): ...            # grab full desktop → show translucent overlay
    def _on_selection_complete(self, rect: QRect): ...
    def _crop_and_ocr(self, rect: QRect): ...
```

**Integration:** `MainWindow._screen_capture` stub already exists. Wire `captured` signal to `ChatWidget.set_draft_text(ocr_text)`.

**Dependencies:** `pytesseract` (optional), `Pillow` (already in requirements). Add to `requirements.txt`: `pytesseract>=0.3.10; sys_platform == "win32"`. Add Windows Tesseract installer note in README.

**Edge cases:**
- Tesseract not installed: show user-friendly error "Install Tesseract OCR for text extraction" with download link.
- Empty capture (user cancels): `captured` not emitted.
- Multi-monitor: use `QGuiApplication.screens()` to grab correct screen.

---

### 6.4  Clipboard AI (`backend/clipboard_monitor.py`)

**What it is:** Background monitor that watches clipboard. When user copies text, a subtle tray popup offers "Explain", "Summarise", "Translate". One-click generates a quick answer in the tray without opening main window.

**New file:** `backend/clipboard_monitor.py`

```python
class ClipboardMonitor(QObject):
    clipboard_text = Signal(str)   # emitted when non-empty text is copied

    def __init__(self, interval_ms: int = 500): ...
    def start(self): ...
    def stop(self): ...
    def _check(self): ...          # QTimer-driven poll
```

**`ui/tray_icon.py`:** Add `show_clipboard_popup(text: str)` method that shows a `QMenu` with Explain/Summarise/Translate actions. Each action emits `action_chosen(text, action)`.

**Toggle in settings:** `Settings → Appearance → "Clipboard AI suggestions"` checkbox (default off, to avoid being intrusive).

**Edge cases:**
- Very long clipboard text (>5000 chars): truncate to 2000 for the popup, note "[truncated]".
- Non-text clipboard (images, files): skip silently.
- User disables it: `ClipboardMonitor.stop()`.

---

### 6.5  Windows Notification Integration

**What it is:** Use Windows toast notifications (not Qt system tray balloons) for answers that arrive while Nexus is in background.

**New file:** `backend/win_notifications.py`

```python
def send_toast(title: str, body: str, app_id: str = "Nexus.AI") -> bool:
    """Send a Windows toast via winrt (win10toast-click fallback).
    Returns True if shown, False if not on Windows or winrt unavailable."""
    ...
```

**Dependencies:** `winrt-runtime>=2.0.0; sys_platform == "win32"` and `win10toast-click>=0.1.3; sys_platform == "win32"` (fallback). Both optional — graceful no-op on Linux.

**Integration:** Call `send_toast` in `InferenceWorker.finished` when `QApplication.applicationState() != Qt.ApplicationActive`.

---

## Phase 7 — Advanced Model Management (v1.2)

**Goal:** Give power users full control over models: quantization switching, side-by-side comparison, LoRA adapters, model metadata browsing.

### 7.1  Model Browser (`ui/model_browser.py`)

**What it is:** A panel (opened from sidebar or Tools menu) showing all downloaded models with metadata: file size, quantization, context length, estimated TPS, VRAM footprint.

**New file:** `ui/model_browser.py`

```python
class ModelBrowser(QWidget):
    model_selected = Signal(str)    # file path

    def __init__(self, settings_manager, parent=None): ...
    def refresh(self): ...          # scan models_dir, read GGUF metadata
    def _build_row(self, meta: dict) -> QWidget: ...
```

**Data source:** `machine_detector.read_gguf_meta()` for each .gguf in `~/.nexus/models/`.

**Columns:** Name | Size | Quant | Layers | Ctx | Est. VRAM | Est. TPS.

**Est. TPS formula:**
```python
def estimate_tps(hw: SystemInfo, meta: dict) -> float:
    # CPU baseline: ~10 tok/s per 4GB model on 8-core CPU
    # GPU: ~50 tok/s per 100% offload on 8GB GPU
    ...
```
Add `estimate_tps` to `backend/auto_tuner.py`.

**Tests:**
```python
def test_model_browser_instantiates(qapp):
    from ui.model_browser import ModelBrowser
    mb = ModelBrowser(MockSM())
    assert mb is not None
```

---

### 7.2  Side-by-Side Model Comparison (`ui/comparison_view.py`)

**What it is:** Split the chat area into two columns, each running a different loaded model. User types one message, both models respond simultaneously.

**New file:** `ui/comparison_view.py`

```python
class ComparisonView(QWidget):
    def __init__(self, model_manager_a, model_manager_b, settings_manager, parent=None): ...
    def send(self, text: str): ...  # fires both workers in parallel
    def _on_token_a(self, tok: str): ...
    def _on_token_b(self, tok: str): ...
```

**`backend/model_manager.py`:** Add `ModelManager.clone() -> ModelManager` that creates a second manager loading the same path with identical settings. The second Llama instance runs on separate QThread.

**UI:** `QSplitter` horizontal, each half has a `MessageBubble` list + live streaming label. Labels show model name + elapsed time + tokens/sec.

**Edge cases:**
- Both models finish at different times: each side independently shows its own spinner.
- Out of VRAM for two simultaneous models: show warning "Not enough VRAM for two models. Second model will run CPU-only."
- User switches model mid-comparison: prompt to close comparison or keep second model.

---

### 7.3  LoRA Adapter Support (`backend/model_manager.py`)

**What it is:** Allow users to load a LoRA adapter (.gguf or .bin) on top of the base model for domain-specific fine-tuning without full model download.

**Changes to `backend/model_manager.py`:**
```python
def load(self, path, ..., lora_path: str = "", lora_scale: float = 1.0): ...
    # Pass lora_path/lora_scale to llama_cpp.Llama() constructor
    # lora_path="" means no adapter
```

**Changes to `ui/settings_dialog.py`:**
- Add "LoRA Adapter" file picker in Model tab.
- Save `model.lora_path` and `model.lora_scale` (0.0–2.0 slider) to settings.

**Changes to `ui/main_window.py`:**
- Pass `lora_path=self._sm.get("model.lora_path", "")` in `_load_model_with_autotune`.

**Edge cases:**
- LoRA rank mismatch (adapter trained on different base): `llama_cpp` raises `ValueError`; catch and show "LoRA adapter incompatible with this model".
- LoRA path doesn't exist: skip silently, log warning.

---

### 7.4  Quantization Switcher — Live Re-quantize

**What it is:** Right-click a model in Model Browser → "Create Q4_K_M copy". Runs `llama-cpp-python` quantize API in background to produce a smaller model from the existing one.

**New function in `backend/model_manager.py`:**
```python
def requantize(src_path: str, dst_path: str,
               quant_type: str = "q4_k_m",
               on_progress: Callable[[int], None] | None = None) -> bool:
    # Uses llama_cpp.llama_model_quantize()
    ...
```

**New QThread in `backend/model_manager.py`:**
```python
class RequantizeWorker(QThread):
    progress = Signal(int)   # 0-100
    finished = Signal(str)   # destination path
    error = Signal(str)
```

**UI:** Progress dialog in `ui/model_browser.py` with cancel button. On completion, refresh model list.

---

## Phase 8 — Conversation Memory & Personalisation (v1.3)

**Goal:** Let Nexus learn about the user over time, build a persistent memory, and auto-personalise responses.

### 8.1  Memory Vault — Persistent Fact Store (`backend/memory_vault.py`)

The existing `MemoryVault` class (stubbed in `chat_widget.py`) needs a full implementation.

**File:** `backend/memory_vault.py`

```python
class MemoryVault:
    """
    Stores structured facts extracted from conversations.
    Facts: {id, text, source_conv_id, timestamp, tags, embedding_vec}
    """
    def __init__(self, db_path: str | None = None): ...
        # SQLite at ~/.nexus/memory.db

    def add(self, text: str, source_conv_id: str = "", tags: list[str] = []) -> str:
        # Returns fact id. Calls embedding engine async for similarity dedup.
        ...

    def search(self, query: str, top_k: int = 5) -> list[dict]: ...
        # Semantic search over stored facts via embedding similarity

    def forget(self, fact_id: str): ...

    def get_all(self) -> list[dict]: ...

    def auto_extract(self, messages: list[dict], model_manager) -> list[str]:
        # Prompt model: "List facts about the user from this conversation."
        # Parse bullet list → add each as a fact.
        ...
```

**Schema (SQLite):**
```sql
CREATE TABLE facts (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    source_conv_id TEXT,
    created_at REAL,
    tags TEXT,       -- JSON array
    embedding BLOB   -- pickled numpy float32 array, nullable
);
```

**Integration in `ui/chat_widget.py`:**
- After every assistant response, call `MemoryVault.auto_extract` in a background thread (not main thread).
- Before sending each message, call `MemoryVault.search(user_message)` and prepend top-3 facts as a system message prefix: `[Remembered: ...]`.

**Tests:**
```python
class TestMemoryVault:
    def test_add_and_retrieve(self, tmp_path):
        vault = MemoryVault(str(tmp_path / "mem.db"))
        fact_id = vault.add("User prefers concise answers", tags=["preference"])
        all_facts = vault.get_all()
        assert any(f["id"] == fact_id for f in all_facts)

    def test_forget(self, tmp_path):
        vault = MemoryVault(str(tmp_path / "mem.db"))
        fid = vault.add("temporary fact")
        vault.forget(fid)
        assert not any(f["id"] == fid for f in vault.get_all())

    def test_search_returns_relevant(self, tmp_path):
        vault = MemoryVault(str(tmp_path / "mem.db"))
        vault.add("User is a Python developer")
        vault.add("User likes dark mode")
        results = vault.search("programming language", top_k=2)
        assert len(results) >= 1
```

**UI:** Add "Memory" tab in Settings dialog showing all stored facts with delete buttons. Add "Forget this conversation" option in conversation context menu.

---

### 8.2  Automatic System Prompt Personalisation

**File:** `backend/persona_engine.py`

```python
class PersonaEngine:
    def __init__(self, memory_vault: MemoryVault, settings_manager): ...

    def build_system_prompt(self, base_prompt: str = "") -> str:
        """Inject top user facts + preferred style into system prompt."""
        facts = self._vault.get_all()
        if not facts:
            return base_prompt
        fact_block = "\n".join(f"- {f['text']}" for f in facts[:8])
        prefix = f"Facts about the user:\n{fact_block}\n\n"
        return prefix + base_prompt

    def infer_style(self, messages: list[dict]) -> dict:
        """Return {'tone': 'casual'|'formal', 'length': 'concise'|'detailed'}
           by analysing last 20 assistant messages."""
        ...
```

**Integration:** `ChatWidget._build_messages()` calls `PersonaEngine.build_system_prompt()` before each generation.

---

### 8.3  Conversation Search (`ui/search_panel.py`)

**What it is:** Full-text + semantic search across all saved conversations.

**New file:** `ui/search_panel.py`

```python
class SearchPanel(QWidget):
    result_selected = Signal(str, int)   # (conv_id, message_index)

    def __init__(self, settings_manager, parent=None): ...
    def search(self, query: str): ...
    def _fulltext_search(self, query: str) -> list[dict]: ...
    def _semantic_search(self, query: str) -> list[dict]: ...
```

**Full-text:** SQLite FTS5 table `CREATE VIRTUAL TABLE conv_fts USING fts5(content, conv_id, msg_idx)`.

**Semantic:** Reuse `EmbeddingEngine` + `VectorStore` from Phase 4.

**Integration:** Add search icon in sidebar. `result_selected` signal opens the conversation at the matching message (highlight the bubble, scroll to it).

---

## Phase 9 — Plugin/Extension System (v1.4)

**Goal:** Let third-party developers extend Nexus with new tools, UI panels, and model backends — without modifying core code.

### 9.1  Plugin Manifest & Loader (`backend/plugin_manager.py`)

**Plugin format:** A directory at `~/.nexus/plugins/<name>/` containing:
```
plugin.json        # manifest
main.py            # entry point: register(registry)
requirements.txt   # optional extra deps
```

**Manifest schema:**
```json
{
  "name": "my-plugin",
  "version": "1.0.0",
  "author": "...",
  "description": "...",
  "min_nexus_version": "1.4.0",
  "entry": "main.py",
  "hooks": ["tool", "sidebar_panel", "settings_tab"]
}
```

**New file:** `backend/plugin_manager.py`

```python
class PluginRegistry:
    """Central registry plugins register into."""
    def register_tool(self, schema: dict, handler: Callable): ...
    def register_sidebar_panel(self, widget_class: type): ...
    def register_settings_tab(self, label: str, widget_class: type): ...
    def get_tools(self) -> list[dict]: ...

class PluginManager:
    def __init__(self, plugin_dir: str | None = None): ...
    def discover(self) -> list[str]: ...    # returns plugin names found
    def load(self, name: str) -> bool: ...  # imports main.py, calls register(registry)
    def load_all(self): ...
    def unload(self, name: str): ...
    def list_loaded(self) -> list[str]: ...
```

**Security:** Each plugin runs in the same process. Warn user during load: "Plugin X requests internet access" (parse `requirements.txt` for `httpx`, `requests`). No sandbox in v1.4 — explicit consent model.

**Integration:**
- `main.py`: call `PluginManager.load_all()` before creating `MainWindow`.
- `tool_executor.py`: `get_tool_schemas()` merges `PluginRegistry.get_tools()` into the returned list.
- `main_window.py`: sidebar and settings dialog query registry for extra panels/tabs.

**Tests:**
```python
class TestPluginManager:
    def test_discover_empty_dir(self, tmp_path):
        pm = PluginManager(str(tmp_path))
        assert pm.discover() == []

    def test_load_valid_plugin(self, tmp_path):
        plugin_dir = tmp_path / "hello"
        plugin_dir.mkdir()
        (plugin_dir / "plugin.json").write_text(json.dumps({
            "name": "hello", "version": "1.0.0", "hooks": ["tool"]
        }))
        (plugin_dir / "main.py").write_text(
            "def register(r): r.register_tool({'function': {'name': 'hello', "
            "'description': 'test', 'parameters': {'type': 'object', 'properties': {}}}}, "
            "lambda **kw: 'hi')"
        )
        pm = PluginManager(str(tmp_path))
        ok = pm.load("hello")
        assert ok
        assert "hello" in pm.list_loaded()
```

---

### 9.2  Plugin Marketplace (`ui/plugin_marketplace.py`)

**What it is:** Browse and install plugins from a curated registry (a JSON file hosted at `https://raw.githubusercontent.com/minute-creative/nexus-plugins/main/registry.json`).

**New file:** `ui/plugin_marketplace.py`

```python
class PluginMarketplace(QWidget):
    def __init__(self, plugin_manager, parent=None): ...
    def _fetch_registry(self): ...   # QThread fetch + parse JSON
    def _install(self, plugin_meta: dict): ...  # download zip, unzip to plugin_dir
    def _uninstall(self, name: str): ...
```

**Registry format:**
```json
[{"name": "...", "description": "...", "version": "...", "download_url": "...", "size_kb": 42}]
```

**Installer flow:** Download ZIP → verify SHA256 (from registry) → unzip to `~/.nexus/plugins/<name>/` → call `PluginManager.load(name)`.

---

### 9.3  Built-in Web Search Tool Upgrade (`backend/tool_executor.py`)

**Current:** `web_search` calls DuckDuckGo's JSON API (`https://api.duckduckgo.com/?q=...&format=json`) but only gets abstract text, not full search results.

**Upgrade:** Add a proper scraping fallback.

**Changes to `backend/tool_executor.py`:**
```python
def _web_search(query: str, num_results: int = 5) -> str:
    # 1. Try DuckDuckGo Lite HTML scrape (robots.txt allows)
    # 2. Fall back to Bing search (HTML parse, no API key needed)
    # 3. Return "title: ...\nurl: ...\nsnippet: ..." × num_results
    ...
```

Add `_parse_ddg_html(html: str) -> list[dict]` and `_parse_bing_html(html: str) -> list[dict]` helpers.

**Rate limiting:** Throttle to max 1 request/sec using a module-level `_last_search_time` float.

---

## Phase 10 — Multi-Modal & Advanced Inference (v2.0)

**Goal:** Images, audio, structured output, multi-model routing, and speculative decoding.

### 10.1  Vision / Image Input (`backend/vision_manager.py`)

**What it is:** Accept image attachments in chat. Use LLaVA-style models for image understanding.

**New file:** `backend/vision_manager.py`

```python
class VisionManager:
    def __init__(self, model_manager): ...

    def encode_image(self, image_path: str) -> str:
        """Return base64-encoded image, resized to 336×336 (LLaVA input size)."""
        ...

    def is_vision_capable(self) -> bool:
        """Check if loaded model metadata indicates multimodal support."""
        ...

    def build_vision_messages(self, text: str, image_b64: str) -> list[dict]:
        """Format messages with image embedding for LLaVA models."""
        ...
```

**UI changes (`ui/chat_widget.py`):**
- Add image drag-and-drop to `ChatInput` (already supports files).
- Show thumbnail preview in input area before sending.
- If `VisionManager.is_vision_capable()` is False, show "Current model doesn't support images. Try LLaVA."

**Supported model detection:** Check GGUF key `llm.has_visual_encoder == true` or `architecture == "llava"` in `read_gguf_meta`.

**Tests:**
```python
def test_vision_manager_encode_image(tmp_path):
    from backend.vision_manager import VisionManager
    img = Image.new("RGB", (100, 100), color=(128, 0, 0))
    img_path = str(tmp_path / "test.png")
    img.save(img_path)
    vm = VisionManager(None)
    b64 = vm.encode_image(img_path)
    assert len(b64) > 100
```

---

### 10.2  Structured Output / JSON Mode (`backend/model_manager.py`)

**What it is:** Constrain model output to valid JSON matching a user-provided schema. Uses `llama_cpp` grammar-based sampling.

**Changes to `backend/model_manager.py`:**
```python
def stream_structured(
    self,
    messages: list[dict],
    json_schema: dict,
    gen_params: dict = {},
) -> Iterator[str]:
    """Stream tokens constrained to json_schema using llama-cpp grammar."""
    from llama_cpp.llama_grammar import LlamaGrammar
    grammar = LlamaGrammar.from_json_schema(json.dumps(json_schema))
    # Pass grammar= to self._model.create_chat_completion(grammar=grammar, ...)
    ...
```

**UI integration:** Add "JSON mode" toggle in effort/model popover (`ChatWidget`). When on, show a schema editor (JSON text box) below the chat input.

---

### 10.3  Audio Input / Whisper Integration (`backend/transcriber.py` upgrade)

**Current state:** `transcriber.py` exists with `TranscribeWorker`. It may use `whisper` or `faster-whisper`.

**Upgrade tasks:**

1. Add `WhisperManager` class to manage model loading/unloading (Whisper is 1.5GB — don't load unless needed).
2. Add real-time microphone transcription mode (not just file upload): ring buffer → 3-second chunks → stream partial transcripts.
3. Add voice activity detection (VAD) using `silero-vad` to avoid transcribing silence.

**New file:** `backend/vad_detector.py`

```python
class VadDetector:
    def __init__(self): ...
    def is_speech(self, audio_chunk: bytes, sample_rate: int = 16000) -> bool: ...
```

**UI changes (`ui/chat_widget.py`):**
- Microphone button in input bar (already present in some form): press-and-hold for recording, release to transcribe.
- Show waveform visualiser while recording (simple `QProgressBar` amplitude meter).

---

### 10.4  Speculative Decoding (`backend/model_manager.py`)

**What it is:** Use a small draft model (e.g., Qwen2-0.5B-Q4) to speculatively generate tokens that the main model verifies in parallel. 2–4× speedup on GPU.

**Changes to `backend/model_manager.py`:**
```python
def load_draft(self, draft_path: str, n_draft: int = 5): ...
    # Loads second Llama() as draft model
    # Sets self._draft_model

def _stream_speculative(self, messages, gen_params) -> Iterator[str]: ...
    # Implements speculative decoding loop:
    # 1. Draft model generates n_draft tokens
    # 2. Main model verifies all in one forward pass
    # 3. Accept tokens up to first disagreement, roll back rest
```

**Auto-tuner integration:** `TuneResult` gains `draft_model_path: str = ""`. `auto_tune()` recommends a draft model when VRAM > model_size × 1.3 (enough headroom for a small draft model).

---

### 10.5  Model Routing — Smart Model Selector (`backend/model_router.py`)

**What it is:** Automatically route queries to the best available model based on task type. Quick factual questions → small fast model. Code generation → code-tuned model. Long-form writing → large context model.

**New file:** `backend/model_router.py`

```python
class ModelRouter:
    TASK_TYPES = ["chat", "code", "analysis", "creative", "factual"]

    def __init__(self, model_manager_pool: dict[str, ModelManager],
                 settings_manager): ...

    def classify_task(self, message: str) -> str:
        """Classify message into one of TASK_TYPES using lightweight heuristics
           (keyword matching + optional small classifier model)."""
        ...

    def route(self, message: str) -> ModelManager:
        """Return the best ModelManager for this message."""
        ...

    def add_model(self, name: str, path: str, task_affinity: list[str]): ...
```

**UI integration (`ui/settings_dialog.py`):**
- New "Model Routing" section: list of (task type → model) mappings.
- "Auto" mode uses `classify_task`; "Manual" lets user pick per-conversation.

---

## Cross-Cutting: Infrastructure & Quality (ongoing)

### C.1  Telemetry & Crash Reporting (opt-in only)

**New file:** `backend/telemetry.py`

```python
class Telemetry:
    def __init__(self, enabled: bool, endpoint: str = ""): ...
    def track_model_load(self, model_name: str, load_time_s: float): ...
    def track_inference(self, tokens_per_sec: float, model: str): ...
    def report_crash(self, exc: Exception, context: dict): ...
```

Opt-in prompt shown once on first run: "Help improve Nexus by sending anonymous usage stats?" — stored as `telemetry.enabled` in settings. No conversation content ever sent. Local-only by default; self-hosted endpoint option.

---

### C.2  CI Pipeline Hardening

**`.github/workflows/build.yml` additions:**

1. Add `lint` job: `ruff check . && ruff format --check .` (add `ruff` to dev requirements).
2. Add `type-check` job: `mypy backend/ --ignore-missing-imports`.
3. Add Windows smoke test job: Run `pytest tests/ -k "not slow"` on windows-latest (not just ubuntu-latest).
4. Split build into three variants as CLAUDE.md requires: `Nexus-CPU.exe`, `Nexus-Vulkan.exe`, `Nexus-CUDA.exe`. Each uses a different `llama-cpp-python` wheel:
   - CPU: `llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu`
   - Vulkan: `llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/vulkan`
   - CUDA: `llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121`
5. Matrix strategy:
   ```yaml
   strategy:
     matrix:
       variant: [cpu, vulkan, cuda]
       include:
         - variant: cpu
           install_args: "--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu"
         - variant: cuda
           install_args: "--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121"
           runner: windows-latest  # CUDA build needs specific runner
   ```

---

### C.3  Performance Benchmarking Suite

**New file:** `tests/bench_inference.py`

```python
class BenchInference:
    """Run with: pytest tests/bench_inference.py -s --benchmark"""

    def bench_tokens_per_sec(self, model_path, n_tokens=100):
        """Load model, generate n_tokens, report tok/s."""
        ...

    def bench_ttft(self, model_path, prompt_tokens=512):
        """Time-to-first-token for a 512-token prompt."""
        ...
```

Integrate into CI as optional job (`workflow_dispatch` trigger with `model_path` input). Report results as PR comment using `github-actions/github-script`.

---

### C.4  Documentation Site

**New directory:** `docs/`

Files to create:
- `docs/QUICKSTART.md` — 5-minute getting started guide
- `docs/MODELS.md` — model compatibility matrix, recommended models per hardware tier
- `docs/PLUGINS.md` — plugin authoring guide with example plugin
- `docs/API.md` — local API endpoints reference (from `backend/api_server.py`)
- `docs/CONTRIBUTING.md` — setup, test, PR guidelines

Consider auto-generating API docs from FastAPI's `/docs` endpoint (openapi.json → `docs/api/openapi.json`).

---

## Versioning Plan

| Version | Phase(s) | Target Date |
|---------|----------|-------------|
| v1.0.0  | 1–5      | Shipped ✅  |
| v1.1.0  | 6        | Q1 2027     |
| v1.2.0  | 7        | Q2 2027     |
| v1.3.0  | 8        | Q3 2027     |
| v1.4.0  | 9        | Q4 2027     |
| v2.0.0  | 10       | Q2 2028     |

---

## Task Sizing Notes for Sonnet 4.6

Each numbered section above (6.1, 6.2, etc.) is calibrated as a single Sonnet 4.6 session:
- Read 3–8 existing files for context.
- Write 1–3 new files.
- Edit 2–4 existing files.
- Add 3–8 tests.
- Commit + push.

Sections with sub-tasks (10.1–10.5) can each be a session. Never attempt multiple sections in one session — they share enough state that context overflow produces subtle bugs.

**Before starting any section:** re-read `CLAUDE.md` checklist, `backend/hardware_detector.py`, and the target files listed in that section. Run existing tests first to establish a green baseline.
