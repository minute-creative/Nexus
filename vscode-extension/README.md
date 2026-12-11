# Nexus AI — VS Code Extension

Connect VS Code to your local Nexus AI instance.

## Requirements

Nexus must be running on your machine with the API server enabled (default: `localhost:1234`).

## Features

- **Chat panel** in the sidebar — ask anything, see streaming responses
- **Right-click commands** on any selected code:
  - Ask Nexus about selection (`Ctrl+Shift+A`)
  - Explain this code
  - Fix this error
  - Generate documentation
  - Refactor this code
- **Status bar** shows connection status
- **Keyboard shortcut** `Ctrl+Shift+N` to open chat

## Setup

1. Install and start Nexus on your machine
2. Enable the API server in Nexus Settings → API Server
3. Install this extension
4. Click the Nexus icon in the Activity Bar

## Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `nexus.apiUrl` | `http://localhost:1234/v1` | Nexus API endpoint |
| `nexus.apiKey` | `` | Optional API key |
| `nexus.model` | `nexus-local` | Model name |
| `nexus.maxTokens` | `2048` | Max response tokens |

## Privacy

All requests go to your local machine. No data is sent to any external server.
