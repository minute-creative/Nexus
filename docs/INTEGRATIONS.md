# Works with Nexus — Local API Integrations

Nexus runs an OpenAI-compatible HTTP API locally on your machine:

- **Base URL:** `http://localhost:<api_port>/v1` (default port: `1234`)
- **API Key:** Optional (`api_server.api_key` in **Settings → API Server**). If set, pass `Authorization: Bearer <api_key>`.
- **Available Endpoints:**
  - `GET /v1/models` — Returns the currently loaded model.
  - `POST /v1/chat/completions` — Standard chat completions (streaming & non-streaming).
  - `GET /health` — Server health check.

---

## 1. Continue.dev (VS Code / JetBrains)

Add to `~/.continue/config.json`:

```json
{
  "models": [
    {
      "title": "Nexus Local",
      "provider": "openai",
      "model": "nexus-local",
      "apiBase": "http://localhost:1234/v1",
      "apiKey": "nexus-local"
    }
  ]
}
```

---

## 2. Obsidian (Text Generator / Copilot plugin)

Set your plugin to OpenAI-compatible custom endpoint:

- **Endpoint / Base URL:** `http://localhost:1234/v1`
- **Model ID:** `nexus-local`
- **API Key:** Your Nexus API key (or `nexus-local` if auth is empty)

---

## 3. Open WebUI

Point Open WebUI at your local Nexus server:

```bash
OPENAI_API_BASE_URL=http://localhost:1234/v1
OPENAI_API_KEY=nexus-local
```

---

## 4. Generic OpenAI SDK / Tool Config

```json
{
  "base_url": "http://localhost:1234/v1",
  "api_key": "nexus-local",
  "model": "nexus-local"
}
```
