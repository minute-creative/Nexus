"""Export and import the entire synced Nexus vault as a zip archive."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, UTC
from pathlib import Path

from backend.data_manifest import NexusDataLayout


class VaultExporter:
    """Export synced data to a .nexus-backup zip; import it back."""

    def __init__(self, nexus_dir: Path | None = None):
        self._root = nexus_dir or (Path.home() / ".nexus")

    def export_vault(self, output_path: Path) -> Path:
        """Write all synced dirs to *output_path* (must end in .zip)."""
        manifest = {
            "exported_at": datetime.now(UTC).isoformat(),
            "version": "1.0",
            "device_id": self._read_device_id(),
        }

        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            for dir_name in NexusDataLayout.SYNCED_DIRS:
                dir_path = self._root / dir_name
                if dir_path.exists():
                    for file in sorted(dir_path.rglob("*")):
                        if file.is_file():
                            arcname = f"{dir_name}/{file.relative_to(dir_path)}"
                            zf.write(file, arcname)

        return output_path

    def import_vault(self, zip_path: Path, merge: bool = True) -> dict:
        """Extract vault from *zip_path*.

        merge=True: existing conversations are preserved (new files added only).
        merge=False: all synced dirs overwritten.

        Returns stats dict: {category: file_count}.
        """
        stats: dict[str, int] = {}

        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                if name == "manifest.json":
                    continue
                target = self._root / name
                category = name.split("/")[0]

                if merge and target.exists() and category == "conversations":
                    continue  # Preserve local conversations in merge mode

                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(name))
                stats[category] = stats.get(category, 0) + 1

        return stats

    def _read_device_id(self) -> str:
        path = NexusDataLayout.device_id_path()
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        return "unknown"
