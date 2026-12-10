# Nexus — Vision & Roadmap

## Why We're Building This

Most local AI tools make you choose between capability and control. Jan, LM Studio, and Ollama are great starting points but hit walls fast:

- **Context is fragile** — close the app, lose your thread
- **RAM is a hard ceiling** — 8B models eat your whole machine
- **No branching** — one conversation, one direction, no way to explore alternatives
- **MCP is an afterthought** — bolted on, not designed in
- **Thinking is binary** — either the model thinks or it doesn't

Nexus is built for people who use AI as a serious thinking tool, not just a chat toy. It's optimized for the hardware most people actually have — a mid-range laptop like the ASUS Zenbook 14 OLED Intel — not a $4,000 workstation with a 4090.

---

## Core Philosophy

**1. Context is precious — never lose it**
Every conversation turn is serialized to SSD. Close the app, come back tomorrow, pick up exactly where you left off. KV cache = long-term memory that actually works.

**2. RAM + SSD > RAM alone**
Using mmap, the OS manages what stays hot in RAM and what pages to SSD. Combined with per-turn KV cache persistence, you get context windows far larger than your physical RAM would normally allow.

**3. Branching is thinking**
Good ideas don't happen in a straight line. Fork a conversation, explore a direction, merge the best insights back. Git-style branching for thought.

**4. Thinking depth should be a dial, not a switch**
Low for quick lookups, High for hard problems. Qwen3's native `/think` token makes this real — not a prompt hack.

**5. The browser is a first-class tool**
AI that can see and interact with the web is categorically more useful. Passive snapshots for context injection, full autonomous agent mode for multi-step tasks.

---

## Who This Is For

- Developers who want a local Claude-like experience without the subscription
- Researchers who need persistent, branchable context across long projects
- Power users on mid-range Intel laptops (Zenbook, Spectre, XPS) who want the most out of their hardware
- Anyone who's frustrated that local AI tools feel like toys compared to Claude or GPT-4

---

## Current Status (v0.1)

| Feature | Status |
|---|---|
| Dark UI with accent colors | ✅ Done |
| GGUF model loading (Qwen3, Gemma) | ✅ Done |
| RAM+SSD mode (mmap + KV cache SSD) | ✅ Done |
| Thinking modes Low/Med/High | ✅ Done |
| Git-style branching + AI merge | ✅ Done |
| Auto-configure for Zenbook Intel | ✅ Done |
| OpenAI-compatible local API | ✅ Done |
| MCP: GitHub, Google Docs/Sheets, Figma, Webflow, Mangools | ✅ Done |
| Browser tool: passive + agent mode | ✅ Done |
| Auto-compression at 70% context | ✅ Done |
| Conversation persistence (JSON) | ✅ Done |

---

## Roadmap

### v0.2 — Polish & Stability
- [ ] Windows installer (NSIS or WiX)
- [ ] Model download manager (HuggingFace Hub integration)
- [ ] Proper markdown rendering with syntax highlighting (code blocks, tables)
- [ ] Image input support (LLaVA, Qwen-VL models)
- [ ] Search across conversation history
- [ ] Export conversation as Markdown / PDF

### v0.3 — Power Features
- [ ] Multi-model routing — fast model for simple queries, slow model for hard ones
- [ ] Prompt templates / system prompt library
- [ ] Tool use / function calling (OpenAI-compatible tool definitions)
- [ ] MCP tool calls surfaced in UI with approval flow
- [ ] Browser agent history + replay
- [ ] Project workspaces (group related conversations)

### v0.4 — Collaboration & Sharing
- [ ] Export branches as shareable Markdown
- [ ] Import conversations from Claude, ChatGPT exports
- [ ] Sync conversations across devices (optional, E2E encrypted)
- [ ] Team workspaces (shared MCP servers, shared model configs)

### v1.0 — Platform
- [ ] Plugin system for custom tools
- [ ] Custom model fine-tuning workflow (LoRA via llama.cpp)
- [ ] Voice input / output
- [ ] Mobile companion app (read-only conversation sync)
- [ ] Linux and macOS support

---

## Hardware Targets

| Device | RAM | GPU | Expected performance |
|---|---|---|---|
| ASUS Zenbook 14 OLED Intel (primary) | 16 GB | Intel Iris Xe | 9 GPU layers, 8192 ctx, ~8 tok/s |
| Any Intel 12th/13th gen laptop | 16 GB | Intel Iris Xe | Similar |
| AMD Ryzen 7 laptop | 16 GB | Radeon 680M | ROCm path (planned) |
| Desktop with NVIDIA GPU | 32 GB | RTX 3060+ | Full CUDA, all layers |

---

## Model Recommendations

| Model | Size | Use case | Settings |
|---|---|---|---|
| Qwen3-8B-Q4_K_M | ~5 GB | Daily driver, thinking mode | 9 GPU layers, 16k ctx |
| Qwen3-4B-Q5_K_M | ~3 GB | Fast responses, low latency | 12 GPU layers, 32k ctx |
| Gemma-3-9B-Q4_K_M | ~5.5 GB | Creative tasks, writing | 8 GPU layers, 8k ctx |
| Qwen3-14B-Q3_K_M | ~6 GB | Hard reasoning (needs RAM+SSD) | 6 GPU layers, 8k ctx |

---

## Contributing

This project is early. The best contributions right now:

1. **Test on your hardware** — report what works, what doesn't, what settings worked
2. **Model compatibility** — test GGUF files beyond Qwen3 and Gemma
3. **Windows bugs** — UI edge cases, path issues, install problems
4. **MCP servers** — test the preset connections, add new ones

Open an issue before a large PR so we can align on direction.

---

## Technical Decisions

**Why PySide6 and not Electron?**
Native Windows performance. No Chromium overhead. Direct Qt rendering is faster and uses less RAM — which matters when the model is already eating 5+ GB.

**Why llama-cpp-python and not Ollama?**
Direct control over mmap, KV cache serialization, and GPU layer count. Ollama abstracts too much of what we need to expose.

**Why FastAPI for the local API?**
OpenAI compatibility means any existing tool (Cursor, Continue.dev, custom scripts) works against Nexus out of the box with one URL change.

**Why not support cloud models?**
We might add it. But the core value is local-first. Cloud is solved. Local inference on consumer hardware, done well, is not.
