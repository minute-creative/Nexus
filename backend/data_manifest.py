"""Defines the ~/.nexus/ directory layout and generates .gitignore."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class NexusDataLayout:
    """Canonical directory layout for the ~/.nexus/ data directory."""

    SYNCED_DIRS: list[str] = None   # populated below as class-level lists
    DEVICE_DIRS: list[str] = None

    def __post_init__(self):
        # dataclass doesn't support mutable defaults directly
        pass


NexusDataLayout.SYNCED_DIRS = [
    "conversations",
    "memory",
    "settings",
    "model_configs",
    "profiles",
    "prompts",
]

NexusDataLayout.DEVICE_DIRS = ["models", "cache", "index", "logs"]


# Make them proper class attributes (not instance), re-assign outside dataclass
_layout = NexusDataLayout()

# Redefine as simple namespace to avoid dataclass mutable-default issues
class NexusDataLayout:  # noqa: F811 (intentional redefinition)
    SYNCED_DIRS = [
        "conversations",
        "memory",
        "settings",
        "model_configs",
        "profiles",
        "prompts",
    ]

    DEVICE_DIRS = ["models", "cache", "index", "logs"]

    @staticmethod
    def gitignore_content() -> str:
        return "\n".join([
            "# Device-specific — NOT synced",
            "models/",
            "cache/",
            "index/",
            "logs/",
            "",
            "# Large/binary files",
            "*.gguf",
            "*.bin",
            "*.db",
            "*.db-wal",
            "*.db-shm",
            "",
            "# OS files",
            ".DS_Store",
            "Thumbs.db",
            "desktop.ini",
            "",
            "# Device identity",
            ".device_id",
        ])

    @staticmethod
    def device_id_path() -> Path:
        return Path.home() / ".nexus" / ".device_id"

    @staticmethod
    def ensure_dirs(root: Path | None = None):
        """Create all standard subdirectories."""
        base = root or (Path.home() / ".nexus")
        for d in NexusDataLayout.SYNCED_DIRS + NexusDataLayout.DEVICE_DIRS:
            (base / d).mkdir(parents=True, exist_ok=True)
