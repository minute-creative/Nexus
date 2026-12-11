"""Plugin system — discover, load, and manage third-party Nexus plugins."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Callable


_DEFAULT_PLUGIN_DIR = Path.home() / ".nexus" / "plugins"

# Packages that signal a plugin wants network access
_NET_PACKAGES = frozenset({"httpx", "requests", "aiohttp", "urllib3"})


class PluginRegistry:
    """Central registry that plugins register tools and UI extensions into."""

    def __init__(self):
        self._tools: list[dict] = []
        self._sidebar_panels: list[type] = []
        self._settings_tabs: list[tuple[str, type]] = []

    def register_tool(self, schema: dict, handler: Callable):
        """Register an AI tool (OpenAI function-calling format)."""
        entry = dict(schema)
        entry["_handler"] = handler
        self._tools.append(entry)

    def register_sidebar_panel(self, widget_class: type):
        """Register a QWidget subclass to be added to the sidebar."""
        self._sidebar_panels.append(widget_class)

    def register_settings_tab(self, label: str, widget_class: type):
        """Register a QWidget subclass to appear as a tab in Settings."""
        self._settings_tabs.append((label, widget_class))

    def get_tools(self) -> list[dict]:
        return [t for t in self._tools]

    def get_sidebar_panels(self) -> list[type]:
        return list(self._sidebar_panels)

    def get_settings_tabs(self) -> list[tuple[str, type]]:
        return list(self._settings_tabs)

    def clear(self):
        self._tools.clear()
        self._sidebar_panels.clear()
        self._settings_tabs.clear()


class PluginManager:
    """Discovers and loads plugins from the plugin directory."""

    def __init__(self, plugin_dir: str | None = None):
        self._dir = Path(plugin_dir) if plugin_dir else _DEFAULT_PLUGIN_DIR
        self._dir.mkdir(parents=True, exist_ok=True)
        self._loaded: dict[str, dict] = {}  # name → {manifest, module}
        self.registry = PluginRegistry()

    # ── Discovery ─────────────────────────────────────────────────────────────

    def discover(self) -> list[str]:
        """Return names of valid plugin directories."""
        names = []
        for entry in sorted(self._dir.iterdir()):
            if entry.is_dir() and (entry / "plugin.json").exists():
                names.append(entry.name)
        return names

    _REQUIRED_MANIFEST_FIELDS = ("name", "version", "entry")

    def _read_manifest(self, name: str) -> dict | None:
        path = self._dir / name / "plugin.json"
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        missing = [f for f in self._REQUIRED_MANIFEST_FIELDS if not manifest.get(f)]
        if missing:
            import logging
            logging.getLogger(__name__).warning(
                "Plugin '%s' rejected: manifest missing required fields: %s",
                name, missing,
            )
            return None
        # Normalise capabilities list (default empty)
        if "capabilities" not in manifest:
            manifest["capabilities"] = []
        return manifest

    def _wants_network(self, name: str) -> bool:
        manifest = self._read_manifest(name)
        if manifest and "capabilities" in manifest:
            return "network" in manifest["capabilities"]
        req = self._dir / name / "requirements.txt"
        if not req.exists():
            return False
        try:
            pkgs = {l.split(">=")[0].split("==")[0].strip().lower()
                    for l in req.read_text().splitlines() if l.strip() and not l.startswith("#")}
            return bool(pkgs & _NET_PACKAGES)
        except Exception:
            return False

    # ── Load / Unload ─────────────────────────────────────────────────────────

    def load(self, name: str, confirm_callback=None) -> bool:
        """Load a single plugin by name. Returns True on success.

        confirm_callback(name, manifest) -> bool: called before exec_module to
        let the UI ask the user whether to allow the plugin. Returning False
        aborts the load. Pass None to auto-approve (non-interactive / tests).
        """
        if name in self._loaded:
            return True

        manifest = self._read_manifest(name)
        if manifest is None:
            return False

        entry_file = self._dir / name / manifest.get("entry", "main.py")
        if not entry_file.exists():
            return False

        if confirm_callback is not None:
            if not confirm_callback(name, manifest):
                return False

        try:
            spec = importlib.util.spec_from_file_location(
                f"nexus_plugin_{name}", str(entry_file)
            )
            if spec is None or spec.loader is None:
                return False
            module = importlib.util.module_from_spec(spec)
            sys.modules[f"nexus_plugin_{name}"] = module
            spec.loader.exec_module(module)  # type: ignore[attr-defined]
            if hasattr(module, "register"):
                module.register(self.registry)
            self._loaded[name] = {"manifest": manifest, "module": module}
            return True
        except Exception:
            return False

    def load_all(self, confirm_callback=None):
        """Load all discovered plugins."""
        for name in self.discover():
            self.load(name, confirm_callback=confirm_callback)

    def unload(self, name: str):
        """Unload a plugin (removes from registry; may require restart for full cleanup)."""
        if name not in self._loaded:
            return
        # Remove registered tools from this plugin's module
        mod = self._loaded[name]["module"]
        self._loaded.pop(name, None)
        sys.modules.pop(f"nexus_plugin_{name}", None)
        # Rebuild registry from remaining loaded plugins
        self.registry.clear()
        for n, entry in self._loaded.items():
            if hasattr(entry["module"], "register"):
                entry["module"].register(self.registry)

    def list_loaded(self) -> list[str]:
        return list(self._loaded.keys())

    def get_manifest(self, name: str) -> dict | None:
        entry = self._loaded.get(name)
        return entry["manifest"] if entry else self._read_manifest(name)

    def wants_network(self, name: str) -> bool:
        return self._wants_network(name)
