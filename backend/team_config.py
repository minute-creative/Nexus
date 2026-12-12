"""Shared vault + model configs — export/import team configuration bundles.

A team config bundle is a JSON file containing:
- model_configs: list of model load settings (path, n_ctx, n_threads, n_gpu_layers, etc.)
- persona: system prompt / persona string
- vault_entries: exported memory vault entries (plaintext, encryption stripped for sharing)
- settings_overrides: subset of settings.json to push to team members

Usage:
  TeamConfigManager(settings_manager).export_bundle(path)
  TeamConfigManager(settings_manager).import_bundle(path)
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


class TeamConfigManager:
    def __init__(self, settings_manager, vault_path: Path | None = None):
        self._sm = settings_manager
        self._vault_path = vault_path  # path to memory vault directory

    # ── Export ────────────────────────────────────────────────────────────────

    def export_bundle(self, output_path: Path) -> dict:
        """Create a team config bundle at output_path. Returns summary dict."""
        bundle: dict[str, Any] = {
            "nexus_bundle_version": 1,
            "exported_at": datetime.utcnow().isoformat() + "Z",
            "model_configs": self._export_model_configs(),
            "persona": self._sm.get("system_prompt", ""),
            "settings_overrides": self._export_settings_subset(),
            "vault_entries": self._export_vault_entries(),
        }

        output_path = Path(output_path)
        output_path.write_text(json.dumps(bundle, indent=2), "utf-8")
        return {
            "path": str(output_path),
            "model_configs": len(bundle["model_configs"]),
            "vault_entries": len(bundle["vault_entries"]),
        }

    def _export_model_configs(self) -> list[dict]:
        configs = []
        # Export currently configured model if present
        model_path = self._sm.get("model_path", "")
        if model_path:
            configs.append({
                "path": model_path,
                "n_ctx": self._sm.get("n_ctx", 4096),
                "n_threads": self._sm.get("n_threads", 4),
                "n_gpu_layers": self._sm.get("n_gpu_layers", 0),
                "n_batch": self._sm.get("n_batch", 512),
                "flash_attn": self._sm.get("flash_attn", False),
            })
        # Also include any saved model presets
        for preset in self._sm.get("model_presets", []):
            configs.append(preset)
        return configs

    def _export_settings_subset(self) -> dict:
        """Export only shareable settings — no paths, no personal data."""
        keys = [
            "theme", "accent_color", "font_size", "system_prompt",
            "max_tokens", "temperature", "top_p", "top_k", "min_p",
            "stream", "api_enabled", "api_port",
        ]
        return {k: self._sm.get(k) for k in keys if self._sm.get(k) is not None}

    def _export_vault_entries(self) -> list[dict]:
        """Export vault entries as plaintext dicts (no encryption for portability)."""
        entries = []
        if not self._vault_path or not self._vault_path.exists():
            return entries
        for f in self._vault_path.glob("*.md"):
            try:
                content = f.read_text("utf-8")
                entries.append({"filename": f.name, "content": content})
            except Exception:
                pass
        return entries

    # ── Import ────────────────────────────────────────────────────────────────

    def import_bundle(self, bundle_path: Path, merge: bool = True) -> dict:
        """
        Import a bundle. merge=True adds to existing config; merge=False replaces.
        Returns summary dict with counts of what was applied.
        """
        bundle_path = Path(bundle_path)
        bundle = json.loads(bundle_path.read_text("utf-8"))

        if bundle.get("nexus_bundle_version", 0) != 1:
            return {"error": "Unsupported bundle version"}

        applied: dict[str, Any] = {}

        # Apply settings overrides
        overrides = bundle.get("settings_overrides", {})
        for k, v in overrides.items():
            self._sm.set(k, v)
        applied["settings_applied"] = len(overrides)

        # Apply persona
        persona = bundle.get("persona", "")
        if persona and (not merge or not self._sm.get("system_prompt")):
            self._sm.set("system_prompt", persona)
            applied["persona_applied"] = True

        # Import model configs as presets (don't overwrite active model)
        model_configs = bundle.get("model_configs", [])
        if model_configs:
            existing = self._sm.get("model_presets", [])
            if not merge:
                existing = []
            existing_paths = {p.get("path") for p in existing}
            added = 0
            for cfg in model_configs:
                if cfg.get("path") not in existing_paths:
                    existing.append(cfg)
                    added += 1
            self._sm.set("model_presets", existing)
            applied["model_configs_added"] = added

        # Import vault entries
        vault_entries = bundle.get("vault_entries", [])
        if vault_entries and self._vault_path:
            self._vault_path.mkdir(parents=True, exist_ok=True)
            imported = 0
            for entry in vault_entries:
                dest = self._vault_path / entry["filename"]
                if not dest.exists() or not merge:
                    dest.write_text(entry["content"], "utf-8")
                    imported += 1
            applied["vault_entries_imported"] = imported

        return applied

    # ── Helpers ───────────────────────────────────────────────────────────────

    def list_bundles(self, directory: Path) -> list[dict]:
        """Scan a directory for .nexus_bundle files and return summaries."""
        result = []
        for f in Path(directory).glob("*.nexus_bundle"):
            try:
                data = json.loads(f.read_text("utf-8"))
                result.append({
                    "path": str(f),
                    "name": f.stem,
                    "exported_at": data.get("exported_at", ""),
                    "model_configs": len(data.get("model_configs", [])),
                    "vault_entries": len(data.get("vault_entries", [])),
                })
            except Exception:
                pass
        return result
