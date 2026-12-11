# Nexus Task Backlog — Sonnet-Executable Tickets

Every ticket is atomic: one branch, one commit, one acceptance check. Each lists the
**real** signatures already in the code (verified), so there is no rediscovery and no
guessing. Follow steps literally. If a step says "match the existing pattern at X," open
X first and copy that shape rather than inventing one.

**Global rules for every ticket**
- Branch from `claude/sharp-brahmagupta-vfvk1n`; commit on it; push with `git push`.
- After editing, run: `python3 -c "import ast; ast.parse(open('<file>').read())"` on each changed file.
- Do not touch files outside the ticket's **Files** list.
- Settings API is `settings_manager.get(key, default=None)` and `settings_manager.set(key, value)`.
- Commit footer:
  ```
  Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01JtBUCV6tY1Dat5cSozeYkv
  ```

---

# WORKSTREAM 1 — Memory Moat

## Verified current state
- `backend/memory_vault.py` — class `MemoryVault(vault_path=None)`. Methods that exist:
  `remember(category, fact, source_conv_id="") -> bool`, `recall(query, top_k=5) -> list[str]`,
  `get_context_prompt(query) -> str`, `forget(fact) -> bool`, `all_memories() -> dict[str, list[str]]`,
  `is_encrypted()`, `is_unlocked()`. The vault dir is `self._vault_dir` (a `pathlib.Path`). No pending store exists.
- `ui/memory_panel.py` — class `MemoryPanel(memory_vault)`, signal `memory_changed`, method `_refresh()`,
  uses a `QTreeWidget` (`self._tree`).
- `ui/main_window.py` — `_extract_memories_async(messages)` runs a QThread that calls
  `extractor.extract(messages, mm)` then loops `vault.remember(cat, fact)`. `self._memory_vault` and
  `self._memory_extractor` exist. The Memory panel is created in `_open_memory_tab`.

---

### T1.1a — Add a pending-facts store to MemoryVault
- Depends on: none
- Branch: `claude/mem-pending-store`
- Files: `backend/memory_vault.py` (M)
- Steps:
  1. Add an attribute in `__init__`: `self._pending_path = self._vault_dir / "pending.json"`.
  2. Add methods:
     - `add_pending(self, category: str, fact: str, source_conv_id: str = "") -> str` — append
       `{"id": <uuid4 hex>, "category": category, "fact": fact, "conv": source_conv_id, "ts": <utc iso>, "status": "pending"}`
       to the JSON list in `pending.json` (create file if missing). Skip if an identical
       (category, fact) pending entry already exists. Return the id.
     - `list_pending(self) -> list[dict]` — return entries with `status == "pending"`, newest first.
     - `approve(self, pending_id: str) -> bool` — find the entry, call `self.remember(cat, fact, conv)`,
       set its `status` to `"approved"`, save. Return True if found.
     - `reject(self, pending_id: str) -> bool` — set `status` to `"rejected"`, save. Return True if found.
     - `pending_count(self) -> int`.
  3. Use `json`, `uuid`, `datetime.now(timezone.utc).isoformat()`. Guard all file reads with
     try/except returning `[]` on error (match the defensive style already in this file).
- Data shape (`pending.json`): `[{"id","category","fact","conv","ts","status"}, ...]`
- Acceptance: in a Python REPL, `v.add_pending("facts","X")` then `v.list_pending()` shows it;
  `v.approve(id)` makes `v.all_memories()` include "X" and `v.list_pending()` no longer shows it.
- Out of scope: any UI.
- Commit: `feat(memory): add pending-facts approval store to MemoryVault`

### T1.1b — Route auto-extraction into the pending queue
- Depends on: T1.1a
- Branch: `claude/mem-extract-to-pending`
- Files: `ui/main_window.py` (M)
- Steps:
  1. In `_extract_memories_async`, change the loop body from `vault.remember(...)` to
     `vault.add_pending(item.get("category","facts"), item.get("fact",""), self._conv_id_safe())`.
     If there is no conv-id helper, pass `""`.
  2. After the loop, emit a signal with the new pending count. Add signal
     `memories_pending = Signal(int)` to `MainWindow` and `self.memories_pending.emit(vault.pending_count())`
     from inside the worker via a queued connection (define a tiny `finished` signal on the worker and
     connect it on the main thread — match how other workers in this file marshal back to the UI).
- Acceptance: after a 5-turn conversation, `vault.list_pending()` is non-empty and the permanent
  vault is unchanged until approval.
- Out of scope: the badge UI (T1.1c), the review UI (T1.2).
- Commit: `feat(memory): send extracted facts to approval queue instead of auto-saving`

### T1.1c — Pending badge on the Memory sidebar icon
- Depends on: T1.1b
- Branch: `claude/mem-pending-badge`
- Files: `ui/sidebar.py` (M), `ui/main_window.py` (M)
- Steps:
  1. In `sidebar.py`, add `set_badge(self, key: str, count: int)` that draws a small count bubble on the
     named icon button (Memory). If count is 0, hide it. Inspect how icons are built in `sidebar.py`
     and attach a `QLabel` bubble positioned top-right of that button.
  2. In `main_window.py`, connect `self.memories_pending` to `lambda n: self.sidebar.set_badge("memory", n)`.
     Also call it once on startup with `self._memory_vault.pending_count()`.
- Acceptance: pending facts show a number on the Memory icon; it clears to hidden at 0.
- Commit: `feat(memory): show pending-facts badge on sidebar`

### T1.2 — Review UI (Approve / Reject) in the Memory panel
- Depends on: T1.1a
- Branch: `claude/mem-review-ui`
- Files: `ui/memory_panel.py` (M)
- Steps:
  1. At the top of `_setup_ui`, add a collapsible "Review (N)" section above `self._tree`:
     a `QGroupBox` containing a `QVBoxLayout` (`self._review_box`).
  2. Add `_refresh_review()`: clear the box, call `self._vault.list_pending()`, and for each item add a row
     (`QHBoxLayout`): a `QLabel` showing `[category] fact` (elided), an "Approve" button, a "Reject" button.
     Approve → `self._vault.approve(id)`, Reject → `self._vault.reject(id)`, both then call
     `_refresh_review()`, `self._refresh()`, and `self.memory_changed.emit()`.
  3. Hide the whole group when `list_pending()` is empty. Call `_refresh_review()` at the end of
     `_setup_ui` and whenever the panel is shown.
- Acceptance: queued facts appear with working Approve/Reject; approving moves the fact into the tree
  below; the group hides when empty.
- Commit: `feat(memory): add approve/reject review section to Memory panel`

### T1.3a — Summary header "Memories: N" grouped by category
- Depends on: none (reads `all_memories()`)
- Branch: `claude/mem-summary-header`
- Files: `ui/memory_panel.py` (M)
- Steps:
  1. In `_refresh()`, after populating `self._tree`, update a header `QLabel` (`self._count_label`,
     create it in `_setup_ui` under the "🧠 Memory" title) to `f"Memories: {total}"` where total is the
     sum of `len(v) for v in all_memories().values()`.
  2. Ensure category group rows in the tree show their own counts (e.g. `preferences (4)`).
- Acceptance: header shows the live total; each category node shows its count.
- Commit: `feat(memory): show memory totals and per-category counts`

### T1.3b — Feed approved memory into the chat system prompt
- Depends on: none (uses existing `get_context_prompt`)
- Branch: `claude/mem-in-context`
- Files: `backend/memory_vault.py` (M), `ui/chat_widget.py` (M), `config/settings_manager.py` (M if a default is needed)
- Steps:
  1. In `memory_vault.py` add `build_context(self, max_chars: int = 800) -> str`: concatenate approved
     facts as `"What I know about the user:\n- ...\n- ..."`, truncated to `max_chars`. Return `""` if none.
  2. In `chat_widget._send`, just after `messages = self._cm.get_branch_messages(self._conv)` and before
     appending the user message, if `self._sm.get("memory_in_context", True)` and the vault exposes
     `build_context`, insert `{"role": "system", "content": ctx}` at the front when `ctx` is non-empty.
     Access the vault via the existing reference if chat has one; if not, add a `set_memory_vault(v)`
     setter on `ChatWidget` and call it from `main_window` where the panel is wired.
  3. Add a checkbox "Use memory in chat" to the Memory tab or Appearance tab bound to `memory_in_context`.
- Acceptance: with a fact like "User prefers metric units" approved, a brand-new chat answers in metric
  without being told; unchecking the toggle removes the behavior.
- Out of scope: RAG document context (separate system).
- Commit: `feat(memory): inject approved memory into chat system prompt behind a toggle`

---

# WORKSTREAM 2 — Make the AI Yours (LoRA)

## Verified current state
- `backend/finetune_manager.py` — `FinetuneConfig(base_model, dataset_path, output_dir, lora_rank, lora_alpha, epochs, learning_rate, batch_size)`; `FinetuneWorker` with signals
  `progress(int,str)`, `log_line(str)`, `finished(bool, str)` where on success the str is the **output_dir** path
  (the adapter lives there). `DatasetBuilder` with `build_from_folder` / `build_from_conversations`.
- `ui/finetune_panel.py` — `_on_finished(success, path_or_error)` is the success hook. Has `_base_model`
  (QLineEdit), `_output_dir` (QLineEdit), `_dataset_path`.
- `backend/model_manager.py` — `load(path, n_ctx=4096, n_threads=4, ..., lora_path="", lora_scale=1.0)`
  already supports adapters. `model_name()`, `is_loaded()`, `stream(messages, gen_settings, ...)`.
- `ui/chat_widget.py` — `set_models(models: list)` populates the picker; `set_model(name)`. Inspect an
  existing `set_models(...)` call site in `main_window.py` to copy the exact list-item format.
- `ui/compare_window.py` — already exists; reuse its two-column streaming layout for T2.2.

---

### T2.1a — Persist a trained adapter as "Your Model"
- Depends on: none
- Branch: `claude/lora-register-adapter`
- Files: `ui/finetune_panel.py` (M), `config/settings_manager.py` (no code change expected; just uses get/set)
- Steps:
  1. Add a "Model name" `QLineEdit` (`self._model_name`) to the Train tab, default e.g. "MyVoice".
  2. In `_on_finished`, when `success` is True, read the current list `self._sm.get("lora_adapters", [])`,
     append `{"name": self._model_name.text().strip() or "MyModel", "base_model_path": self._base_model.text().strip(), "adapter_path": path_or_error, "created_at": <utc iso>}`, and
     `self._sm.set("lora_adapters", lst)`. The panel needs a settings_manager reference — add `settings_manager=None`
     to `FinetunePanel.__init__` and pass it from `main_window` where the panel is constructed.
  3. Emit a new signal `adapter_registered = Signal(dict)` with the entry.
- Acceptance: after a successful (or mocked) training run, `settings.get("lora_adapters")` contains the entry
  and survives restart.
- Out of scope: showing it in the picker (T2.1b), loading it (T2.1c).
- Commit: `feat(lora): persist trained adapter as a named user model`

### T2.1b — Show "Your Models" group in the model picker
- Depends on: T2.1a
- Branch: `claude/lora-picker-group`
- Files: `ui/chat_widget.py` (M), `ui/main_window.py` (M)
- Steps:
  1. Open the existing `set_models(...)` call site in `main_window.py` and note the exact item format.
  2. Extend `set_models` to accept and render an optional second group. Simplest: add
     `set_user_models(self, adapters: list[dict])` that appends a non-selectable "Your Models" header row
     followed by each adapter name, matching the picker's existing styling.
  3. In `main_window`, after building the normal model list, call
     `self.chat.set_user_models(self._sm.get("lora_adapters", []))`. Refresh it on `adapter_registered`.
- Acceptance: a trained model appears under "Your Models" in the picker and persists across restart.
- Commit: `feat(lora): list user-trained models in the picker`

### T2.1c — Load base + adapter when a user model is picked
- Depends on: T2.1b
- Branch: `claude/lora-load-adapter`
- Files: `ui/main_window.py` (M)
- Steps:
  1. Where model selection is handled, detect when the chosen name matches an entry in
     `self._sm.get("lora_adapters", [])`. If so, call the existing auto-tune load path (the CLAUDE.md rule:
     everything must go through `_load_model_with_autotune()`), passing `lora_path=entry["adapter_path"]`
     and `path=entry["base_model_path"]`. If the load path does not yet forward `lora_path`, add that
     parameter through to `model_manager.load(..., lora_path=...)`.
  2. On adapter load failure (llama-cpp raises containing "lora"), show a QMessageBox with the error and
     fall back to loading the base model alone.
- Acceptance: selecting a "Your Models" entry loads and generates; a bad adapter path shows a clear error
  and loads the base model.
- Commit: `feat(lora): load base model with adapter when a user model is selected`

### T2.2 — Base vs tuned A/B compare tab
- Depends on: T2.1a
- Branch: `claude/lora-ab-compare`
- Files: `ui/finetune_panel.py` (M), reuse `ui/compare_window.py`
- Steps:
  1. Add a 5th tab "5 · Compare". One prompt `QLineEdit` + "Run" button, two read-only output panes
     (left "Base", right "Tuned").
  2. On Run: stream the base model into the left pane and the base+adapter into the right pane. Reuse the
     streaming/threading approach in `compare_window.py` (inspect it; copy its worker pattern). Use the most
     recent entry in `settings.lora_adapters` as the tuned side (or a dropdown of adapters if more than one).
  3. Label the tuned pane clearly.
- Acceptance: one prompt streams both columns; the tuned column visibly uses the adapter.
- Out of scope: saving comparisons.
- Commit: `feat(lora): add base-vs-tuned A/B comparison tab`

### T2.3 — Drag-and-drop training data
- Depends on: none
- Branch: `claude/lora-drag-drop`
- Files: `ui/finetune_panel.py` (M)
- Steps:
  1. On the Data tab widget call `setAcceptDrops(True)` and implement `dragEnterEvent`
     (accept if `event.mimeData().hasUrls()`) and `dropEvent`.
  2. In `dropEvent`, take the first dropped path; if a directory, run the same sample-prep path as
     `_pick_folder`; if files, build a temp folder or pass files to `DatasetBuilder.build_from_folder`.
     Update `self._folder_label` and `self._data_status` exactly as `_pick_folder` does.
- Acceptance: dropping a folder of .txt/.pdf populates the sample count identically to the folder picker.
- Commit: `feat(lora): accept drag-and-drop training data`

---

# WORKSTREAM 3 — Compliance & Privacy

## Verified current state
- `backend/api_server.py` — `run_in_thread(port=1234)`, `init(model_manager, settings_manager)`, routes
  `/v1/models`, `/v1/chat/completions`, `/health`.
- `backend/audit_log.py` — class `AuditLog(log_path)`; `log_message(...)`, `export_csv(path)`, `stats()`.
- `ui/chat_widget.py` — topbar built at lines ~698–741 in `_setup_ui`.
- Web UI: `backend/web_ui_server.py` `run_in_thread(port=7891)`. Settings flags: `api_enabled`, `api_port`,
  `web_ui_port` (used by `main_window`).

---

### T3.1 — Always-on "Local only" chip in the chat topbar
- Depends on: none
- Branch: `claude/privacy-chip`
- Files: `ui/chat_widget.py` (M)
- Steps:
  1. In `_setup_ui`, inside the topbar layout (`tbl`), add a right-aligned `QLabel` `self._privacy_chip`.
  2. Add `update_privacy_chip(self, api_on: bool, api_port: int)`:
     text `"🔒 Local only"` when `api_on` is False, else `f"🔒 Local · API :{api_port}"` with an amber style.
  3. Call it once at setup (read `self._sm.get("api_enabled", False)`, `self._sm.get("api_port", 1234)`),
     and have `main_window` call it whenever it starts/stops the API or web UI.
- Acceptance: chip is always visible and switches to the API state live when the server is toggled.
- Commit: `feat(privacy): always-on local-only indicator in chat header`

### T3.2a — Compliance mode flag + outbound lockdown
- Depends on: none
- Branch: `claude/compliance-mode`
- Files: new `backend/compliance.py` (N), `ui/settings_dialog.py` (M)
- Steps:
  1. `compliance.py`: `OUTBOUND_FEATURES = ["web_page_reader", "cloud_sync"]`;
     `is_enabled(sm) -> bool` (reads `sm.get("compliance_mode", False)`);
     `enable(sm)` sets `compliance_mode=True`, `audit_log_enabled=True`, and `sync_enabled=False`;
     `disable(sm)` sets `compliance_mode=False`.
  2. In the Audit tab, add a "Compliance mode" checkbox bound to these. When on, show a short list of the
     outbound features now disabled with a one-line reason each.
  3. In the Web page reader and sync entry points, early-return with a user-visible "disabled by Compliance
     mode" message when `compliance.is_enabled(sm)`.
- Acceptance: enabling the checkbox forces audit logging on, disables sync, and web page reader refuses with
  the reason; disabling restores prior behavior.
- Commit: `feat(compliance): add compliance mode with outbound lockdown`

### T3.2b — Generate Compliance Report
- Depends on: T3.2a
- Branch: `claude/compliance-report`
- Files: `backend/compliance.py` (M), `ui/settings_dialog.py` (M)
- Steps:
  1. `compliance.py`: `generate_report(sm, audit_log) -> str` returning Markdown with: date, compliance-mode
     state, audit entry count and date range (from `audit_log.stats()` / `read_entries`), retention note,
     and the list of outbound features disabled.
  2. Add "Generate Compliance Report" button in the Audit tab → `QFileDialog` save as `.md`; write the string.
- Acceptance: button produces a dated `.md` file whose counts match the audit log.
- Commit: `feat(compliance): generate a compliance report`

### T3.3 — Model identity + pinned hash on the Model tab
- Depends on: none
- Branch: `claude/model-pin-hash`
- Files: `ui/settings_dialog.py` (M)
- Steps:
  1. On the Model tab, add a read-only line showing the loaded model name and the first 12 chars of its
     file SHA-256, with caption "pinned — updates only when you choose."
  2. Compute the hash in a `QThread` (read the file in chunks) so the UI never blocks; show "computing…" until done.
- Acceptance: Model tab shows name + short hash; nothing recomputes unless the model changes.
- Commit: `feat(compliance): show pinned model identity and hash`

---

# WORKSTREAM 4 — Stickiness Surfaces

## Verified current state
- `ui/canvas_panel.py` — `CanvasPanel` with `closed` signal, `load_artifact(type, content, title)`,
  `get_content()`, sub-views emit `content_changed(str)`.
- `ui/agent_panel.py` — already has `self._wf_list` (QListWidget) rendering workflows with `wf.icon`/`wf.name`,
  `task_submitted = Signal(str)`, `_on_run`, `_on_run_workflow`, `_on_stop`. Persistence source for workflows
  must be confirmed (check `backend/automation.py`).
- `ui/quick_bar.py` — `QuickBar(QFrame)`, signals `query_submitted(str)`, `action_selected(id, text)`,
  `dismissed()`; has `_input`, `_list`, `_context_label`.
- `backend/code_sandbox.py` — `run_code(language, code) -> dict`, `format_result(result) -> str`.
- `backend/active_window.py` — `ActiveWindowWatcher(interval, on_change)`, `WindowContext.to_prompt_fragment()`.

---

### T4.1 — Artifact library (persist + reopen)
- Depends on: none
- Branch: `claude/artifact-library`
- Files: new `backend/artifact_store.py` (N), `ui/canvas_panel.py` (M)
- Steps:
  1. `artifact_store.py`: `save(title, type, content) -> str` writing one JSON per artifact under
     `~/.nexus/artifacts/<id>.json` (`{id,title,type,content,ts}`); `list_all() -> list[dict]` (newest first,
     without full content for the list); `load(id) -> dict`; `delete(id) -> bool`.
  2. In `CanvasPanel`, wire the existing Save button to also call `artifact_store.save(...)`. Add a small
     "Library" toggle that shows a list of saved artifacts; clicking one calls `load_artifact(...)` with the
     stored content; add per-row delete.
- Acceptance: saved artifacts persist across restart and reopen into the canvas; delete removes them.
- Commit: `feat(canvas): persistent artifact library`

### T4.2 — Persist saved agent workflows
- Depends on: none
- Branch: `claude/agent-workflow-persist`
- Files: `ui/agent_panel.py` (M), `backend/automation.py` (M)
- Steps:
  1. First open `backend/automation.py` and confirm where workflows come from. If they are in-memory only,
     back them with `settings.agent_workflows` (list of `{name, icon, task}`): load on init, save on change.
  2. Add a "Save as workflow" button near the task box that captures the current task text, prompts for a
     name (`QInputDialog`), appends to the list, persists, and refreshes `self._wf_list`.
  3. Ensure `_on_run_workflow` runs the stored `task` via the existing `task_submitted` path.
- Acceptance: a saved "Morning briefing" runs from one click and is still present after restart.
- Commit: `feat(agent): persist named one-click workflows`

### T4.3 — Code snippet library for the sandbox
- Depends on: none
- Branch: `claude/snippet-library`
- Files: new `backend/snippet_store.py` (N), plus the chat code-block run UI (find where `run_code` is invoked)
- Steps:
  1. `snippet_store.py`: `save(name, language, code)`, `list_all()`, `load(id)`, `delete(id)` under
     `~/.nexus/snippets/<id>.json`.
  2. Where sandbox runs are shown, add a "Save snippet" action (prompt for name) and a small library list to
     re-run a saved snippet through `run_code`.
- Acceptance: a saved snippet reruns from the library and persists across restart.
- Commit: `feat(sandbox): save and rerun code snippets`

### T4.4 — Quick-bar usage counter + micro-task templates
- Depends on: none
- Branch: `claude/quickbar-counter-templates`
- Files: `ui/quick_bar.py` (M)
- Steps:
  1. On each accepted submission (`query_submitted` / `action_selected`), increment
     `settings.quickbar_uses` and show `f"Used {n} times"` in a small footer label.
  2. Add a static list of templates in `_setup_ui` shown in `_list` when the input is empty: Summarize
     clipboard, Fix this error, Rewrite shorter, Translate. Selecting one emits `action_selected(id, clip)`
     using the existing clipboard text from `_detect_clipboard`.
- Acceptance: counter increments and persists; templates appear on empty input and run.
- Commit: `feat(quickbar): usage counter and micro-task templates`

### T4.5 — First-run discovery cards on the welcome screen
- Depends on: none
- Branch: `claude/welcome-discovery-cards`
- Files: `ui/chat_widget.py` (M)
- Steps:
  1. Find the WelcomeScreen widget shown by `_show_welcome(True)`. Add two clickable cards: "Drop a PDF — ask
     it anything" and "Explore multiple answers — try branching."
  2. Emit signals `open_files_requested` / `open_branches_requested` from `ChatWidget`; connect them in
     `main_window` to `_open_files_tab` and `_open_branch_tree`.
- Acceptance: the two cards show on empty state and open the correct surfaces.
- Commit: `feat(welcome): add RAG and branching discovery cards`

### T4.6 — Proactive active-window suggestion toast
- Depends on: none
- Branch: `claude/proactive-window-toast`
- Files: `ui/main_window.py` (M)
- Steps:
  1. Gate behind `settings.proactive_suggestions` (default False); add a checkbox in settings.
  2. In `_on_active_window_changed`, when enabled and the app class is recognized by
     `active_window._infer_context`, show one small dismissible toast (reuse the tray/notification path
     already in `main_window`) with a single suggestion string. Rate-limit to once per app switch (track last
     app name).
- Acceptance: switching to Excel shows one toast; dismissing suppresses repeats until the next app switch;
  off by default.
- Commit: `feat(context): proactive active-window suggestions (opt-in)`

---

# WORKSTREAM 5 — Integrations Ecosystem

### T5.1 — "Works with Nexus" configs + copy buttons
- Depends on: none
- Branch: `claude/integrations-docs`
- Files: new `docs/INTEGRATIONS.md` (N), `ui/settings_dialog.py` (M, API tab)
- Steps:
  1. `INTEGRATIONS.md`: document the OpenAI-compatible base URL `http://localhost:<api_port>/v1`, the API key
     field, and copy-paste blocks for Continue.dev, Obsidian (Text Generator/relevant plugin), Open WebUI, and
     a generic block. Keep it factual; no invented endpoints beyond `/v1/models` and `/v1/chat/completions`.
  2. In the API tab, add a "Copy config" button per tool that puts that tool's block on the clipboard, using
     the live `api_port`.
- Acceptance: each button copies a config containing the current port.
- Commit: `docs(api): integration guide and copy-config buttons`

### T5.2 — Endpoint self-test button
- Depends on: none
- Branch: `claude/api-selftest`
- Files: `ui/settings_dialog.py` (M, API tab)
- Steps:
  1. Add "Test endpoint" that, on a `QThread`, sends a minimal POST to
     `http://localhost:<api_port>/v1/chat/completions` (one short user message) using `httpx` and reports
     `✓ OK (<ms> ms)` or a clear error (connection refused → "Server not running").
- Acceptance: returns OK + latency when the API server is on; a clear error when off.
- Commit: `feat(api): endpoint self-test`

---

# WORKSTREAM 6 — Hide the Machinery

### T6.1 — Simple Mode
- Depends on: none
- Branch: `claude/simple-mode`
- Files: `ui/settings_dialog.py` (M), `ui/main_window.py` (M)
- Steps:
  1. Add `settings.simple_mode` (default True). Add a top-level toggle in settings.
  2. In the Model and Hardware tabs, when `simple_mode` is on, hide raw controls (GGUF path beyond a friendly
     picker, quantization, n_gpu_layers, n_ctx, n_threads, n_batch) inside an "Advanced" `QGroupBox` that is
     collapsed/hidden. Auto-tune already sets these; Simple Mode only stops displaying them.
  3. Do not remove or rename any existing control — only change visibility. Advanced disclosure reveals the
     exact current UI unchanged.
- Acceptance: with Simple Mode on, no raw ML parameter is visible on the main paths; toggling Advanced reveals
  today's full controls, functioning as before.
- Commit: `feat(ux): add Simple Mode that hides ML machinery by default`

---

## Execution order (dependency-safe)
W1: T1.1a → T1.1b → T1.1c → T1.2 → T1.3a → T1.3b
W2: T2.1a → T2.1b → T2.1c → T2.2 → T2.3
W3: T3.1 → T3.2a → T3.2b → T3.3
W4: T4.1 → T4.2 → T4.3 → T4.4 → T4.5 → T4.6
W5: T5.1 → T5.2
W6: T6.1

24 tickets. Each is one branch, one commit, one acceptance check — hand them to Sonnet one at a time.
