"""Cloud folder sync: symlink or move ~/.nexus/ synced dirs into a Dropbox/OneDrive folder.

No special APIs needed — just point Nexus data at a folder that the cloud client
already syncs. Nexus writes files there; the cloud client handles the rest.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from backend.data_manifest import NexusDataLayout


def detect_cloud_folders() -> list[dict]:
    """Return known cloud sync folders on this machine."""
    home = Path.home()
    candidates = []

    checks = [
        ("Dropbox",    home / "Dropbox"),
        ("OneDrive",   home / "OneDrive"),
        ("Google Drive", home / "Google Drive"),
        ("Google Drive", home / "GoogleDrive"),
        ("iCloud Drive", home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"),
    ]
    # Windows OneDrive is often in a localised subfolder
    if sys.platform == "win32":
        for sub in home.iterdir() if home.exists() else []:
            if sub.is_dir() and sub.name.startswith("OneDrive"):
                checks.append(("OneDrive", sub))

    for name, path in checks:
        if path.exists() and path.is_dir():
            candidates.append({"name": name, "path": str(path)})

    return candidates


def enable_cloud_sync(cloud_folder: Path, nexus_root: Path | None = None) -> bool:
    """Move synced Nexus dirs into *cloud_folder/nexus-vault/* and symlink back.

    Returns True on success.
    """
    root = nexus_root or (Path.home() / ".nexus")
    vault = cloud_folder / "nexus-vault"
    vault.mkdir(parents=True, exist_ok=True)

    for dir_name in NexusDataLayout.SYNCED_DIRS:
        src = root / dir_name
        dst = vault / dir_name

        if src.is_symlink() or (hasattr(src, "is_junction") and src.is_junction()):
            continue  # already linked

        if src.exists():
            if dst.exists():
                # Merge: copy files from src that don't exist in dst
                for f in src.rglob("*"):
                    if f.is_file():
                        rel = f.relative_to(src)
                        target = dst / rel
                        if not target.exists():
                            target.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(f, target)
                shutil.rmtree(src)
            else:
                shutil.move(str(src), str(dst))
        else:
            dst.mkdir(parents=True, exist_ok=True)

        # Symlink src → dst
        try:
            src.symlink_to(dst)
        except (OSError, NotImplementedError):
            # Windows: use junction if symlink fails (requires no admin)
            try:
                import subprocess
                subprocess.run(
                    ["mklink", "/J", str(src), str(dst)],
                    shell=True, check=True, capture_output=True,
                )
            except Exception:
                return False

    # Save config
    _write_cloud_config(root, str(cloud_folder))
    return True


def disable_cloud_sync(nexus_root: Path | None = None) -> bool:
    """Move data back to ~/.nexus/ and remove symlinks."""
    root = nexus_root or (Path.home() / ".nexus")
    cfg = _read_cloud_config(root)
    if not cfg:
        return False

    vault = Path(cfg["cloud_folder"]) / "nexus-vault"

    for dir_name in NexusDataLayout.SYNCED_DIRS:
        link = root / dir_name
        dst  = vault / dir_name
        if link.is_symlink() or (hasattr(link, "is_junction") and link.is_junction()):
            try:
                link.unlink()
            except OSError:
                os.rmdir(link)
            if dst.exists():
                shutil.copytree(str(dst), str(link))

    _write_cloud_config(root, "")
    return True


def get_cloud_config(nexus_root: Path | None = None) -> dict | None:
    root = nexus_root or (Path.home() / ".nexus")
    return _read_cloud_config(root)


def _write_cloud_config(root: Path, cloud_folder: str):
    cfg_path = root / "settings" / "cloud_sync.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps({"cloud_folder": cloud_folder, "enabled": bool(cloud_folder)}, indent=2),
        encoding="utf-8",
    )


def _read_cloud_config(root: Path) -> dict | None:
    cfg_path = root / "settings" / "cloud_sync.json"
    if cfg_path.exists():
        try:
            return json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None
