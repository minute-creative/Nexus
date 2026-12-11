"""Export and import Nexus vault bundles (.nexus-bundle) for team sharing."""
from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path


BUNDLE_EXTENSION = ".nexus-bundle"
MANIFEST_VERSION = "1"


def export_bundle(vault_path: Path, prompts_path: Path, output_path: Path) -> int:
    """Create a .nexus-bundle zip. Returns number of content files included."""
    count = 0
    manifest: dict = {
        "version": MANIFEST_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "contains": [],
    }
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # Memory vault markdown files
        if vault_path.exists():
            for md_file in vault_path.glob("*.md"):
                arcname = f"memory/{md_file.name}"
                zf.write(md_file, arcname)
                manifest["contains"].append(arcname)
                count += 1
            custom_dir = vault_path / "custom"
            if custom_dir.exists():
                for md_file in custom_dir.glob("*.md"):
                    arcname = f"memory/custom/{md_file.name}"
                    zf.write(md_file, arcname)
                    manifest["contains"].append(arcname)
                    count += 1

        # Prompt library
        if prompts_path.exists():
            arcname = "prompts.json"
            zf.write(prompts_path, arcname)
            manifest["contains"].append(arcname)
            count += 1

        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
    return count


def import_bundle(bundle_path: Path, vault_path: Path, prompts_path: Path,
                  merge: bool = True) -> dict:
    """Import a .nexus-bundle. Returns summary dict."""
    result: dict = {"memory_files": 0, "prompts": False, "errors": []}
    with zipfile.ZipFile(bundle_path, "r") as zf:
        names = zf.namelist()
        if "manifest.json" not in names:
            raise ValueError("Not a valid .nexus-bundle (missing manifest.json)")

        vault_path.mkdir(parents=True, exist_ok=True)
        (vault_path / "custom").mkdir(exist_ok=True)

        for name in names:
            if name.startswith("memory/") and name.endswith(".md"):
                rel = name[len("memory/"):]
                dest = vault_path / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                if merge and dest.exists():
                    existing = dest.read_text(encoding="utf-8")
                    incoming = zf.read(name).decode("utf-8")
                    new_lines = [
                        line for line in incoming.splitlines()
                        if line.startswith("- ") and line not in existing
                    ]
                    if new_lines:
                        dest.write_text(
                            existing.rstrip() + "\n" + "\n".join(new_lines) + "\n",
                            encoding="utf-8",
                        )
                else:
                    dest.write_bytes(zf.read(name))
                result["memory_files"] += 1

        if "prompts.json" in names:
            if merge and prompts_path.exists():
                try:
                    existing = json.loads(prompts_path.read_text(encoding="utf-8"))
                    incoming = json.loads(zf.read("prompts.json"))
                    existing_titles = {p.get("title") for p in existing}
                    for p in incoming:
                        if p.get("title") not in existing_titles:
                            existing.append(p)
                    prompts_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
                except Exception as exc:
                    result["errors"].append(str(exc))
            else:
                prompts_path.write_bytes(zf.read("prompts.json"))
            result["prompts"] = True

    return result
