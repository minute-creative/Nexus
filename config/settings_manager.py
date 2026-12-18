import json
import os
import secrets
import uuid
from pathlib import Path

SETTINGS_VERSION = 3  # increment when DEFAULT_SETTINGS shape changes incompatibly

DEFAULT_SETTINGS = {
    "appearance": {
        "accent": "#8B5CF6",
        "font_size": 14,
        "theme": "dark",    # "dark" | "light" | "system"
    },
    "model": {
        "path": "",
        "n_ctx": 8192,
        "n_threads": 4,
        "n_gpu_layers": 0,
        "use_mmap": True,
        "use_mlock": False,
        "memory_mode": "ram_ssd",  # full_ram | ram_ssd | ssd_only
        "temperature": 0.7,
        "top_p": 0.9,
        "top_k": 40,
        "repeat_penalty": 1.1,
        "max_tokens": 2048,
    },
    "api_server": {
        "enabled": False,
        "port": 1234,
        "api_key": "",
    },
    "mcp_servers": [],
    "thinking_mode": "medium",
    "auto_configured": False,
    "first_run_complete": False,
    "minimize_to_tray": True,
    "prompt_templates": [],
    "workspaces": [],
    "default_system_prompt": (
        "You are MiniKeep.ai, a private AI assistant that runs entirely on the user's own "
        "computer, fully offline. Be helpful, direct, and honest. If you do not know "
        "something, say so. You have no internet access unless a tool explicitly provides it."
    ),
    "current_workspace": None,
}

MCP_PRESETS = {
    "GitHub": {
        "name": "GitHub",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-github"],
        "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": ""},
    },
    "Google Drive": {
        "name": "Google Drive",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-gdrive"],
        "env": {},
    },
    "Google Docs": {
        "name": "Google Docs",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-gdocs"],
        "env": {},
    },
    "Google Sheets": {
        "name": "Google Sheets",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-gsheets"],
        "env": {},
    },
    "Figma": {
        "name": "Figma",
        "transport": "sse",
        "url": "https://mcp.figma.com/sse",
        "headers": {"Authorization": "Bearer YOUR_FIGMA_TOKEN"},
    },
    "Webflow": {
        "name": "Webflow",
        "transport": "sse",
        "url": "https://mcp.webflow.com/sse",
        "headers": {"Authorization": "Bearer YOUR_WEBFLOW_TOKEN"},
    },
    "Mangools": {
        "name": "Mangools",
        "transport": "sse",
        "url": "https://api.mangools.com/mcp/sse",
        "headers": {"Authorization": "Bearer YOUR_MANGOOLS_TOKEN"},
    },
    "Claude Desktop": {
        "name": "Claude Desktop",
        "transport": "stdio",
        "command": "claude",
        "args": ["mcp", "serve"],
        "env": {},
    },
    "Notion": {
        "name": "Notion",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-notion"],
        "env": {"NOTION_API_KEY": ""},
    },
    "Obsidian (local vault)": {
        "name": "Obsidian (local vault)",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", "~/obsidian-vault"],
        "env": {},
    },
    "Brave Search": {
        "name": "Brave Search",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-brave-search"],
        "env": {"BRAVE_API_KEY": ""},
    },
    "Local Filesystem": {
        "name": "Local Filesystem",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", "~/Documents"],
        "env": {},
    },
    "Slack": {
        "name": "Slack",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-slack"],
        "env": {"SLACK_BOT_TOKEN": "", "SLACK_TEAM_ID": ""},
    },
}


class SettingsManager:
    def __init__(self):
        self.base_dir = Path.home() / ".nexus"
        self.base_dir.mkdir(exist_ok=True)
        (self.base_dir / "conversations").mkdir(exist_ok=True)
        (self.base_dir / "kvcache").mkdir(exist_ok=True)
        self.settings_path = self.base_dir / "settings.json"
        self._settings = self._load()
        self._migrate()
        self._ensure_api_token()

    def _load(self):
        if self.settings_path.exists():
            try:
                with open(self.settings_path) as f:
                    data = json.load(f)
                return self._merge(DEFAULT_SETTINGS, data)
            except Exception:
                pass
        return dict(DEFAULT_SETTINGS)

    def _migrate(self):
        """Apply forward migrations when SETTINGS_VERSION increases."""
        stored_version = self._settings.get("_version", 1)
        if stored_version == SETTINGS_VERSION:
            return
        # v1 -> v2: ensure api_server sub-dict exists (added in v2)
        if stored_version < 2:
            if "api_server" not in self._settings:
                self._settings["api_server"] = dict(DEFAULT_SETTINGS["api_server"])
        # v2 -> v3: upgrade untouched default Nexus blue accent to Obsidian Violet
        if stored_version < 3:
            app_cfg = self._settings.setdefault("appearance", {})
            if str(app_cfg.get("accent", "")).lower() in ("", "#2563eb"):
                app_cfg["accent"] = "#8B5CF6"
            prompt = str(self._settings.get("default_system_prompt", ""))
            if prompt.startswith("You are Nexus,"):
                self._settings["default_system_prompt"] = prompt.replace("You are Nexus,", "You are MiniKeep.ai,", 1)
        self._settings["_version"] = SETTINGS_VERSION
        self.save()

    def _ensure_api_token(self):
        """Generate a random API token on first run so the local server is auth-gated by default."""
        if not self._settings.get("api_server", {}).get("api_key", ""):
            token = secrets.token_urlsafe(32)
            if "api_server" not in self._settings:
                self._settings["api_server"] = {}
            self._settings["api_server"]["api_key"] = token
            self.save()

    def _merge(self, defaults, overrides):
        result = dict(defaults)
        for k, v in overrides.items():
            if k in result and isinstance(result[k], dict) and isinstance(v, dict):
                result[k] = self._merge(result[k], v)
            else:
                result[k] = v
        return result

    def get(self, key, default=None):
        keys = key.split(".")
        val = self._settings
        for k in keys:
            if isinstance(val, dict):
                val = val.get(k, default)
            else:
                return default
        return val

    def set(self, key, value):
        keys = key.split(".")
        d = self._settings
        for k in keys[:-1]:
            d = d.setdefault(k, {})
        d[keys[-1]] = value
        self.save()

    def save(self):
        tmp = self.settings_path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._settings, f, indent=2)
        os.replace(tmp, self.settings_path)
        # Settings holds the local API token; keep it owner-only so other users on a
        # shared machine can't read it. No-op effect on single-user Windows; matters
        # on Linux/macOS and multi-user systems.
        try:
            os.chmod(self.settings_path, 0o600)
        except OSError:
            pass

    def all(self):
        return self._settings

    # Conversation management

    def new_conversation(self, title="New Chat"):
        conv = {
            "id": str(uuid.uuid4()),
            "title": title,
            "messages": [],
            "current_branch": "main",
            "branches": {"main": {"name": "main", "messages": [], "fork_at": 0}},
            "messages_by_branch": {"main": []},
        }
        return conv

    def save_conversation(self, conv):
        path = self.base_dir / "conversations" / f"{conv['id']}.json"
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(conv, f, indent=2)
        os.replace(tmp, path)

    def load_conversations(self):
        convs = []
        conv_dir = self.base_dir / "conversations"
        for p in sorted(conv_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                with open(p) as f:
                    convs.append(json.load(f))
            except Exception:
                pass
        return convs

    def delete_conversation(self, conv_id):
        path = self.base_dir / "conversations" / f"{conv_id}.json"
        if path.exists():
            path.unlink()
        kv_dir = self.base_dir / "kvcache"
        for p in kv_dir.glob(f"{conv_id}_*.bin"):
            p.unlink()

    # Workspace management

    def get_workspaces(self):
        return self._settings.get("workspaces", [])

    def save_workspace(self, ws: dict):
        workspaces = self.get_workspaces()
        for i, w in enumerate(workspaces):
            if w["id"] == ws["id"]:
                workspaces[i] = ws
                self.set("workspaces", workspaces)
                return
        workspaces.append(ws)
        self.set("workspaces", workspaces)

    def delete_workspace(self, ws_id: str):
        workspaces = [w for w in self.get_workspaces() if w["id"] != ws_id]
        self.set("workspaces", workspaces)
        if self.get("current_workspace") == ws_id:
            self.set("current_workspace", None)

    def new_workspace(self, name: str) -> dict:
        ws = {"id": str(uuid.uuid4()), "name": name, "conversation_ids": []}
        self.save_workspace(ws)
        return ws

    def add_conversation_to_workspace(self, ws_id: str, conv_id: str):
        for ws in self.get_workspaces():
            if ws["id"] == ws_id:
                if conv_id not in ws["conversation_ids"]:
                    ws["conversation_ids"].append(conv_id)
                self.save_workspace(ws)
                return

    def remove_conversation_from_workspace(self, ws_id: str, conv_id: str):
        for ws in self.get_workspaces():
            if ws["id"] == ws_id:
                ws["conversation_ids"] = [c for c in ws["conversation_ids"] if c != conv_id]
                self.save_workspace(ws)
                return
