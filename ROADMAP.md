# Nexus Roadmap

> Nexus isn't a chat app. It's the AI layer for your entire Windows experience.

Local models can't beat cloud AI on raw intelligence. Nexus wins on **context** — knowing the user and their machine better than any cloud service ever could, with complete privacy.

---

## Phase 1 — First Impression (v1.0)
*Goal: Install to first conversation in under 2 minutes. Zero technical knowledge required.*

### 1.1 Zero-Friction Onboarding
- [x] First-run wizard: hardware scan → model recommendation → one-click download → auto-load
- [x] Smart model picker: "Your PC has 16GB RAM + RTX 3060 → Llama 3 8B Q5 recommended" with one button
- [x] Download progress with ETA, auto-load when complete
- [x] Welcome conversation that explains what Nexus is and what it can do, conversationally
- [x] Skip all settings — sane defaults from hardware detection, advanced users find settings later

### 1.2 Installer & System Integration
- [x] Proper Windows installer (Inno Setup or MSIX) with Start Menu entry
- [x] .gguf file association — double-click a model file to load it in Nexus
- [x] Minimize to system tray — Nexus runs as a background utility, not a window
- [x] Start with Windows option (optional, off by default)
- [x] Auto-updater already works — wire it into the installer flow

### 1.3 Reliability
- [x] Graceful OOM handling — detect before crash, suggest smaller model or lower context
- [x] Model load failure recovery — clear error message + "Try a different model?" prompt
- [x] Corrupted KV cache detection and auto-repair
- [x] Crash reporter — on next launch after crash, offer to send anonymous hardware info (opt-in)

### 1.4 UX Polish
- [x] Animated streaming text (subtle fade-in per line, not just append)
- [x] Smooth scroll during generation
- [x] Conversation search (Ctrl+F across all chats)
- [x] Drag-and-drop model files onto the window to load
- [x] Dark/light theme toggle (dark-only is limiting for daytime users)

**Ship when:** A non-technical person can install Nexus and have a working AI conversation without reading any documentation.

---

## Phase 2 — Always There (v1.5)
*Goal: Nexus isn't an app you open. It's an AI layer you access from anywhere on your desktop.*

### 2.1 Global Hotkey & Quick Bar
- [x] `Alt+Space` (configurable) opens a floating input bar from anywhere — like Spotlight/Raycast but for AI
- [x] Type a question, get a response in a compact popup — no need to switch to the full app
- [x] Auto-detect clipboard content: if you just copied text, the bar pre-fills "Ask about: [copied text]"
- [x] Quick actions: "Translate this", "Summarize this", "Fix grammar", "Explain this code"
- [x] Escape dismisses, Enter sends, Tab cycles through quick actions

### 2.2 System-Wide Context Menu
- [x] Right-click selected text anywhere in Windows → "Ask Nexus" submenu
- [x] Context-aware options: selected code gets "Explain" / "Fix" / "Convert to Python", selected text gets "Summarize" / "Translate" / "Rewrite"
- [x] Response appears in a floating panel near the selection — no app switch
- [x] "Send to Nexus" — opens full chat with the selected text as context

### 2.3 Screenshot & Screen Understanding
- [x] Hotkey to capture a region of screen → "What is this?" / "Read this text" / "Explain this error"
- [x] OCR built-in for text extraction from screenshots
- [x] Error detection — if the screenshot contains an error dialog or stack trace, auto-offer to explain and fix

### 2.4 Notification Intelligence
- [x] Optional: monitor clipboard for patterns (error messages, URLs, code snippets) and offer contextual help via subtle toast notification
- [x] "You just copied a Python traceback. Want me to explain it?" — one click to analyze

**Ship when:** Users reach for the hotkey instinctively instead of opening ChatGPT in a browser.

---

## Phase 3 — It Knows Me (v2.0)
*Goal: After a month of use, Nexus understands you better than any cloud AI ever could.*

### 3.1 Persistent Memory System
- [x] Automatic fact extraction from conversations: preferences, projects, people, decisions, style
- [x] Memory stored as local knowledge graph (SQLite + embeddings)
- [x] Memory panel in sidebar: see what Nexus remembers, edit or delete entries
- [x] "Remember that..." / "Forget that..." explicit commands
- [x] Memory injected into system prompt contextually — only relevant memories, not everything
- [x] Privacy-first: all memory is local, exportable, deletable. Memory wipe = one button.

### 3.2 Writing Style Learning
- [x] Analyze user's writing patterns from conversations (formality, length, vocabulary)
- [x] "Match my style" toggle — responses adapt to how the user writes
- [x] Per-project style: professional for work project, casual for personal
- [x] Offer one-click LoRA fine-tuning after 500+ messages (advanced, opt-in)

### 3.3 Conversation Intelligence
- [x] Cross-conversation search: "What did I decide about the database schema?"
- [x] Auto-link related conversations: "This is similar to your chat from Oct 15"
- [x] Conversation summaries generated on close — browse past chats by topic, not just title
- [x] "Continue where I left off" — Nexus remembers unfinished tasks across conversations

### 3.4 User Profiles
- [x] Multiple profiles (Work / Personal / Creative) with separate memory, style, and model settings
- [x] Profile auto-detection based on time of day or active applications (optional)

**Ship when:** Users say "It feels like it knows me" — the AI responds with awareness of their history, preferences, and ongoing projects without being told.

---

## Phase 3.5 — Sync Across Devices (v2.1)
*Goal: Your AI, your data, everywhere. Like cloud saves for games — but for your local AI.*

### 3.5.1 Git-Based Sync
- [x] All Nexus data lives in `~/.nexus/` as portable files: conversations (JSON), memory (markdown), settings (JSON), model configs (JSON)
- [x] One-click "Enable Sync" → user picks a private GitHub/GitLab repo (or creates one)
- [x] Background git sync: auto-commit on conversation save, push/pull every 5 minutes or on app focus
- [x] Conflict resolution: append-only for conversations (no conflicts), last-write-wins for settings, 3-way merge for memory edits
- [x] Sync status indicator in sidebar: "Synced ✓" / "Syncing..." / "Conflict (click to resolve)"
- [x] `.gitignore` for device-specific files: model files, file index, vector DB, KV cache, temp files

### 3.5.2 Alternative Sync Methods
- [x] Cloud folder sync: point Nexus data dir at Dropbox/OneDrive/Google Drive folder — no config needed
- [x] Manual export/import: export entire vault as a single .nexus-backup zip, import on another device
- [x] LAN sync (stretch): mDNS device discovery on local network, direct peer-to-peer transfer over HTTPS

### 3.5.3 Multi-Device Setup
- [x] New device flow: install Nexus → "Connect to existing vault" → enter repo URL or cloud folder → all conversations and memories appear
- [x] Model recommendation adapts per device: desktop gets 7B Q5, laptop gets 3B Q4 — same conversations, different models
- [x] Device registry: each device has an ID, settings show which devices are connected
- [x] Selective sync: choose which conversations/memories to sync (some things stay on one device only)

**What syncs:** Conversations, memory vault, settings, model configs, custom prompts, profiles.
**What does NOT sync:** Model files (3-7GB — too large), file index / vector DB (device-specific, rebuilt locally), KV cache.

**Ship when:** Users set up Nexus on a second device and all their conversations and memories appear within a minute. It feels like cloud saves for games.

---

## Phase 4 — It Knows My Files (v2.5)
*Goal: Nexus understands everything on your computer. Ask questions about your own data.*

### 4.1 Local Document Indexing
- [x] Permission-based folder indexing: user chooses which folders to index (Documents, Desktop, Projects, etc.)
- [x] Background indexer: watches for new/changed files, re-indexes incrementally
- [x] Supported formats: PDF, DOCX, XLSX, TXT, MD, code files, emails (.eml)
- [x] Local embedding model (all-MiniLM or similar) runs alongside chat model
- [x] Vector store: SQLite-vec or ChromaDB, all local

### 4.2 Document Chat (RAG)
- [x] Drag a file into chat → "Summarize this" / "Find the key points" / "What does section 3 say?"
- [x] "Search my files for..." — semantic search across indexed documents
- [x] "What was that PDF about taxes I downloaded last month?" — finds and summarizes it
- [x] Multi-document queries: "Compare these two contracts" / "What do all my meeting notes say about Project X?"
- [x] Citation: responses reference specific files and page numbers

### 4.3 Codebase Understanding
- [x] Index a project folder → understand the codebase structure
- [x] "How does the authentication flow work?" → answer with file references
- [x] "Find all the places where we handle errors" → semantic code search
- [x] Git-aware: understands branches, recent changes, blame

### 4.4 Smart Folders
- [x] "Watch this folder" — Nexus monitors a folder and can answer questions about new files
- [x] Auto-summarize new documents as they appear
- [x] "Alert me if any new file in Downloads mentions an invoice over $500"

**Ship when:** Users stop using Windows Search and use Nexus instead, because it actually understands their files instead of just matching filenames.

---

## Phase 5 — It Does Things (v3.0)
*Goal: Nexus doesn't just talk — it acts. It's a local AI agent that controls your computer.*

### 5.1 Built-in Tools
- [x] File operations: create, rename, move, organize files based on natural language
- [x] Web search: fetch and summarize web pages (privacy: user controls which search engine)
- [x] Calculator / unit converter / timezone converter
- [x] Calendar integration: "What's on my schedule tomorrow?"
- [x] Email drafting: compose emails based on conversation context

### 5.2 App Integration
- [x] Generate content for other apps: "Create a PowerPoint from these bullet points"
- [x] Fill forms: "Fill this out with my usual info" using remembered personal details
- [x] Clipboard workflows: "Take what I just copied, translate to Spanish, copy the result"

### 5.3 Automation & Workflows
- [x] "Every morning, summarize my unread emails" — recurring tasks
- [x] "When I save a file to ~/Screenshots, OCR it and add to my notes" — event-driven automation
- [x] Visual workflow builder for chaining actions
- [x] Shareable workflows — export/import automation recipes

### 5.4 Computer Use (Advanced)
- [x] Screen reading: Nexus can see what's on screen and interact with UI elements
- [x] "Click the submit button" / "Fill in the username field with..." 
- [x] Sandboxed by default: user approves each action before execution
- [x] Record & replay: watch the user do a task once, then repeat it

**Ship when:** Users delegate real tasks to Nexus and trust it to complete them. "Nexus, organize my Downloads folder" just works.

---

## North Star Metrics

| Phase | Key Metric | Target |
|-------|-----------|--------|
| Phase 1 | Install-to-first-message time | < 2 minutes |
| Phase 2 | Daily active usage (hotkey invocations) | 20+ per day |
| Phase 3 | Conversation retention (users who return next day) | > 60% |
| Phase 3.5 | Multi-device users (syncing 2+ devices) | > 30% of active users |
| Phase 4 | File queries per week | 10+ per user |
| Phase 5 | Tasks delegated per week | 5+ per user |

## Design Principles

1. **Privacy is the product** — Every feature must work 100% offline. No telemetry by default. No cloud dependency. This is the entire reason Nexus exists.
2. **Smart defaults, no setup** — The app should work perfectly out of the box. Settings exist for power users, not as a requirement.
3. **Meet users where they are** — Don't make people come to the Nexus window. Bring AI to whatever they're already doing (hotkey, context menu, notifications).
4. **Earn trust incrementally** — Start with chat (safe). Then offer memory (ask permission). Then file access (ask permission). Then computer control (ask permission for every action). Never overstep.
5. **Local model limitations are features** — Smaller context = forces better memory system. Slower = forces smarter caching. Less capable = forces better UX to compensate. Work with the constraints, not against them.

---

## Phase A — Deepen the core (next 60 days)
*These make existing users stay and pay more.*

#### AI Capabilities
- [x] **Code execution sandbox** — Run Python/JS in-app, show output in chat. Developers love this.
- [x] **Vision / image understanding** — Wire LLaVA/MobileVLM models for "what's in this screenshot?" beyond the current screen capture
- [x] **Local embeddings model** — Better RAG with a dedicated embedding model (nomic-embed, all-MiniLM) rather than keyword search
- [x] **Web page reader** — Paste a URL, Nexus fetches and reads it. No browser MCP needed.

#### UX
- [x] **Canvas / artifact mode** — Generate documents, code, tables in a side panel users can edit live (like Claude's artifacts)
- [x] **Conversation branching visualizer** — Tree view of branches instead of a list. Power users use branching heavily.
- [x] **Encrypted memory vault** — Password-protect the vault. Critical for lawyers/doctors.
- [ ] **Keyboard-first mode** — Everything accessible without mouse. j/k navigation, fuzzy search, vim-style.

---

## Phase B — Platform expansion (60–120 days)
*These unlock new customer segments.*

#### Developer Tools
- [x] **VS Code extension** — Highest-leverage distribution move. 75M VS Code users, no cloud, no Copilot privacy concerns. Talks to Nexus at localhost:1234.
- [x] **CLI tool** — `nexus "explain this error"` from terminal. Pipes stdin, outputs to stdout. Developers wire it into everything.
- [ ] **Plugin system** — User-installable plugins (custom tools, UI panels, model adapters). Builds a community and ecosystem.
- [x] **Custom function calling** — Define your own tools in JSON that the model can call. Bridges local AI with local scripts.

#### Model Management
- [x] **In-app model marketplace** — Browse HuggingFace models by category (coding, writing, reasoning), one-click download, community ratings
- [x] **Auto model selection** — Nexus picks the best loaded model for the task type (fast model for simple tasks, large for complex)
- [x] **LoRA fine-tuning UI** — Train on your own documents/style. The "make it sound like me" killer feature.

---

## Phase C — Multi-platform (120–180 days)
*These multiply addressable market.*

- [ ] **macOS port** — Already on roadmap. 20% of target users. Requires Metal GPU backend.
- [ ] **Linux port** — Developer community, easy lift from Windows codebase.
- [x] **Local web UI** — Access Nexus from any browser on the same network. Phone, tablet, second monitor.
- [ ] **Self-hosted team server** — One person runs Nexus on a home server, whole team uses it. No cloud, same privacy guarantee.

---

## Phase D — Enterprise / monetization unlock (6+ months)
*These turn Nexus into a company.*

#### Teams
- [x] **Shared vault + model configs** — Team admin pushes settings, models, persona to all members
- [x] **Audit log** — Every interaction logged locally. Compliance requirement for finance/legal/healthcare.
- [ ] **SSO / Active Directory** — IT can manage Nexus like any enterprise app.
- [ ] **Role-based access** — Admin controls which models/features each user sees.

#### Advanced AI
- [x] **Autonomous agents** — Multi-step tasks with tool use: "research this topic, write a report, save it as PDF"
- [x] **Active window context** — Nexus knows what app you have open and offers relevant help without you asking
- [ ] **Email + calendar integration** — Read your Outlook/Gmail inbox, draft replies, prep for meetings
- [x] **Computer use** — Full PC control via AI for automation

---

## The 3 Bets That Change the Trajectory

If I had to pick three things that separate Nexus from "another local AI app" into a real business:

1. **VS Code extension** — Distribution play. Developers are the most viral segment. One developer installs Nexus for the extension, their whole team follows.
2. **LoRA fine-tuning UI** — The "make the AI yours" moment. When someone trains a model on their own writing or codebase, they never leave. Churn drops to near zero.
3. **Self-hosted team server** — This is how $49 becomes $49 × 20 people × annual subscription. The enterprise market for private local AI is completely unserved right now.

---

### Revenue Milestones

| Milestone | Trigger |
|-----------|---------|
| $10K MRR | macOS port ships; 3 MCP connectors live |
| $50K MRR | VS Code extension hits 5K installs; teams plan at $149/mo |
| $100K MRR | Self-hosted server ships; enterprise pipeline active |
| $500K MRR | LoRA fine-tuning drives zero churn; 3-person sales team |

---

## Competitive Learnings

Patterns worth borrowing from other local-AI tools. Backlog, not committed scope.

### From Hermes Desktop (Nous Research — GUI client for the Hermes Agent)

Hermes Desktop is a *client* that routes to a backend you supply (LM Studio, Ollama, llama.cpp, vLLM, or cloud providers). Nexus is the opposite: a self-contained appliance that bundles the engine + hardware auto-tuner + UI. That framing is our moat; these are the ideas worth taking from Hermes without losing it.

1. **Slash-command palette in the chat input** — Hermes ships 22 inline `/commands`. Highest-leverage, lowest-effort borrow: inline commands for model-switch, new-branch, summarize, run-tool. Advances our backlogged keyboard-first mode. We have a prompt library; this is faster and more discoverable.
2. **One identity across CLI + app** — Hermes shares config, keys, sessions, and memory between CLI and desktop. Our `nexus_cli.py` is a separate world. Build a shared state layer so a conversation is resumable across both surfaces.
3. **Make voice first-class** — Hermes headlines local-transcription voice input. We already have `transcriber.py` (whisper); promote it to a visible mic button in the input bar. Cheap because the backend exists.
4. **Agent maturity + tool-capable default model** — Hermes leans on models tuned for tool-calling, so its agent "just works." Our agent-loop plumbing is verified but needs a capable model (the 0.5B test model couldn't emit tool calls). Recommend/bundle a tool-calling model (Hermes 2 Pro, Qwen2.5-Instruct) for agent mode, and add visible tool-call UI (show the call, approve/deny).
5. **Connectability as positioning** — Hermes can point at any OpenAI-compatible local server. Nexus *is* one (`localhost:1234/v1`). Don't just have the API — harden and market it so Hermes, Continue.dev, Open WebUI etc. treat Nexus as their engine. Turns a competitor into a client. ("Be the engine other tools connect to.")

**Tension to NOT copy blindly — cloud provider routing.** Hermes connects to OpenAI/Anthropic/Gemini. That contradicts Nexus's privacy-first, local-only identity. If ever adopted, make it an explicit opt-in "bring your own key" toggle, walled off the same way as LAN access (safe default, conscious opt-in). The differentiator is zero-config local; cloud routing dilutes it.
