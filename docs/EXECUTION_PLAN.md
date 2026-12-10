# Nexus — Phase Execution Plan

> This document is the build spec for each roadmap phase. Each task has exact file paths,
> function signatures, test criteria, and QA steps. Written for Claude Sonnet 4.5/4.6
> execution — follow tasks in order, run the QA checklist after each phase before moving on.
>
> **Design reference: Obsidian** — Local-first, user-owns-their-data, plugin architecture,
> command palette UX, vault-as-readable-files philosophy. Apply these principles throughout.

---

## How To Use This Document

1. Read `CLAUDE.md` for architecture overview and code quality checklist
2. Read `ROADMAP.md` for the product vision and success metrics
3. Execute the current phase below, task by task, in order
4. After ALL tasks in a phase: run the Phase QA Checklist at the bottom of that phase
5. Every task that creates UI must include a screenshot test or smoke test
6. Every task that creates backend logic must include unit tests in `tests/test_backend.py`
7. Commit after each numbered task (not after each subtask)
8. Run `python -m pytest tests/ -v` before every commit — all tests must pass

**Current phase: Phase 1**

---

## Phase 1 — First Impression (v1.0)

### Task 1.1: First-Run Detection & Welcome Flow

**What:** Detect first launch. Show a welcome wizard instead of the normal chat window.

**Files to create:**
- `ui/first_run_wizard.py` — QWizard with 3 pages

**Files to modify:**
- `ui/main_window.py` — Check first-run flag before showing normal UI
- `config/settings_manager.py` — Add `first_run_complete` flag

**Implementation:**

```
ui/first_run_wizard.py:

class FirstRunWizard(QWizard):
    """3-page wizard: Welcome → Hardware Scan → Model Download."""
    
    completed = Signal(str)  # emits chosen model path when done
    
    class WelcomePage(QWizardPage):
        # Title: "Welcome to Nexus"
        # Subtitle: "Your private AI assistant. Everything runs on your machine."
        # Body: 3 bullet points (private, fast, free)
        # No inputs — just Next button
    
    class HardwarePage(QWizardPage):
        # On initializePage(): run hardware_detector.detect_system() in QThread
        # Show animated scan: CPU → RAM → GPU (like a system profiler)
        # Display results: "Intel i7-12700H · 16GB RAM · RTX 3060 6GB"
        # Auto-select recommended model based on hardware:
        #   - RAM >= 32GB + VRAM >= 8GB  → "Llama 3.1 8B Q6_K" (6.6GB)
        #   - RAM >= 16GB + VRAM >= 4GB  → "Llama 3.1 8B Q4_K_M" (4.9GB)
        #   - RAM >= 16GB + no GPU       → "Llama 3.1 8B Q4_K_M" (4.9GB)
        #   - RAM >= 8GB                 → "Qwen2.5 3B Q5_K_M" (2.3GB)
        #   - RAM < 8GB                  → "Qwen2.5 1.5B Q5_K_M" (1.1GB)
        # Show: "Recommended: [model name] ([size]GB) — [why]"
        # Allow override: dropdown with 3-4 options suitable for their hardware
        # "Advanced" link opens full settings (for power users)
    
    class DownloadPage(QWizardPage):
        # On initializePage(): start model_downloader for selected model
        # Show: progress bar, download speed, ETA
        # On complete: auto-load model via _load_model_with_autotune()
        # "Skip" button to skip download (can download later)
        # On finish: set settings_manager.set("first_run_complete", True)
        # Emit completed signal with model path
```

**Modify `ui/main_window.py`:**
```python
def __init__(self, ...):
    # ... existing init ...
    if not self._sm.get("first_run_complete", False):
        QTimer.singleShot(100, self._show_first_run)
    
def _show_first_run(self):
    wizard = FirstRunWizard(self._sm, self)
    wizard.completed.connect(self._on_first_run_complete)
    wizard.exec()

def _on_first_run_complete(self, model_path: str):
    if model_path:
        self._load_model_with_autotune(model_path)
    self._update_status()
```

**Model recommendation logic** goes in a new function:
```python
# backend/model_recommender.py

RECOMMENDED_MODELS = [
    {
        "name": "Llama 3.1 8B Q6_K",
        "repo": "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF",
        "file": "Meta-Llama-3.1-8B-Instruct-Q6_K.gguf",
        "size_gb": 6.6,
        "min_ram_gb": 12,
        "min_vram_gb": 0,
        "quality_tier": "high",
        "description": "Best quality for your hardware",
    },
    # ... more entries for each tier
]

def recommend_model(hw: SystemInfo) -> list[dict]:
    """Return sorted list of models that fit this hardware, best first."""
```

**Tests to add** (`tests/test_backend.py`):
```python
class TestModelRecommender:
    def test_recommends_small_model_for_8gb_ram(self):
        # hw with 8GB RAM, no GPU → should recommend <= 3GB model
    
    def test_recommends_large_model_for_32gb_ram_with_gpu(self):
        # hw with 32GB RAM + 8GB VRAM → should recommend 6-7GB model
    
    def test_always_returns_at_least_one(self):
        # Even with 4GB RAM, should recommend something
    
    def test_models_sorted_by_quality(self):
        # Best quality first in the returned list
```

**Tests to add** (`tests/test_ui_smoke.py`):
```python
class TestFirstRunWizard:
    def test_wizard_has_three_pages(self):
    def test_welcome_page_instantiates(self):
    def test_hardware_page_instantiates(self):
    def test_download_page_instantiates(self):
```

---

### Task 1.2: Model Recommendation Engine

**What:** Backend logic to match hardware to best model. Used by first-run wizard and settings dialog.

**Files to create:**
- `backend/model_recommender.py`

**Files to modify:**
- `backend/model_downloader.py` — Add repo URLs for recommended models
- `ui/download_dialog.py` — Show "Recommended for your hardware" badge

**Implementation:**
```python
# backend/model_recommender.py

from dataclasses import dataclass
from backend.hardware_detector import SystemInfo

@dataclass
class ModelRecommendation:
    name: str
    repo_id: str           # HuggingFace repo
    filename: str          # Exact GGUF filename
    size_gb: float
    quality_tier: str      # "best", "balanced", "lightweight", "minimal"
    reason: str            # "Best quality your GPU can run"
    fits_in_ram: bool
    fits_in_vram: bool
    estimated_tokens_per_sec: float  # rough estimate

# Model catalog — update this list as new models release
CATALOG = [...]

def recommend(hw: SystemInfo, top_n: int = 4) -> list[ModelRecommendation]:
    """Return up to top_n models ranked by quality that fit this hardware."""
    ram_gb = (hw.ram_available_mb or hw.ram_total_mb) / 1024
    vram_mb = hw.gpus[hw.recommended_gpu_index].vram_mb if hw.gpus else 0
    
    candidates = []
    for model in CATALOG:
        fits_ram = model.size_gb * 1.3 < ram_gb  # 30% overhead for KV cache
        fits_vram = model.size_gb * 1024 < vram_mb * 0.85 if vram_mb else True
        # Score: quality_weight * quality + speed_weight * estimated_tps
        # ...
    return sorted(candidates, key=lambda m: m.score, reverse=True)[:top_n]
```

---

### Task 1.3: System Tray Integration

**What:** Nexus minimizes to system tray. Tray icon shows status (idle/generating). Tray menu has quick actions.

**Files to create:**
- `ui/tray_icon.py`

**Files to modify:**
- `ui/main_window.py` — Override closeEvent, add tray
- `main.py` — Keep app alive when window is hidden

**Implementation:**
```python
# ui/tray_icon.py

class NexusTrayIcon(QSystemTrayIcon):
    show_requested = Signal()
    quit_requested = Signal()
    new_chat_requested = Signal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setIcon(...)  # Use app_icon.create_icon()
        self.setToolTip("Nexus — AI Assistant")
        self._build_menu()
        self.activated.connect(self._on_activated)
    
    def _build_menu(self):
        menu = QMenu()
        menu.addAction("Open Nexus", self.show_requested.emit)
        menu.addAction("New Chat", self.new_chat_requested.emit)
        menu.addSeparator()
        # Status line: "Model: Llama 3.1 8B" or "No model loaded"
        self._status_action = menu.addAction("")
        self._status_action.setEnabled(False)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_requested.emit)
        self.setContextMenu(menu)
    
    def set_status(self, text: str):
        self._status_action.setText(text)
    
    def set_generating(self, generating: bool):
        # Change icon to show activity (optional: animated icon)
        self.setToolTip("Nexus — Generating..." if generating else "Nexus — Ready")
    
    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:  # single click
            self.show_requested.emit()
```

**Modify `ui/main_window.py`:**
```python
def __init__(self, ...):
    # ... existing init ...
    self._tray = NexusTrayIcon(self)
    self._tray.show_requested.connect(self._show_from_tray)
    self._tray.quit_requested.connect(self._quit_app)
    self._tray.new_chat_requested.connect(self._new_chat)
    self._tray.show()

def closeEvent(self, event):
    if self._sm.get("minimize_to_tray", True):
        event.ignore()
        self.hide()
        self._tray.showMessage("Nexus", "Running in background", QSystemTrayIcon.Information, 2000)
    else:
        self._save_current()
        self._mcpm.disconnect_all()
        super().closeEvent(event)

def _show_from_tray(self):
    self.show()
    self.raise_()
    self.activateWindow()

def _quit_app(self):
    self._save_current()
    self._mcpm.disconnect_all()
    QApplication.instance().quit()
```

**Tests:**
```python
class TestTrayIcon:
    def test_tray_instantiates(self):
    def test_tray_has_menu(self):
    def test_status_updates(self):
```

---

### Task 1.4: OOM Protection & Error Recovery

**What:** Detect when model load or inference will exceed available memory. Graceful recovery instead of crash.

**Files to create:**
- `backend/memory_guard.py`

**Files to modify:**
- `backend/model_manager.py` — Wrap load() with memory check
- `backend/auto_tuner.py` — Add `estimate_total_memory_mb()` function
- `ui/main_window.py` — Show recovery dialog on OOM

**Implementation:**
```python
# backend/memory_guard.py

import psutil

def check_before_load(model_size_mb: int, n_ctx: int, n_gpu_layers: int,
                       block_count: int, embedding_dim: int) -> dict:
    """Check if loading this model is safe. Returns {safe: bool, reason: str, suggestion: str}."""
    available_ram = psutil.virtual_memory().available / (1024 * 1024)
    
    # Estimate total memory: model weights (mmap so partial) + KV cache + overhead
    kv_cache_mb = (2 * block_count * embedding_dim * n_ctx * 2) / (1024 * 1024)
    # With mmap, only active pages use RAM, but KV cache is fully resident
    estimated_active_mb = kv_cache_mb + 500  # 500MB baseline overhead
    
    if n_gpu_layers == 0:
        # CPU-only: model weights compete for RAM (mmap helps but still pressure)
        estimated_active_mb += model_size_mb * 0.3  # ~30% of model active at once with mmap
    
    headroom = available_ram - estimated_active_mb
    
    if headroom < 1024:  # Less than 1GB free after load
        suggestion = ""
        if n_ctx > 4096:
            suggestion = f"Try reducing context from {n_ctx} to 4096"
        else:
            suggestion = "Try a smaller model (Q4 instead of Q6, or fewer parameters)"
        return {"safe": False, "reason": f"Estimated {estimated_active_mb:.0f}MB needed, only {available_ram:.0f}MB available", "suggestion": suggestion}
    
    return {"safe": True, "reason": "", "suggestion": ""}

def monitor_during_inference() -> bool:
    """Call periodically during inference. Returns True if memory is critically low."""
    mem = psutil.virtual_memory()
    return mem.percent > 95
```

**Tests:**
```python
class TestMemoryGuard:
    def test_safe_with_plenty_of_ram(self):
    def test_unsafe_with_low_ram(self):
    def test_suggests_lower_context(self):
    def test_suggests_smaller_model(self):
    def test_monitor_returns_bool(self):
```

---

### Task 1.5: Light Theme & Theme Toggle

**What:** Add a light theme. Toggle in settings and tray menu. Auto-detect Windows theme preference.

**Files to modify:**
- `ui/theme.py` — Add `stylesheet_light()` function alongside existing `stylesheet()`
- `ui/settings_dialog.py` — Add theme dropdown (Dark / Light / System)
- `ui/main_window.py` — Apply theme on change
- `ui/tray_icon.py` — Add "Toggle Theme" to tray menu

**Implementation:**

The light theme should use the same zinc palette philosophy but inverted:
- Background: #fafafa → #ffffff
- Text: #18181b → #09090b  
- Borders: #e4e4e7
- Code blocks: #f4f4f5 background
- Accent: same user-configurable color

```python
# ui/theme.py — add:

def stylesheet_light(accent: str = "#2563eb") -> str:
    """Light theme stylesheet. Same structure as dark, inverted palette."""
    return f"""
    QMainWindow {{ background: #fafafa; color: #18181b; }}
    /* ... full light theme ... */
    """

def get_system_theme() -> str:
    """Detect Windows dark/light mode from registry."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
            r"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize")
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if value == 1 else "dark"
    except Exception:
        return "dark"
```

---

### Task 1.6: Conversation Search

**What:** Ctrl+F searches across all conversations by content. Results show conversation title + matching snippet.

**Files to create:**
- `ui/search_dialog.py` — QDialog with search input + results list

**Files to modify:**
- `ui/sidebar.py` — Wire search button/shortcut
- `config/settings_manager.py` — Search function across saved conversations

**Implementation:**
```python
# ui/search_dialog.py

class SearchDialog(QDialog):
    conversation_selected = Signal(str)  # conv_id
    
    def __init__(self, settings_manager, parent=None):
        # Floating dialog, no title bar, appears near top of window
        # Input: QLineEdit with placeholder "Search conversations..."
        # Results: QListWidget showing matches as:
        #   [Conv Title]
        #   ...matched text snippet with [highlight]...
        # Debounce search by 200ms as user types
        # Enter on result opens that conversation
        # Escape closes
    
    def _search(self, query: str):
        # Load all conversations from settings_manager
        # Search title + all message content (case-insensitive)
        # Return matches with surrounding context (±50 chars)
        # Limit to 20 results
```

---

### Task 1.7: Drag-and-Drop Model Loading

**What:** Drag a .gguf file onto the Nexus window to load it.

**Files to modify:**
- `ui/main_window.py` — Accept drops, handle .gguf files

**Implementation:**
```python
# In MainWindow:

def __init__(self, ...):
    # ... existing ...
    self.setAcceptDrops(True)

def dragEnterEvent(self, event):
    if event.mimeData().hasUrls():
        for url in event.mimeData().urls():
            if url.toLocalFile().lower().endswith('.gguf'):
                event.acceptProposedAction()
                return

def dropEvent(self, event):
    for url in event.mimeData().urls():
        path = url.toLocalFile()
        if path.lower().endswith('.gguf'):
            reply = QMessageBox.question(self, "Load Model",
                f"Load {Path(path).name}?",
                QMessageBox.Yes | QMessageBox.No)
            if reply == QMessageBox.Yes:
                self._load_model_with_autotune(path)
            break
```

---

### Phase 1 QA Checklist

Run ALL of these after completing all Phase 1 tasks. Every item must pass.

```
## Automated Tests
- [ ] `python -m pytest tests/test_backend.py -v` — ALL pass
- [ ] `python -m pytest tests/test_ui_smoke.py -v` — ALL pass (on Windows with PySide6)
- [ ] No new warnings or deprecation notices in test output

## First-Run Wizard
- [ ] Fresh install (delete settings.json) → wizard appears automatically
- [ ] Hardware scan completes without errors on: Intel CPU, AMD CPU, NVIDIA GPU, Intel iGPU, no GPU
- [ ] Model recommendation makes sense for the detected hardware
- [ ] Model download works: progress bar updates, ETA shown, file saves correctly
- [ ] After download: model auto-loads, chat is immediately usable
- [ ] "Skip" on download page works — lands on empty chat with "No model loaded" status
- [ ] Wizard does NOT appear on second launch
- [ ] Settings → "Re-run setup wizard" button works

## System Tray
- [ ] Tray icon appears on launch
- [ ] Clicking X minimizes to tray (does not quit)
- [ ] Tray icon single-click restores window
- [ ] Right-click tray → "Open Nexus" works
- [ ] Right-click tray → "New Chat" works
- [ ] Right-click tray → "Quit" actually quits
- [ ] Tray tooltip shows model name when loaded
- [ ] Tray tooltip shows "Generating..." during inference

## Error Recovery
- [ ] Load a model that's too large for RAM → shows warning BEFORE attempting load
- [ ] Load a corrupted .gguf → shows error message, app stays usable
- [ ] Pull ethernet during model download → shows error, allows retry
- [ ] Delete KV cache files while app is running → no crash, regenerates on next use

## Theme
- [ ] Dark theme: all text readable, no white-on-white or invisible elements
- [ ] Light theme: all text readable, code blocks still have contrast
- [ ] Theme toggle in settings takes effect immediately
- [ ] "System" theme matches Windows dark/light mode setting
- [ ] Theme preference persists across restarts

## Search
- [ ] Ctrl+F opens search from anywhere in the app
- [ ] Search finds text inside message content (not just titles)
- [ ] Clicking a result opens that conversation and scrolls to the match
- [ ] Empty search shows nothing (no crash)
- [ ] Search with no results shows "No results" message

## Drag & Drop
- [ ] Drag .gguf file onto window → confirmation dialog → loads model
- [ ] Drag non-.gguf file → ignored (no crash)
- [ ] Drag .gguf while model is generating → queued or rejected with message

## Existing Features (Regression)
- [ ] All features from tests/QA_CHECKLIST.md still work
- [ ] Model loading with auto-tune still works
- [ ] Chat streaming still works with debounced rendering
- [ ] Conversation branching still works
- [ ] Import/export still works
- [ ] All 3 CI builds (CPU, Vulkan, CUDA) pass
```

---

## Phase 2 — Always There (v1.5)

### Task 2.1: Global Hotkey System

**What:** Register a system-wide hotkey (default: Alt+Space) that works from any app. Opens a floating input bar.

**Obsidian parallel:** Command palette (Ctrl+P) — instant access to any action.

**Files to create:**
- `backend/hotkey_manager.py` — System-wide hotkey registration (Windows API)
- `ui/quick_bar.py` — Floating, frameless input bar

**Implementation:**
```python
# backend/hotkey_manager.py
# Use ctypes to call RegisterHotKey / UnregisterHotKey from user32.dll
# This is the Windows-native way — no external dependencies needed.

import ctypes
import ctypes.wintypes
from PySide6.QtCore import QThread, Signal

class HotkeyManager(QThread):
    """Listens for system-wide hotkey in a background thread."""
    triggered = Signal()
    
    MOD_ALT = 0x0001
    MOD_CTRL = 0x0002
    MOD_SHIFT = 0x0004
    VK_SPACE = 0x20
    
    def __init__(self, modifier=MOD_ALT, key=VK_SPACE):
        super().__init__()
        self._modifier = modifier
        self._key = key
        self._running = True
    
    def run(self):
        user32 = ctypes.windll.user32
        HOTKEY_ID = 1
        if not user32.RegisterHotKey(None, HOTKEY_ID, self._modifier, self._key):
            return  # Failed to register — another app has this hotkey
        
        msg = ctypes.wintypes.MSG()
        while self._running:
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0312:  # WM_HOTKEY
                    self.triggered.emit()
        
        user32.UnregisterHotKey(None, HOTKEY_ID)
    
    def stop(self):
        self._running = False
```

```python
# ui/quick_bar.py

class QuickBar(QFrame):
    """Floating input bar that appears on hotkey. Like Spotlight/Raycast/Obsidian command palette."""
    
    query_submitted = Signal(str)  # user typed a question
    action_selected = Signal(str)  # user picked a quick action
    dismissed = Signal()
    
    def __init__(self, parent=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(680)
        # Centered on screen, near top (like Spotlight)
        
        # Layout:
        # ┌──────────────────────────────────────────┐
        # │ 🔍 Ask Nexus anything...            [Esc] │
        # ├──────────────────────────────────────────┤
        # │ Quick actions (shown when input empty):   │
        # │   📋 Summarize clipboard                  │
        # │   🔄 Translate clipboard                  │
        # │   ✏️  Fix grammar                          │
        # │   💻 Explain code                         │
        # ├──────────────────────────────────────────┤
        # │ Recent conversations (fuzzy filtered):    │
        # │   > "Database schema discussion"          │
        # │   > "Python async tutorial"               │
        # └──────────────────────────────────────────┘
        
        # Input: QLineEdit, large font, full width
        # As user types: fuzzy-filter quick actions + conversation titles
        # Enter: submit as new chat message (opens main window with response)
        # Escape: dismiss
        # Tab: cycle through suggestions
        # Clipboard detection: if clipboard has text, show "Ask about: [preview]"
    
    def show_at_center(self):
        """Position at center-top of primary screen."""
        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - self.width()) // 2
        y = screen.height() // 4  # 25% from top
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self._input.setFocus()
        self._detect_clipboard()
    
    def _detect_clipboard(self):
        """If clipboard has text, pre-fill context."""
        clip = QApplication.clipboard().text()
        if clip and len(clip) < 500:
            self._context_label.setText(f"Clipboard: {clip[:80]}...")
            self._context_label.setVisible(True)
```

**Tests:**
```python
class TestQuickBar:
    def test_instantiates(self):
    def test_has_input_field(self):
    def test_escape_dismisses(self):
    def test_clipboard_detection(self):

class TestHotkeyManager:
    # Can only test on Windows — skip on Linux CI
    def test_instantiates(self):
```

---

### Task 2.2: Right-Click Context Menu (Windows Shell Extension)

**What:** Add "Ask Nexus" to the Windows right-click menu for selected text.

**Note:** This requires either a COM shell extension (complex, C++) or a simpler approach using
a background process that monitors for a secondary hotkey after text selection.

**Recommended approach:** Use a simpler hotkey-based approach first:
- `Ctrl+Shift+N` after selecting text → sends selected text to Nexus quick bar
- Uses the Windows clipboard (user selects text, presses hotkey, Nexus reads clipboard)
- Phase 5 can add the actual shell extension if needed

**Files to modify:**
- `backend/hotkey_manager.py` — Register second hotkey for "ask about selection"
- `ui/quick_bar.py` — Accept text from clipboard with intent "ask about this"

---

### Task 2.3: Screenshot Capture & OCR

**What:** Hotkey to capture a screen region, OCR it, and ask about it.

**Files to create:**
- `backend/screen_capture.py` — Region selection overlay + capture
- `backend/ocr_engine.py` — Local OCR (Tesseract or Windows.Media.Ocr)

**Implementation:**
```python
# backend/screen_capture.py

class ScreenCapture(QWidget):
    """Full-screen overlay for region selection. Like Snipping Tool."""
    captured = Signal(QPixmap)
    
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowState(Qt.WindowFullScreen)
        self.setCursor(Qt.CrossCursor)
        # Mouse down: start selection
        # Mouse move: draw rectangle
        # Mouse up: capture region, emit signal, close overlay


# backend/ocr_engine.py

def ocr_image(pixmap_or_path) -> str:
    """Extract text from image. Tries Windows OCR API first, falls back to pytesseract."""
    # Try 1: Windows.Media.Ocr (built into Windows 10+, no install needed)
    try:
        # Use winrt to access Windows.Media.Ocr.OcrEngine
        ...
    except ImportError:
        pass
    
    # Try 2: pytesseract (if installed)
    try:
        import pytesseract
        return pytesseract.image_to_string(image)
    except ImportError:
        pass
    
    return ""  # No OCR available
```

---

### Task 2.4: Quick Actions System

**What:** Pre-built actions that work on clipboard/selected text. Shown in quick bar.

**Files to create:**
- `backend/quick_actions.py` — Action definitions and execution

**Implementation:**
```python
# backend/quick_actions.py

@dataclass
class QuickAction:
    id: str
    label: str
    icon: str
    system_prompt: str
    user_template: str  # {text} is replaced with clipboard/selection

BUILT_IN_ACTIONS = [
    QuickAction("summarize", "Summarize", "📋",
        "You are a concise summarizer.",
        "Summarize this in 2-3 sentences:\n\n{text}"),
    QuickAction("translate", "Translate to English", "🔄",
        "You are a translator. Translate to English. Output only the translation.",
        "{text}"),
    QuickAction("fix_grammar", "Fix Grammar", "✏️",
        "Fix grammar and spelling. Output only the corrected text.",
        "{text}"),
    QuickAction("explain_code", "Explain Code", "💻",
        "Explain this code clearly and concisely.",
        "Explain this code:\n\n```\n{text}\n```"),
    QuickAction("eli5", "Explain Simply", "💡",
        "Explain like I'm 5 years old. Use simple words and analogies.",
        "Explain this simply:\n\n{text}"),
]

def execute_action(action: QuickAction, text: str, model_manager) -> str:
    """Run a quick action and return the result."""
    messages = [
        {"role": "system", "content": action.system_prompt},
        {"role": "user", "content": action.user_template.replace("{text}", text)},
    ]
    return model_manager.complete(messages, {"max_tokens": 1024, "temperature": 0.3})
```

---

### Phase 2 QA Checklist

```
## Automated Tests
- [ ] All existing tests pass
- [ ] New hotkey/quick bar/OCR tests pass

## Global Hotkey
- [ ] Alt+Space opens quick bar from any application
- [ ] Quick bar appears centered near top of primary monitor
- [ ] Quick bar appears within 200ms of hotkey press
- [ ] Typing a question + Enter: opens main window with response
- [ ] Escape dismisses quick bar
- [ ] Alt+Space while quick bar is open: dismisses it (toggle behavior)
- [ ] Hotkey works while Nexus is minimized to tray
- [ ] Hotkey configurable in settings

## Quick Bar UX
- [ ] Empty input shows quick actions list
- [ ] Typing filters quick actions + recent conversations
- [ ] Tab cycles through suggestions
- [ ] Clipboard text detected and shown as context
- [ ] Long clipboard text truncated with "..." (no overflow)

## Quick Actions
- [ ] "Summarize clipboard" works with text in clipboard
- [ ] "Translate" works with foreign language text
- [ ] "Fix grammar" corrects obvious errors
- [ ] "Explain code" gives useful explanation
- [ ] Results appear in a popup near the quick bar (not full app switch)
- [ ] "Copy result" button works

## Screenshot & OCR
- [ ] Screenshot hotkey opens region selector
- [ ] Region selector overlay covers full screen
- [ ] After capture: OCR extracts text, opens quick bar with text as context
- [ ] OCR works with English text in screenshots
- [ ] Non-text screenshots: "What is this?" prompt pre-filled

## Context Menu
- [ ] Ctrl+Shift+N after selecting text: opens quick bar with selected text
- [ ] Works in: Notepad, browser, VS Code, Word

## Regression
- [ ] All Phase 1 features still work
- [ ] First-run wizard still works
- [ ] Tray icon still works
- [ ] Model loading/chat/branching unaffected
```

---

## Phase 3 — It Knows Me (v2.0)

### Task 3.1: Memory Vault (Obsidian-inspired)

**What:** Persistent memory stored as readable markdown files in `~/.nexus/memory/`. User can browse, edit, delete memory files directly — just like an Obsidian vault.

**Key design decision (from Obsidian):** Memory is plain markdown files. If the user uninstalls Nexus, their memories survive as readable text. No proprietary format, no hidden database.

**Files to create:**
- `backend/memory_vault.py` — Memory storage, retrieval, and search
- `backend/memory_extractor.py` — Extract facts from conversations
- `ui/memory_panel.py` — Sidebar panel to browse/edit memories

**Implementation:**
```python
# backend/memory_vault.py

class MemoryVault:
    """Obsidian-style vault of memories as markdown files.
    
    Directory structure:
    ~/.nexus/memory/
      preferences.md     — "Prefers Python over JS", "Likes concise answers"
      people.md           — "Sarah — colleague, works on backend"
      projects.md         — "Startup called Nexus — local AI app for Windows"
      facts.md            — "Lives in [city]", "Uses VS Code"
      style.md            — "Writing style: direct, technical, no fluff"
      custom/             — User-created memory files
    """
    
    def __init__(self, vault_path: str = None):
        self.path = Path(vault_path or Path.home() / ".nexus" / "memory")
        self.path.mkdir(parents=True, exist_ok=True)
        self._ensure_default_files()
    
    def remember(self, category: str, fact: str, source_conv_id: str = ""):
        """Add a memory to the appropriate file."""
        # Append to the category's .md file
        # Format: "- {fact}  <!-- from conv:{source_conv_id} {date} -->"
        # Dedup: check if similar fact already exists (fuzzy match)
    
    def recall(self, query: str, top_k: int = 5) -> list[str]:
        """Find relevant memories for a query. Simple keyword match first,
        can upgrade to embeddings in Phase 4."""
        # Read all .md files, split into individual facts
        # Score by keyword overlap with query
        # Return top_k most relevant
    
    def get_context_prompt(self, query: str) -> str:
        """Build a system prompt injection with relevant memories."""
        memories = self.recall(query)
        if not memories:
            return ""
        return "What you know about this user:\n" + "\n".join(f"- {m}" for m in memories)
    
    def forget(self, fact: str):
        """Remove a specific memory."""
    
    def wipe(self):
        """Delete all memories. One button, no confirmation chain."""


# backend/memory_extractor.py

class MemoryExtractor:
    """Extract memorable facts from conversations using the loaded model."""
    
    EXTRACTION_PROMPT = """Analyze this conversation and extract facts worth remembering about the user.
    Categories: preferences, people, projects, facts, style.
    Output as JSON: [{"category": "...", "fact": "..."}]
    Only extract clear, specific facts. Skip greetings and generic statements.
    If nothing worth remembering, return [].
    
    Conversation:
    {conversation}"""
    
    def extract(self, messages: list, model_manager) -> list[dict]:
        """Run extraction on a conversation. Called after conversation ends."""
```

**Integration with chat** (`ui/chat_widget.py`):
```python
# In _send(), after building messages:
memory_context = self._memory_vault.get_context_prompt(text)
if memory_context:
    # Inject as system message (after any existing system prompt)
    final_messages = inject_memory_context(final_messages, memory_context)

# In _on_finished(), after saving conversation:
# Queue memory extraction (background, not blocking)
QTimer.singleShot(1000, lambda: self._extract_memories(new_messages))
```

---

### Task 3.2: Memory Panel UI

**What:** Sidebar panel (or dialog) to browse, search, edit, and delete memories.

**Obsidian parallel:** File explorer + backlinks panel.

```python
# ui/memory_panel.py

class MemoryPanel(QWidget):
    """Panel showing all memories, organized by category.
    
    Layout:
    ┌─────────────────────────┐
    │ 🧠 Memory          [⚙]  │
    │ ┌─────────────────────┐ │
    │ │ 🔍 Search memories   │ │
    │ └─────────────────────┘ │
    │                         │
    │ ▼ Preferences (12)      │
    │   • Prefers Python      │
    │   • Likes concise ans.. │
    │   • Uses VS Code        │
    │                         │
    │ ▼ Projects (3)          │
    │   • Nexus — local AI..  │
    │   • Website redesign    │
    │                         │
    │ ▼ People (5)            │
    │   • Sarah — backend..   │
    │                         │
    │ [Open Vault Folder]     │
    │ [Clear All Memory]      │
    └─────────────────────────┘
    
    - Click a memory to edit inline
    - Right-click to delete
    - "Open Vault Folder" opens ~/.nexus/memory/ in Explorer
    - User can edit .md files directly — changes reflected on next load
    """
```

---

### Task 3.3: Conversation Summaries & Cross-Chat Search

**What:** Auto-summarize conversations on close. Enable semantic search across all past chats.

**Files to create:**
- `backend/conversation_index.py` — Summary generation + search index

**Implementation:**
```python
# backend/conversation_index.py

class ConversationIndex:
    """Maintains searchable summaries of all conversations."""
    
    def __init__(self, index_path: str = None):
        self.path = Path(index_path or Path.home() / ".nexus" / "index")
        self.path.mkdir(parents=True, exist_ok=True)
    
    def summarize_conversation(self, conv: dict, model_manager) -> str:
        """Generate a 2-3 sentence summary. Called when conversation goes idle."""
    
    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Search across all conversation summaries. Returns [{conv_id, title, summary, relevance}]."""
    
    def suggest_related(self, conv: dict) -> list[dict]:
        """Find conversations related to the current one."""
```

---

### Phase 3 QA Checklist

```
## Automated Tests
- [ ] All existing tests pass
- [ ] Memory vault CRUD tests pass
- [ ] Memory extraction tests pass (with mock model)
- [ ] Conversation index tests pass

## Memory
- [ ] After 5+ conversations: memories appear in Memory panel
- [ ] Memories are relevant (not "user said hello")
- [ ] "Remember that I prefer Python" → appears in preferences
- [ ] "Forget that" → memory removed
- [ ] Memory injected into new conversations contextually
- [ ] Memory files are readable markdown in ~/.nexus/memory/
- [ ] Editing a .md file directly in Notepad → reflected in Nexus on reload
- [ ] "Clear All Memory" wipes everything with single confirmation
- [ ] Memory panel search works
- [ ] Memory panel edit/delete works

## Conversation Intelligence
- [ ] Conversations auto-summarized after going idle
- [ ] Cross-conversation search finds content across all chats
- [ ] "Related conversations" suggestions are relevant
- [ ] Search results clickable → opens conversation

## Regression
- [ ] All Phase 1 and Phase 2 features work
- [ ] Memory doesn't slow down chat (extraction is async)
- [ ] Large memory vault (500+ entries) doesn't slow startup
```

---

## Phase 3.5 — Sync Across Devices (v2.1)

### Task 3.5.1: Portable Data Layer

**What:** Ensure all Nexus user data lives in `~/.nexus/` as portable, human-readable files
with a clear separation between synced data and device-specific data.

**Files to create:**
- `backend/data_manifest.py` — Defines the portable data layout and generates `.gitignore`
- `backend/vault_exporter.py` — Export/import entire vault as zip

**Files to modify:**
- `config/settings_manager.py` — Ensure settings write to `~/.nexus/settings/`
- `backend/conversation_store.py` — Ensure conversations write to `~/.nexus/conversations/`

**Implementation:**

```python
# backend/data_manifest.py

from dataclasses import dataclass
from pathlib import Path

@dataclass
class NexusDataLayout:
    """Defines the ~/.nexus/ directory structure.
    
    Synced (portable across devices):
      conversations/   — JSON files, one per conversation
      memory/          — Markdown files, Obsidian-compatible
      settings/        — JSON config files
      model_configs/   — Model parameter presets (not model files)
      profiles/        — User profiles (work/personal/creative)
      prompts/         — Custom system prompts
    
    Device-specific (NOT synced):
      models/          — GGUF model files (3-7GB each)
      cache/           — KV cache, temp files
      index/           — Vector DB, file index
      logs/            — Error logs, debug output
    """
    
    SYNCED_DIRS = [
        "conversations", "memory", "settings",
        "model_configs", "profiles", "prompts",
    ]
    
    DEVICE_DIRS = ["models", "cache", "index", "logs"]
    
    @staticmethod
    def gitignore_content() -> str:
        return "\n".join([
            "# Device-specific — NOT synced",
            "models/",
            "cache/",
            "index/",
            "logs/",
            "",
            "# Large/binary files",
            "*.gguf",
            "*.bin",
            "*.db",
            "*.db-wal",
            "*.db-shm",
            "",
            "# OS files",
            ".DS_Store",
            "Thumbs.db",
            "desktop.ini",
        ])
    
    @staticmethod
    def device_id_path() -> Path:
        return Path.home() / ".nexus" / ".device_id"
```

```python
# backend/vault_exporter.py

import json, zipfile, shutil
from pathlib import Path
from datetime import datetime
from backend.data_manifest import NexusDataLayout

class VaultExporter:
    """Export/import the entire synced vault as a .nexus-backup zip."""
    
    def __init__(self, nexus_dir: Path | None = None):
        self._root = nexus_dir or (Path.home() / ".nexus")
    
    def export_vault(self, output_path: Path) -> Path:
        """Export all synced data to a zip file."""
        manifest = {"exported_at": datetime.utcnow().isoformat(),
                     "version": "1.0",
                     "device_id": self._read_device_id()}
        
        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            for dir_name in NexusDataLayout.SYNCED_DIRS:
                dir_path = self._root / dir_name
                if dir_path.exists():
                    for file in dir_path.rglob("*"):
                        if file.is_file():
                            zf.write(file, f"{dir_name}/{file.relative_to(dir_path)}")
        return output_path
    
    def import_vault(self, zip_path: Path, merge: bool = True) -> dict:
        """Import vault from zip. merge=True appends conversations, merge=False overwrites."""
        stats = {"conversations": 0, "memory": 0, "settings": 0}
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                if name == "manifest.json":
                    continue
                target = self._root / name
                if merge and target.exists() and name.startswith("conversations/"):
                    continue  # Don't overwrite existing conversations in merge mode
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(name))
                category = name.split("/")[0]
                if category in stats:
                    stats[category] += 1
        return stats
    
    def _read_device_id(self) -> str:
        path = NexusDataLayout.device_id_path()
        if path.exists():
            return path.read_text().strip()
        return "unknown"
```

**Tests:**
```python
class TestDataManifest:
    def test_synced_dirs_defined(self):
        assert "conversations" in NexusDataLayout.SYNCED_DIRS
        assert "memory" in NexusDataLayout.SYNCED_DIRS
    
    def test_device_dirs_not_in_synced(self):
        for d in NexusDataLayout.DEVICE_DIRS:
            assert d not in NexusDataLayout.SYNCED_DIRS
    
    def test_gitignore_excludes_models(self):
        content = NexusDataLayout.gitignore_content()
        assert "models/" in content
        assert "*.gguf" in content

class TestVaultExporter:
    def test_export_creates_zip(self, tmp_path):
        nexus = tmp_path / ".nexus"
        (nexus / "conversations").mkdir(parents=True)
        (nexus / "conversations" / "chat1.json").write_text('{"id": "1"}')
        
        exporter = VaultExporter(nexus)
        out = exporter.export_vault(tmp_path / "backup.zip")
        assert out.exists()
        
        with zipfile.ZipFile(out) as zf:
            assert "conversations/chat1.json" in zf.namelist()
            assert "manifest.json" in zf.namelist()
    
    def test_import_merge_preserves_existing(self, tmp_path):
        # Setup: existing conversation
        nexus = tmp_path / ".nexus"
        (nexus / "conversations").mkdir(parents=True)
        (nexus / "conversations" / "existing.json").write_text('{"id": "local"}')
        
        # Create zip with same filename
        zip_path = tmp_path / "backup.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("manifest.json", '{"version": "1.0"}')
            zf.writestr("conversations/existing.json", '{"id": "remote"}')
        
        exporter = VaultExporter(nexus)
        exporter.import_vault(zip_path, merge=True)
        
        # Original preserved in merge mode
        content = json.loads((nexus / "conversations" / "existing.json").read_text())
        assert content["id"] == "local"
```

---

### Task 3.5.2: Git Sync Engine

**What:** Background git sync that auto-commits and pushes/pulls Nexus data
to a user's private repository. The core sync mechanism.

**Files to create:**
- `backend/git_sync.py` — Git sync engine (commit, push, pull, conflict resolution)
- `backend/sync_manager.py` — Orchestrates sync timing and state

**Files to modify:**
- `config/settings_manager.py` — Add sync settings (repo URL, enabled, interval)

**Implementation:**

```python
# backend/git_sync.py

import subprocess, json, uuid
from pathlib import Path
from enum import Enum
from dataclasses import dataclass
from datetime import datetime

class SyncStatus(Enum):
    IDLE = "idle"
    SYNCING = "syncing"
    SYNCED = "synced"
    CONFLICT = "conflict"
    ERROR = "error"
    OFFLINE = "offline"

@dataclass
class SyncResult:
    status: SyncStatus
    pushed: int = 0       # files pushed
    pulled: int = 0       # files pulled
    conflicts: list = None  # list of conflicted file paths
    error: str = ""

class GitSync:
    """Git-based sync for ~/.nexus/ data directory.
    
    Design: Nexus data dir IS the git repo. Synced dirs are tracked,
    device-specific dirs are gitignored. Each device commits with its
    device ID in the commit message for traceability.
    """
    
    def __init__(self, nexus_dir: Path | None = None):
        self._root = nexus_dir or (Path.home() / ".nexus")
        self._device_id = self._get_or_create_device_id()
    
    def init_repo(self, remote_url: str) -> bool:
        """Initialize git repo in ~/.nexus/ and set remote."""
        if not (self._root / ".git").exists():
            self._git("init")
            self._write_gitignore()
        
        # Set remote
        remotes = self._git("remote").strip()
        if "origin" in remotes:
            self._git("remote", "set-url", "origin", remote_url)
        else:
            self._git("remote", "add", "origin", remote_url)
        
        # Try initial pull (repo may already have data from another device)
        try:
            self._git("fetch", "origin")
            self._git("checkout", "-b", "main", "--track", "origin/main")
        except subprocess.CalledProcessError:
            pass  # Fresh repo, nothing to pull
        
        return True
    
    def sync(self) -> SyncResult:
        """Full sync cycle: commit local changes, pull remote, push."""
        try:
            # 1. Stage and commit local changes
            self._git("add", "-A")
            status = self._git("status", "--porcelain").strip()
            if status:
                msg = f"auto-sync from {self._device_id[:8]} at {datetime.utcnow().isoformat()}"
                self._git("commit", "-m", msg)
            
            # 2. Pull remote changes (rebase to keep history clean)
            try:
                self._git("pull", "--rebase", "origin", "main")
            except subprocess.CalledProcessError:
                # Rebase conflict — try to resolve automatically
                conflicts = self._detect_conflicts()
                if conflicts:
                    return self._auto_resolve_conflicts(conflicts)
            
            # 3. Push local commits
            result = self._git("push", "origin", "main")
            
            return SyncResult(status=SyncStatus.SYNCED)
        
        except subprocess.CalledProcessError as e:
            if "Could not resolve host" in str(e) or "Connection refused" in str(e):
                return SyncResult(status=SyncStatus.OFFLINE, error="No network")
            return SyncResult(status=SyncStatus.ERROR, error=str(e))
    
    def _auto_resolve_conflicts(self, conflicts: list[str]) -> SyncResult:
        """Auto-resolve conflicts based on file type.
        
        Strategy:
        - conversations/*.json → keep both (rename remote copy with device suffix)
        - settings/*.json → keep local (last-write-wins for settings)
        - memory/*.md → attempt 3-way merge, flag if ambiguous
        """
        unresolved = []
        for path in conflicts:
            if path.startswith("conversations/"):
                # Both versions are valid — keep both
                self._git("checkout", "--ours", path)
                self._git("add", path)
            elif path.startswith("settings/"):
                # Local settings win (device-specific preferences)
                self._git("checkout", "--ours", path)
                self._git("add", path)
            else:
                # Memory and other files — flag for manual resolution
                unresolved.append(path)
        
        if not unresolved:
            self._git("rebase", "--continue")
            return SyncResult(status=SyncStatus.SYNCED)
        
        self._git("rebase", "--abort")
        return SyncResult(status=SyncStatus.CONFLICT, conflicts=unresolved)
    
    def _detect_conflicts(self) -> list[str]:
        output = self._git("diff", "--name-only", "--diff-filter=U")
        return [f.strip() for f in output.splitlines() if f.strip()]
    
    def _get_or_create_device_id(self) -> str:
        path = self._root / ".device_id"
        if path.exists():
            return path.read_text().strip()
        device_id = f"nexus-{uuid.uuid4().hex[:12]}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(device_id)
        return device_id
    
    def _write_gitignore(self):
        from backend.data_manifest import NexusDataLayout
        (self._root / ".gitignore").write_text(NexusDataLayout.gitignore_content())
    
    def _git(self, *args) -> str:
        result = subprocess.run(
            ["git"] + list(args),
            cwd=self._root, capture_output=True, text=True, check=True,
            timeout=30)
        return result.stdout
```

```python
# backend/sync_manager.py

from PySide6.QtCore import QObject, QTimer, Signal
from backend.git_sync import GitSync, SyncStatus

class SyncManager(QObject):
    """Orchestrates background sync on a timer."""
    
    status_changed = Signal(str)       # emits SyncStatus value
    sync_completed = Signal(int, int)  # pushed_count, pulled_count
    conflict_detected = Signal(list)   # list of conflicted paths
    
    DEFAULT_INTERVAL_MS = 5 * 60 * 1000  # 5 minutes
    
    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._sync = None  # GitSync instance, created on enable
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._do_sync)
    
    def enable(self, remote_url: str):
        self._sync = GitSync()
        self._sync.init_repo(remote_url)
        interval = self._sm.get("sync.interval_ms", self.DEFAULT_INTERVAL_MS)
        self._timer.start(interval)
        self._do_sync()  # Immediate first sync
    
    def disable(self):
        self._timer.stop()
        self._sync = None
        self.status_changed.emit(SyncStatus.IDLE.value)
    
    def sync_now(self):
        """Manual sync trigger."""
        if self._sync:
            self._do_sync()
    
    def _do_sync(self):
        if not self._sync:
            return
        self.status_changed.emit(SyncStatus.SYNCING.value)
        result = self._sync.sync()
        self.status_changed.emit(result.status.value)
        
        if result.status == SyncStatus.SYNCED:
            self.sync_completed.emit(result.pushed, result.pulled)
        elif result.status == SyncStatus.CONFLICT:
            self.conflict_detected.emit(result.conflicts or [])
```

**Tests:**
```python
class TestGitSync:
    def test_device_id_created(self, tmp_path):
        sync = GitSync(tmp_path)
        assert (tmp_path / ".device_id").exists()
        assert sync._device_id.startswith("nexus-")
    
    def test_device_id_persists(self, tmp_path):
        sync1 = GitSync(tmp_path)
        sync2 = GitSync(tmp_path)
        assert sync1._device_id == sync2._device_id
    
    def test_gitignore_written(self, tmp_path):
        sync = GitSync(tmp_path)
        sync._write_gitignore()
        content = (tmp_path / ".gitignore").read_text()
        assert "models/" in content
        assert "*.gguf" in content

class TestSyncManager:
    def test_enable_starts_timer(self, qtbot):
        # Mock settings manager
        sm = MockSettingsManager()
        manager = SyncManager(sm)
        # Verify timer setup (actual sync would need a real git repo)
        assert not manager._timer.isActive()
```

---

### Task 3.5.3: Sync Settings UI

**What:** UI for enabling sync, choosing a repo, viewing sync status,
and managing connected devices.

**Files to create:**
- `ui/sync_settings_panel.py` — Settings panel for sync configuration
- `ui/sync_status_widget.py` — Small sidebar widget showing sync state

**Files to modify:**
- `ui/main_window.py` — Add sync status indicator to sidebar
- `ui/settings_dialog.py` — Add sync settings tab

**Implementation:**

```python
# ui/sync_status_widget.py

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Signal

class SyncStatusWidget(QFrame):
    """Compact sync status indicator for the sidebar.
    
    States:
      ● Synced          (green dot)
      ● Syncing...      (animated blue dot)
      ● Offline          (grey dot)
      ● Conflict         (orange dot, clickable)
      ● Not configured   (no dot, "Enable Sync" link)
    """
    
    sync_requested = Signal()
    setup_requested = Signal()
    conflict_clicked = Signal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        
        self._dot = QLabel("●")
        self._label = QLabel("Not configured")
        self._action = QPushButton("Sync now")
        self._action.setFlat(True)
        self._action.clicked.connect(self.sync_requested.emit)
        
        layout.addWidget(self._dot)
        layout.addWidget(self._label, 1)
        layout.addWidget(self._action)
    
    def set_status(self, status: str):
        colors = {
            "synced": ("#4CAF50", "Synced"),
            "syncing": ("#2196F3", "Syncing..."),
            "offline": ("#9E9E9E", "Offline"),
            "conflict": ("#FF9800", "Conflict — click to resolve"),
            "error": ("#F44336", "Sync error"),
        }
        color, text = colors.get(status, ("#9E9E9E", status))
        self._dot.setStyleSheet(f"color: {color}; font-size: 10px;")
        self._label.setText(text)
```

```python
# ui/sync_settings_panel.py

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QGroupBox, QListWidget, QComboBox)
from PySide6.QtCore import Signal

class SyncSettingsPanel(QWidget):
    """Full sync settings page.
    
    Layout:
    ┌─────────────────────────────────────────┐
    │ Sync Settings                            │
    ├─────────────────────────────────────────┤
    │ Status: ● Synced                         │
    │ Method: [Git Repository ▼]               │
    │ Repo:   [github.com/user/nexus-data   ]  │
    │         [Test Connection] [Sync Now]      │
    ├─────────────────────────────────────────┤
    │ Connected Devices:                        │
    │   💻 Desktop-Home   (this device)         │
    │   💻 Laptop-Work    (last sync: 2h ago)   │
    ├─────────────────────────────────────────┤
    │ Sync Interval: [Every 5 minutes ▼]        │
    │ ☐ Sync on app focus                       │
    │ ☐ Sync on conversation save               │
    ├─────────────────────────────────────────┤
    │ [Export Vault]  [Import Vault]             │
    └─────────────────────────────────────────┘
    """
    
    sync_enabled = Signal(str)    # repo URL
    sync_disabled = Signal()
    export_requested = Signal()
    import_requested = Signal()
    
    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self._sm = settings_manager
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        
        # Method selector
        method_group = QGroupBox("Sync Method")
        method_layout = QVBoxLayout(method_group)
        self._method = QComboBox()
        self._method.addItems([
            "Git Repository (GitHub/GitLab)",
            "Cloud Folder (Dropbox/OneDrive/Google Drive)",
            "Manual Export/Import Only",
        ])
        method_layout.addWidget(self._method)
        
        # Repo URL input
        repo_layout = QHBoxLayout()
        self._repo_input = QLineEdit()
        self._repo_input.setPlaceholderText("https://github.com/username/nexus-vault.git")
        self._connect_btn = QPushButton("Connect")
        repo_layout.addWidget(self._repo_input, 1)
        repo_layout.addWidget(self._connect_btn)
        method_layout.addLayout(repo_layout)
        layout.addWidget(method_group)
        
        # Connected devices
        devices_group = QGroupBox("Connected Devices")
        devices_layout = QVBoxLayout(devices_group)
        self._devices_list = QListWidget()
        devices_layout.addWidget(self._devices_list)
        layout.addWidget(devices_group)
        
        # Export/Import
        transfer_layout = QHBoxLayout()
        self._export_btn = QPushButton("Export Vault (.zip)")
        self._import_btn = QPushButton("Import Vault")
        self._export_btn.clicked.connect(self.export_requested.emit)
        self._import_btn.clicked.connect(self.import_requested.emit)
        transfer_layout.addWidget(self._export_btn)
        transfer_layout.addWidget(self._import_btn)
        layout.addLayout(transfer_layout)
        
        layout.addStretch()
```

**Tests:**
```python
class TestSyncStatusWidget:
    def test_instantiates(self, qtbot):
        w = SyncStatusWidget()
        qtbot.addWidget(w)
        assert w._label.text() == "Not configured"
    
    def test_set_status_synced(self, qtbot):
        w = SyncStatusWidget()
        qtbot.addWidget(w)
        w.set_status("synced")
        assert "Synced" in w._label.text()
    
    def test_set_status_conflict(self, qtbot):
        w = SyncStatusWidget()
        qtbot.addWidget(w)
        w.set_status("conflict")
        assert "Conflict" in w._label.text()

class TestSyncSettingsPanel:
    def test_instantiates(self, qtbot):
        sm = MockSettingsManager()
        w = SyncSettingsPanel(sm)
        qtbot.addWidget(w)
        assert w._method.count() == 3
    
    def test_has_export_import_buttons(self, qtbot):
        sm = MockSettingsManager()
        w = SyncSettingsPanel(sm)
        qtbot.addWidget(w)
        assert w._export_btn.text() == "Export Vault (.zip)"
        assert w._import_btn.text() == "Import Vault"
```

---

### Phase 3.5 QA Checklist

```
Run after all Phase 3.5 tasks are complete:

## Automated
python -m pytest tests/ -v

## Git Sync
- [ ] Enable sync → repo initialized with .gitignore
- [ ] New conversation → auto-committed within 5 minutes
- [ ] Edit memory file → committed and pushed
- [ ] Pull from second device → conversations appear
- [ ] Offline mode → sync pauses, resumes when online
- [ ] Conflict in settings → local wins (auto-resolved)
- [ ] Conflict in memory → flagged for manual resolution
- [ ] Sync status indicator shows correct state at all times

## Export/Import
- [ ] Export creates valid .zip with all synced data
- [ ] Import on fresh install → all conversations and memories restored
- [ ] Import merge mode preserves existing conversations
- [ ] Export excludes model files and device-specific data

## Multi-Device
- [ ] Device ID unique per installation
- [ ] Device list shows all connected devices
- [ ] New device setup flow works end-to-end
- [ ] Model recommendation adapts to new device hardware

## Regression
- [ ] All Phase 1, 2, and 3 features work
- [ ] Sync doesn't block UI (all git operations are async)
- [ ] Large vault (1000+ conversations) syncs without timeout
- [ ] No secrets or model files leaked to git repo
```

---

## Phase 4 — It Knows My Files (v2.5)

### Task 4.1: Local Embedding Model

**What:** Run a small embedding model alongside the chat model for semantic search.

**Files to create:**
- `backend/embedding_engine.py` — Embedding model management
- `backend/vector_store.py` — SQLite-vec based local vector store

**Implementation:**
```python
# backend/embedding_engine.py

class EmbeddingEngine:
    """Runs a small embedding model for semantic search.
    Uses sentence-transformers with all-MiniLM-L6-v2 (80MB, fast)."""
    
    def __init__(self):
        self._model = None
    
    def load(self):
        """Load embedding model. Called on startup if file indexing enabled."""
        from sentence_transformers import SentenceTransformer
        self._model = SentenceTransformer('all-MiniLM-L6-v2',
            cache_folder=str(Path.home() / ".nexus" / "models" / "embeddings"))
    
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts. Returns list of 384-dim vectors."""
        return self._model.encode(texts, normalize_embeddings=True).tolist()
    
    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]


# backend/vector_store.py

class VectorStore:
    """SQLite-vec based vector store for local semantic search."""
    
    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(Path.home() / ".nexus" / "index.db")
        self._init_db()
    
    def _init_db(self):
        """Create tables: documents(id, path, title, chunk_text, updated_at)
        and vec_documents(embedding) using sqlite-vec."""
    
    def add(self, path: str, chunks: list[str], embeddings: list[list[float]]):
        """Index a document's chunks with their embeddings."""
    
    def search(self, query_embedding: list[float], top_k: int = 5) -> list[dict]:
        """Find most similar chunks. Returns [{path, chunk_text, similarity}]."""
    
    def remove(self, path: str):
        """Remove a document from the index."""
```

---

### Task 4.2: File Indexer

**What:** Background service that watches selected folders, reads supported files, chunks them, and indexes embeddings.

**Files to create:**
- `backend/file_indexer.py` — File watching, reading, chunking
- `backend/document_reader.py` — Parse PDF, DOCX, TXT, MD, code files

---

### Task 4.3: Document Chat (RAG)

**What:** Drag a file into chat or ask about indexed files. RAG pipeline retrieves relevant chunks and injects into context.

**Files to create:**
- `backend/rag_pipeline.py` — Retrieval-augmented generation pipeline

---

### Task 4.4: Codebase Understanding

**What:** Index a project folder and answer questions about code structure.

---

### Phase 4 QA Checklist

```
## Automated Tests
- [ ] Embedding engine tests (mock model)
- [ ] Vector store CRUD tests
- [ ] File indexer tests (temp directory with test files)
- [ ] RAG pipeline tests (mock retrieval + mock model)
- [ ] Document reader tests (PDF, DOCX, TXT, MD parsing)

## File Indexing
- [ ] Settings → choose folders to index
- [ ] Indexing runs in background (no UI freeze)
- [ ] Progress shown in status bar: "Indexing: 142/500 files..."
- [ ] New files in watched folders auto-indexed within 60s
- [ ] Deleted files removed from index
- [ ] "Re-index" button works

## Document Chat
- [ ] Drag PDF into chat → "What is this document about?" works
- [ ] "Find the contract I downloaded last week" → finds correct file
- [ ] "Compare these two documents" with two files dragged → comparison works
- [ ] Answers cite file name and relevant section
- [ ] Large PDF (100+ pages) → chunked correctly, doesn't OOM

## Codebase
- [ ] Index a Python project → "How does auth work?" gives relevant answer
- [ ] File references in answers are correct paths
- [ ] Re-indexing after git pull picks up changes

## Performance
- [ ] Indexing 1000 files completes in < 5 minutes
- [ ] Search returns results in < 1 second
- [ ] Embedding model uses < 500MB RAM
- [ ] Vector store DB stays under 500MB for 10,000 documents

## Regression
- [ ] All Phase 1-3 features work
- [ ] Chat without file context is unaffected (no slowdown)
- [ ] Memory system still works alongside RAG
```

---

## Phase 5 — It Does Things (v3.0)

> Phase 5 tasks are intentionally less detailed — they depend heavily on
> what's learned from Phase 1-4 user feedback. Flesh out implementation
> details when Phase 4 ships.

### Task 5.1: Tool System (Plugin Architecture)

**Obsidian parallel:** Community plugins. Tools are Python files in `~/.nexus/tools/` that follow a simple interface.

```python
# backend/tool_system.py

class Tool:
    """Base class for Nexus tools. Drop a .py file in ~/.nexus/tools/ to add one."""
    name: str
    description: str
    parameters: dict  # JSON Schema
    requires_approval: bool = True  # User must approve before execution
    
    def execute(self, **kwargs) -> str:
        raise NotImplementedError
```

### Task 5.2: Built-in Tools (file ops, web search, clipboard)
### Task 5.3: Workflow Builder
### Task 5.4: Computer Use (screen reading, UI interaction)

### Phase 5 QA Checklist
```
## Security (CRITICAL for Phase 5)
- [ ] Every tool execution requires explicit user approval (except safe reads)
- [ ] Tool sandbox: cannot access files outside user-approved directories
- [ ] No tool can execute arbitrary shell commands without approval
- [ ] Network tools show exactly which URL/API will be called before execution
- [ ] "Approve for this session" option (not permanent)
- [ ] Audit log: every tool execution logged to ~/.nexus/logs/tool_audit.log

## Functionality
- [ ] File tool: create, rename, move files in approved directories
- [ ] Web search: returns results, user clicks to open (no auto-browse)
- [ ] Clipboard tool: read/write clipboard with approval
- [ ] Tools work from both main chat and quick bar
- [ ] Custom tools in ~/.nexus/tools/ auto-discovered on startup

## Regression
- [ ] All Phase 1-4 features work
- [ ] Tool system doesn't affect chat performance when no tools are used
```

---

## CI Integration

Each phase should update `.github/workflows/ci.yml`:

```yaml
# Add to the lint job for each phase:
- name: Run all tests
  run: |
    pip install pytest
    python -m pytest tests/ -v --tb=short
```

Each new backend module needs tests in `tests/test_backend.py`.
Each new UI component needs smoke tests in `tests/test_ui_smoke.py`.
The `tests/QA_CHECKLIST.md` should be updated with new sections per phase.

---

## Git Workflow

- Branch per task: `phase1/first-run-wizard`, `phase1/tray-icon`, etc.
- PR per task with checklist items from that task's tests
- Merge to `main` only after all task tests pass
- Tag releases: `v1.0` (Phase 1 complete), `v1.5` (Phase 2), `v2.0` (Phase 3), etc.
