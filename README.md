# Nexus

A Windows-native AI chat application optimized for local LLMs (Qwen3, Gemma GGUF) with a dark UI, MCP connections, RAM+SSD context management, and git-style conversation branching.

## Features

| Feature | Details |
|---|---|
| **Models** | Qwen3, Gemma and any GGUF via llama-cpp-python |
| **RAM+SSD mode** | mmap loads hot weights into RAM; KV cache serialized to SSD between turns |
| **Thinking modes** | Low / Medium / High — Qwen3 native `/think` token, parameter-based for others |
| **Branching** | Fork conversations at any message, switch branches, AI-powered merge |
| **MCP** | Claude Desktop, GitHub, Google Docs/Sheets, Figma, Webflow, Mangools |
| **Local API** | OpenAI-compatible at `http://localhost:1234/v1` |
| **Browser tool** | Passive snapshot + autonomous Playwright agent mode |
| **Auto-configure** | Reads GGUF metadata + machine specs → optimal settings |

## Setup

```bat
# 1. Install Python 3.11+
# 2. Run setup
setup.bat

# 3. Launch
python main.py
```

## First Run

1. Open **Settings → Model** → browse to your `.gguf` file
2. Go to **Settings → System** → click **Auto-Configure for My Machine**
3. Click **Load Model**
4. Start chatting

## RAM+SSD Explained

Nexus uses `use_mmap=True, use_mlock=False` so the OS pages model weights between RAM and SSD automatically. After each reply, the KV cache (conversation state) is serialized to `~/.nexus/kvcache/{conv_id}_{branch}.bin` and freed from RAM. It's reloaded before the next inference. This means:

- **Context is never lost** between sessions
- **RAM is freed** between generations  
- **Context size scales** beyond available RAM

## Thinking Modes

| Mode | Temperature | Think tokens | Use case |
|---|---|---|---|
| Low | 0.3 | Off | Fast, factual answers |
| Medium | 0.6 | On (2048) | Balanced reasoning |
| High | 0.8 | On (8192) | Deep analysis |

Qwen3 models use native `/think` / `/no_think` control tokens. Other models receive a system prompt instruction.

## Branching

- Click **+** in the branch panel to fork the current conversation
- Switch branches to explore different directions
- Right-click a branch → **Merge** to AI-summarize it back into the current branch
- KV cache is saved per-branch as separate `.bin` files

## MCP Servers

Configure in **Settings → MCP**. Presets available for:
- Claude Desktop (stdio)
- GitHub (stdio, requires `GITHUB_PERSONAL_ACCESS_TOKEN`)
- Google Docs / Sheets (stdio)
- Figma / Webflow / Mangools (SSE, requires API tokens)

## Local API

Enable in **Settings → API Server**. Compatible with any OpenAI client:

```python
from openai import OpenAI
client = OpenAI(base_url="http://localhost:1234/v1", api_key="none")
response = client.chat.completions.create(
    model="nexus-local",
    messages=[{"role": "user", "content": "Hello"}]
)
```

## Build

```bat
build.bat
# Output: dist\Nexus.exe
```

## Optimized For

- ASUS Zenbook 14 OLED Intel
- Intel Iris Xe GPU (Vulkan backend)
- 16 GB RAM
