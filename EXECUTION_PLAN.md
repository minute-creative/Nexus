# Nexus Execution Plan — Audit → Shippable Tasks

Derived from the galaxy-level competitive audit. Each task is scoped so it can be
executed without strategic judgment calls: the decision is already made here, the
files are named, and acceptance criteria are checkable. Work top-down — workstreams
are ordered by retention ROI.

**Grounding note (verified against the codebase, not assumed):**
- Automatic memory extraction already runs every 5 turns and auto-saves to the vault
  (`ui/main_window.py` `_extract_memories_async` → `vault.remember()`). The gap is
  *approval + visibility*, not extraction.
- The LoRA panel is already a 4-tab wizard (`ui/finetune_panel.py`). The gap is
  *A/B comparison* and *trained-adapter → model list*, not basic usability.

---

## WORKSTREAM 1 — The Memory Moat (highest retention ROI)

**Insight:** the gap between "it stores memories" and "it builds a model of you" is the
difference between a feature and a moat. Extraction exists; trust and visibility don't.

### T1.1 — Fact approval queue (don't auto-commit silently)
- **Why:** silent auto-save erodes trust and pollutes the vault with junk facts.
- **Files:** `backend/memory_vault.py`, `ui/main_window.py`, `ui/memory_panel.py`
- **Do:**
  - In `memory_vault.py` add a `pending` store: `add_pending(category, fact, source_conv_id)`,
    `list_pending()`, `approve(pending_id)`, `reject(pending_id)`. Persist pending items in
    `vault/pending.json` (list of `{id, category, fact, conv, ts, status}`).
  - In `main_window.py` `_extract_memories_async`, replace the direct `vault.remember(...)`
    call with `vault.add_pending(...)`. Keep the background QThread.
  - Emit a Qt signal `memories_pending(int count)` from the worker; show a small badge on the
    Memory sidebar icon with the pending count.
- **Accept:** after a 5-turn conversation, extracted facts appear in a "Review" section of the
  Memory panel with Approve/Reject buttons; nothing enters the permanent vault until approved;
  the sidebar badge shows the count and clears when the queue is empty.

### T1.2 — "What Nexus knows about you" panel
- **Why:** making the accumulated model visible is what converts it into a felt asset (Rewind's lesson).
- **Files:** `ui/memory_panel.py`
- **Do:** add a top summary card grouping approved facts by category (preferences / people /
  projects / facts / style) with counts, each fact editable inline and deletable. Add a single
  "Memories: N" header so growth is visible.
- **Accept:** opening Memory shows grouped, counted, editable facts; editing a fact rewrites it in
  the vault; deleting removes it.

### T1.3 — Memory-informed system prompt (close the loop)
- **Why:** memory is only a moat if it makes *future* answers better; otherwise it's a filing cabinet.
- **Files:** `backend/memory_vault.py`, `ui/chat_widget.py`
- **Do:** add `vault.build_context(max_chars=800)` returning a compact "What I know about the user:"
  block from approved facts. In `chat_widget._send`, prepend it as a system message (behind a
  settings toggle `memory_in_context`, default on). Reuse the RAG insertion pattern already in
  `rag_engine.build_messages`.
- **Accept:** with facts approved, a fresh conversation reflects them without the user restating;
  toggling `memory_in_context` off removes the block.

---

## WORKSTREAM 2 — "Make the AI Yours" (LoRA = the business)

**Insight:** the fine-tuned model is the strongest switching cost in software — an asset too
valuable to abandon. The wizard exists; the *payoff loop* doesn't.

### T2.1 — Trained adapter becomes a selectable "model"
- **Why:** if the tuned model doesn't show up where you pick models, the asset is invisible.
- **Files:** `ui/finetune_panel.py`, `backend/finetune_manager.py`, `ui/chat_widget.py` (model picker), `config/settings_manager.py`
- **Do:** on training success, register `{name, base_model_path, adapter_path, created_at}` into a
  `settings.lora_adapters` list. In the model/effort picker and the quick-switch combo, show tuned
  models under a "Your Models" group. Loading one loads base + applies the adapter via
  `model_manager.load(..., lora_path=...)`.
- **Accept:** after training "MyVoice," it appears under "Your Models," loads, and generates; it
  survives restart.

### T2.2 — Base vs tuned A/B compare
- **Why:** the "whoa, it sounds like me" moment is what makes the feature land emotionally.
- **Files:** `ui/finetune_panel.py` (add tab "5 · Compare"), reuse `ui/compare_window.py` if present
- **Do:** one prompt box → two columns, base output left, tuned output right, streamed side by side.
- **Accept:** entering a prompt streams both; a visible label marks which is tuned.

### T2.3 — Drag-and-drop training data
- **Why:** removes the last bit of friction for non-technical users.
- **Files:** `ui/finetune_panel.py`
- **Do:** accept dropped files/folders onto the Data tab (`setAcceptDrops(True)`, `dropEvent`),
  reusing the existing sample-prep path from `_pick_folder`.
- **Accept:** dropping a folder of PDFs/txt populates the sample count exactly as the picker does.

---

## WORKSTREAM 3 — Compliance & Privacy Packaging (the unclaimed market)

**Insight:** this serves users who *cannot legally* use cloud AI. Compete on necessity, not preference.

### T3.1 — Always-on "Local only" indicator
- **Why:** make privacy continuously visible, not a buried setting.
- **Files:** `ui/chat_widget.py` (or top bar), `ui/theme.py`
- **Do:** persistent lock chip in the chat header: "🔒 Local only — nothing leaves this device."
  If the local API server or web UI is running, change to "🔒 Local · API on :PORT" so network
  exposure is never silent.
- **Accept:** chip always visible; reflects API/web-UI state live.

### T3.2 — Compliance mode + report
- **Why:** regulated buyers need something to point at.
- **Files:** `backend/audit_log.py` (exists), `ui/settings_dialog.py` (Audit tab exists), new `backend/compliance.py`
- **Do:** add a "Compliance mode" toggle that (a) forces audit logging on, (b) disables any outbound
  features (web page reader, cloud sync) and shows them as disabled with a reason, (c) adds
  "Generate Compliance Report" → a dated summary (log entry counts, retention window, outbound
  features disabled) exported as PDF/MD.
- **Accept:** enabling compliance mode flips audit on, greys out outbound features with a tooltip,
  and produces a report file.

### T3.3 — Consistency statement surface
- **Why:** "the AI that doesn't change without your permission" is unclaimed positioning.
- **Files:** `ui/settings_dialog.py` (Model tab)
- **Do:** show the loaded model's name + file hash (first 12 chars of SHA-256) and "pinned —
  updates only when you choose." Compute hash in a background thread.
- **Accept:** Model tab shows name + short hash; nothing recomputes on its own.

---

## WORKSTREAM 4 — Stickiness Surfaces (checkbox → habit)

### T4.1 — Artifact library
- **Files:** `ui/canvas_panel.py`, new `backend/artifact_store.py`
- **Do:** persist saved artifacts (`{id,title,type,content,ts}`) under `~/.nexus/artifacts/`;
  add a browser list in the canvas panel to reopen/edit/delete/export.
- **Accept:** saved artifacts survive restart and reopen into the canvas.

### T4.2 — Saved agent workflows (one-click)
- **Files:** `ui/agent_panel.py`, `backend/automation.py`
- **Do:** "Save as workflow" on an agent task → named entry; a list of named workflows each with a
  Run button. Persist in `settings.agent_workflows`.
- **Accept:** a saved "Morning briefing" runs from one click and persists across restart.

### T4.3 — Code sandbox library
- **Files:** `backend/code_sandbox.py` (exists), new small store, chat code blocks
- **Do:** "Save snippet" on sandbox runs → named, rerunnable entries under `~/.nexus/snippets/`.
- **Accept:** a saved snippet reruns from the library and persists.

### T4.4 — Quick-bar usage counter + templates
- **Files:** `ui/quick_bar.py`, `config/settings_manager.py`
- **Do:** increment `settings.quickbar_uses`; show "Used N times" in the quick bar footer. Add 4–6
  micro-task templates (Summarize clipboard, Fix this error, Rewrite shorter, Translate) runnable
  without opening the full app.
- **Accept:** counter increments and persists; templates run inline.

### T4.5 — First-run moments (discovery)
- **Files:** `ui/chat_widget.py` welcome screen, `ui/first_run_wizard.py`
- **Do:** on the welcome screen add two cards: "Drop a PDF — ask it anything" (opens Files/RAG) and
  "Explore multiple answers — try branching" (opens branch tree with a one-line explainer).
- **Accept:** cards appear on empty state and route to the right surface.

### T4.6 — Proactive active-window suggestion
- **Files:** `backend/active_window.py` (exists), `ui/main_window.py`
- **Do:** when the active window changes to a known app class, show a dismissible toast with one
  relevant suggestion (Excel → "Help with a formula?"). Rate-limit to once per app-switch, and gate
  behind `settings.proactive_suggestions` (default off).
- **Accept:** switching to Excel shows one toast; dismissing it suppresses repeats until next switch.

---

## WORKSTREAM 5 — Integrations Ecosystem (the distribution game)

### T5.1 — "Works with Nexus" discoverability
- **Files:** new `docs/INTEGRATIONS.md`, `ui/settings_dialog.py` (API tab)
- **Do:** document the OpenAI-compatible endpoint with copy-paste configs for Continue.dev, Obsidian,
  Raycast, Open WebUI, and a generic `base_url`/`api_key` block. In the API tab, add a "Copy config"
  button per tool.
- **Accept:** API tab lets a user copy a working config for each listed tool.

### T5.2 — Endpoint self-test
- **Files:** `ui/settings_dialog.py` (API tab), `backend/api_server.py`
- **Do:** "Test endpoint" button that fires a localhost `/v1/chat/completions` round-trip and reports
  OK/latency, so integrators confirm connectivity before touching another tool.
- **Accept:** button returns OK + ms when the server is up, a clear error when not.

---

## WORKSTREAM 6 — Hide the Machinery (reach the paying segment)

### T6.1 — Simple Mode
- **Why:** developer-only positioning caps the market. Complexity must be invisible by default.
- **Files:** `ui/settings_dialog.py`, `ui/main_window.py`, `ui/chat_widget.py`
- **Do:** a global `settings.simple_mode` (default on for first-run non-technical path) that hides
  GGUF/quant/GPU-layer/context controls behind an "Advanced" disclosure, and renames surfaces in
  plain language (e.g. "Model" → "Brain," kept configurable). Auto-tune already picks the numbers;
  Simple Mode just stops showing them.
- **Accept:** in Simple Mode no raw ML parameter is visible on the main paths; toggling Advanced
  reveals today's full controls unchanged.

---

## Suggested order
1. W1 (T1.1 → T1.2 → T1.3) — compounding memory moat.
2. W2 (T2.1 → T2.2 → T2.3) — the asset that stops churn.
3. W3 — opens the compliance market.
4. W4 — daily-habit surfaces.
5. W5 — distribution.
6. W6 — widens the funnel.

Each task is independently shippable: one branch, one commit, one acceptance check.
