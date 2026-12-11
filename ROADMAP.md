# Nexus Roadmap

> Nexus isn't a chat app. It's the AI layer for your entire Windows experience.

Local models can't beat cloud AI on raw intelligence. Nexus wins on **context** — knowing the user and their machine better than any cloud service ever could, with complete privacy.

---

## Phase 1 — First Impression (v1.0)
*Goal: Install to first conversation in under 2 minutes. Zero technical knowledge required.*

### 1.1 Zero-Friction Onboarding
- [ ] First-run wizard: hardware scan → model recommendation → one-click download → auto-load
- [ ] Smart model picker: "Your PC has 16GB RAM + RTX 3060 → Llama 3 8B Q5 recommended" with one button
- [ ] Download progress with ETA, auto-load when complete
- [ ] Welcome conversation that explains what Nexus is and what it can do, conversationally
- [ ] Skip all settings — sane defaults from hardware detection, advanced users find settings later

### 1.2 Installer & System Integration
- [ ] Proper Windows installer (Inno Setup or MSIX) with Start Menu entry
- [ ] .gguf file association — double-click a model file to load it in Nexus
- [ ] Minimize to system tray — Nexus runs as a background utility, not a window
- [ ] Start with Windows option (optional, off by default)
- [ ] Auto-updater already works — wire it into the installer flow

### 1.3 Reliability
- [ ] Graceful OOM handling — detect before crash, suggest smaller model or lower context
- [ ] Model load failure recovery — clear error message + "Try a different model?" prompt
- [ ] Corrupted KV cache detection and auto-repair
- [ ] Crash reporter — on next launch after crash, offer to send anonymous hardware info (opt-in)

### 1.4 UX Polish
- [ ] Animated streaming text (subtle fade-in per line, not just append)
- [ ] Smooth scroll during generation
- [ ] Conversation search (Ctrl+F across all chats)
- [ ] Drag-and-drop model files onto the window to load
- [ ] Dark/light theme toggle (dark-only is limiting for daytime users)

**Ship when:** A non-technical person can install Nexus and have a working AI conversation without reading any documentation.

---

## Phase 2 — Always There (v1.5)
*Goal: Nexus isn't an app you open. It's an AI layer you access from anywhere on your desktop.*

### 2.1 Global Hotkey & Quick Bar
- [ ] `Alt+Space` (configurable) opens a floating input bar from anywhere — like Spotlight/Raycast but for AI
- [ ] Type a question, get a response in a compact popup — no need to switch to the full app
- [ ] Auto-detect clipboard content: if you just copied text, the bar pre-fills "Ask about: [copied text]"
- [ ] Quick actions: "Translate this", "Summarize this", "Fix grammar", "Explain this code"
- [ ] Escape dismisses, Enter sends, Tab cycles through quick actions

### 2.2 System-Wide Context Menu
- [ ] Right-click selected text anywhere in Windows → "Ask Nexus" submenu
- [ ] Context-aware options: selected code gets "Explain" / "Fix" / "Convert to Python", selected text gets "Summarize" / "Translate" / "Rewrite"
- [ ] Response appears in a floating panel near the selection — no app switch
- [ ] "Send to Nexus" — opens full chat with the selected text as context

### 2.3 Screenshot & Screen Understanding
- [ ] Hotkey to capture a region of screen → "What is this?" / "Read this text" / "Explain this error"
- [ ] OCR built-in for text extraction from screenshots
- [ ] Error detection — if the screenshot contains an error dialog or stack trace, auto-offer to explain and fix

### 2.4 Notification Intelligence
- [ ] Optional: monitor clipboard for patterns (error messages, URLs, code snippets) and offer contextual help via subtle toast notification
- [ ] "You just copied a Python traceback. Want me to explain it?" — one click to analyze

**Ship when:** Users reach for the hotkey instinctively instead of opening ChatGPT in a browser.

---

## Phase 3 — It Knows Me (v2.0)
*Goal: After a month of use, Nexus understands you better than any cloud AI ever could.*

### 3.1 Persistent Memory System
- [ ] Automatic fact extraction from conversations: preferences, projects, people, decisions, style
- [ ] Memory stored as local knowledge graph (SQLite + embeddings)
- [ ] Memory panel in sidebar: see what Nexus remembers, edit or delete entries
- [ ] "Remember that..." / "Forget that..." explicit commands
- [ ] Memory injected into system prompt contextually — only relevant memories, not everything
- [ ] Privacy-first: all memory is local, exportable, deletable. Memory wipe = one button.

### 3.2 Writing Style Learning
- [ ] Analyze user's writing patterns from conversations (formality, length, vocabulary)
- [ ] "Match my style" toggle — responses adapt to how the user writes
- [ ] Per-project style: professional for work project, casual for personal
- [ ] Offer one-click LoRA fine-tuning after 500+ messages (advanced, opt-in)

### 3.3 Conversation Intelligence
- [ ] Cross-conversation search: "What did I decide about the database schema?"
- [ ] Auto-link related conversations: "This is similar to your chat from Oct 15"
- [ ] Conversation summaries generated on close — browse past chats by topic, not just title
- [ ] "Continue where I left off" — Nexus remembers unfinished tasks across conversations

### 3.4 User Profiles
- [ ] Multiple profiles (Work / Personal / Creative) with separate memory, style, and model settings
- [ ] Profile auto-detection based on time of day or active applications (optional)

**Ship when:** Users say "It feels like it knows me" — the AI responds with awareness of their history, preferences, and ongoing projects without being told.

---

## Phase 3.5 — Sync Across Devices (v2.1)
*Goal: Your AI, your data, everywhere. Like cloud saves for games — but for your local AI.*

### 3.5.1 Git-Based Sync
- [ ] All Nexus data lives in `~/.nexus/` as portable files: conversations (JSON), memory (markdown), settings (JSON), model configs (JSON)
- [ ] One-click "Enable Sync" → user picks a private GitHub/GitLab repo (or creates one)
- [ ] Background git sync: auto-commit on conversation save, push/pull every 5 minutes or on app focus
- [ ] Conflict resolution: append-only for conversations (no conflicts), last-write-wins for settings, 3-way merge for memory edits
- [ ] Sync status indicator in sidebar: "Synced ✓" / "Syncing..." / "Conflict (click to resolve)"
- [ ] `.gitignore` for device-specific files: model files, file index, vector DB, KV cache, temp files

### 3.5.2 Alternative Sync Methods
- [ ] Cloud folder sync: point Nexus data dir at Dropbox/OneDrive/Google Drive folder — no config needed
- [ ] Manual export/import: export entire vault as a single .nexus-backup zip, import on another device
- [ ] LAN sync (stretch): mDNS device discovery on local network, direct peer-to-peer transfer over HTTPS

### 3.5.3 Multi-Device Setup
- [ ] New device flow: install Nexus → "Connect to existing vault" → enter repo URL or cloud folder → all conversations and memories appear
- [ ] Model recommendation adapts per device: desktop gets 7B Q5, laptop gets 3B Q4 — same conversations, different models
- [ ] Device registry: each device has an ID, settings show which devices are connected
- [ ] Selective sync: choose which conversations/memories to sync (some things stay on one device only)

**What syncs:** Conversations, memory vault, settings, model configs, custom prompts, profiles.
**What does NOT sync:** Model files (3-7GB — too large), file index / vector DB (device-specific, rebuilt locally), KV cache.

**Ship when:** Users set up Nexus on a second device and all their conversations and memories appear within a minute. It feels like cloud saves for games.

---

## Phase 4 — It Knows My Files (v2.5)
*Goal: Nexus understands everything on your computer. Ask questions about your own data.*

### 4.1 Local Document Indexing
- [ ] Permission-based folder indexing: user chooses which folders to index (Documents, Desktop, Projects, etc.)
- [ ] Background indexer: watches for new/changed files, re-indexes incrementally
- [ ] Supported formats: PDF, DOCX, XLSX, TXT, MD, code files, emails (.eml)
- [ ] Local embedding model (all-MiniLM or similar) runs alongside chat model
- [ ] Vector store: SQLite-vec or ChromaDB, all local

### 4.2 Document Chat (RAG)
- [ ] Drag a file into chat → "Summarize this" / "Find the key points" / "What does section 3 say?"
- [ ] "Search my files for..." — semantic search across indexed documents
- [ ] "What was that PDF about taxes I downloaded last month?" — finds and summarizes it
- [ ] Multi-document queries: "Compare these two contracts" / "What do all my meeting notes say about Project X?"
- [ ] Citation: responses reference specific files and page numbers

### 4.3 Codebase Understanding
- [ ] Index a project folder → understand the codebase structure
- [ ] "How does the authentication flow work?" → answer with file references
- [ ] "Find all the places where we handle errors" → semantic code search
- [ ] Git-aware: understands branches, recent changes, blame

### 4.4 Smart Folders
- [ ] "Watch this folder" — Nexus monitors a folder and can answer questions about new files
- [ ] Auto-summarize new documents as they appear
- [ ] "Alert me if any new file in Downloads mentions an invoice over $500"

**Ship when:** Users stop using Windows Search and use Nexus instead, because it actually understands their files instead of just matching filenames.

---

## Phase 5 — It Does Things (v3.0)
*Goal: Nexus doesn't just talk — it acts. It's a local AI agent that controls your computer.*

### 5.1 Built-in Tools
- [ ] File operations: create, rename, move, organize files based on natural language
- [ ] Web search: fetch and summarize web pages (privacy: user controls which search engine)
- [ ] Calculator / unit converter / timezone converter
- [ ] Calendar integration: "What's on my schedule tomorrow?"
- [ ] Email drafting: compose emails based on conversation context

### 5.2 App Integration
- [ ] Generate content for other apps: "Create a PowerPoint from these bullet points"
- [ ] Fill forms: "Fill this out with my usual info" using remembered personal details
- [ ] Clipboard workflows: "Take what I just copied, translate to Spanish, copy the result"

### 5.3 Automation & Workflows
- [ ] "Every morning, summarize my unread emails" — recurring tasks
- [ ] "When I save a file to ~/Screenshots, OCR it and add to my notes" — event-driven automation
- [ ] Visual workflow builder for chaining actions
- [ ] Shareable workflows — export/import automation recipes

### 5.4 Computer Use (Advanced)
- [ ] Screen reading: Nexus can see what's on screen and interact with UI elements
- [ ] "Click the submit button" / "Fill in the username field with..." 
- [ ] Sandboxed by default: user approves each action before execution
- [ ] Record & replay: watch the user do a task once, then repeat it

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

## Product Roadmap — High-Power User Features

### Phase A — Deepen the core (next 60 days)

#### AI Capabilities
- [ ] **Code execution sandbox** — Run Python/JS in-app, show output inline in chat
- [ ] **Vision / image understanding** — Wire LLaVA/MobileVLM for deeper image analysis
- [ ] **Local embeddings model** — Dedicated embedding model (nomic-embed, all-MiniLM) for semantic RAG
- [ ] **Web page reader** — Paste URL → Nexus fetches and reads the page

#### UX
- [ ] **Canvas / artifact mode** — Generate and edit documents, code, tables in a side panel
- [ ] **Conversation branching visualizer** — Tree view instead of flat branch list
- [ ] **Encrypted memory vault** — Password-protect the vault (critical for lawyers/doctors)
- [ ] **Keyboard-first mode** — Full keyboard navigation, j/k, fuzzy search, vim-style bindings

---

### Phase B — Platform expansion (60–120 days)

#### Developer Tools
- [x] **VS Code extension** — Sidebar chat + right-click commands (Ask, Explain, Fix, Refactor, Docs)
- [ ] **CLI tool** — `nexus "explain this error"` from terminal; pipe stdin/stdout
- [ ] **Plugin system** — User-installable plugins (custom tools, UI panels, model adapters)
- [ ] **Custom function calling** — Define your own tools in JSON for the model to call

#### Model Management
- [ ] **In-app model marketplace** — Browse HuggingFace by category, one-click download, community ratings
- [ ] **Auto model selection** — Nexus picks the right loaded model based on task type
- [x] **LoRA fine-tuning UI** — Train on your documents/conversations; save adapter

---

### Phase C — Multi-platform (120–180 days)

- [ ] **macOS port** — Metal GPU backend via llama-cpp-python
- [ ] **Linux port** — Community build, Vulkan + CUDA backends
- [ ] **Local web UI** — Access Nexus from any browser on the same network
- [ ] **Self-hosted team server** — One instance, whole team connects locally; no cloud

---

### Phase D — Enterprise (6+ months)

- [ ] **Shared vault + centralised model configs** — Admin pushes settings to team members
- [ ] **Audit log** — Every interaction logged locally; compliance for finance/legal/healthcare
- [ ] **SSO / Active Directory** — IT-managed authentication
- [ ] **Role-based access** — Control which models/features each user sees
- [ ] **Autonomous agents** — Multi-step tasks with tool use and planning
- [ ] **Active window context** — Nexus knows what app you're in, offers contextual help
- [ ] **Email + calendar integration** — Read Outlook/Gmail, draft replies, meeting prep
- [ ] **Computer use** — Full PC control for automation tasks

---

### Revenue Milestones

| Milestone | Trigger |
|-----------|---------|
| $10K MRR | macOS port ships; 3 MCP connectors live |
| $50K MRR | VS Code extension hits 5K installs; teams plan at $149/mo |
| $100K MRR | Self-hosted server ships; enterprise pipeline active |
| $500K MRR | LoRA fine-tuning drives zero churn; 3-person sales team |
