"""Folder permissions for the agent: which folders it may read or change.

The app calls configure() at startup. Without a configured policy (CLI, tests)
access is open, which matches how the tools behaved before.
"""

from __future__ import annotations

import os
from pathlib import Path

EDIT = "edit"
READ = "read"
BLOCKED = "blocked"
ACCESS_LEVELS = (EDIT, READ, BLOCKED)

SETTING_KEY = "agent.folders"

_settings = None


def configure(settings_manager) -> None:
    """Use *settings_manager* as the source of the folder list."""
    global _settings
    _settings = settings_manager


def _resolve(path: str | Path) -> Path:
    # resolve() follows links and "..", so neither can step out of a folder.
    return Path(path).expanduser().resolve()


def default_folders() -> list[dict]:
    home = Path.home()
    return [{"path": str(home / name), "access": EDIT}
            for name in ("Documents", "Desktop", "Downloads")]


def _always_blocked() -> list[Path]:
    """Places no folder rule can open: app data, credentials, system folders."""
    home = Path.home()
    blocked = [home / ".nexus", home / ".ssh", home / ".aws", home / ".gnupg", home / "AppData"]
    for var in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        value = os.environ.get(var)
        if value:
            blocked.append(Path(value))
    return [_resolve(p) for p in blocked]


def is_protected(path: str | Path) -> bool:
    target = _resolve(path)
    return any(target.is_relative_to(b) for b in _always_blocked())


def get_folders(settings_manager=None) -> list[dict]:
    sm = settings_manager or _settings
    raw = sm.get(SETTING_KEY, None) if sm is not None else None
    if not isinstance(raw, list):
        return default_folders()
    return [{"path": str(f["path"]), "access": f["access"]}
            for f in raw
            if isinstance(f, dict) and f.get("path") and f.get("access") in ACCESS_LEVELS]


def set_folders(folders: list[dict], settings_manager=None) -> None:
    sm = settings_manager or _settings
    if sm is not None:
        sm.set(SETTING_KEY, folders)


def access_for(path: str | Path) -> str:
    """Return the access level for *path*. The most specific folder wins."""
    if _settings is None:
        return EDIT
    target = _resolve(path)
    if is_protected(target):
        return BLOCKED
    best: tuple[int, str] | None = None
    for rule in get_folders():
        folder = _resolve(rule["path"])
        if target.is_relative_to(folder):
            depth = len(folder.parts)
            if best is None or depth > best[0]:
                best = (depth, rule["access"])
    return best[1] if best else BLOCKED


def can_read(path: str | Path) -> bool:
    return access_for(path) in (EDIT, READ)


def can_edit(path: str | Path) -> bool:
    return access_for(path) == EDIT


def denied_message(path: str | Path, action: str) -> str:
    return (f"Not allowed to {action} {path}. The user can allow this folder in "
            "Settings > Agent Changes > Folders MiniKeep can use.")
