"""One-click auto-updater: check → download → restart.

Flow:
  1. check_for_update() finds a newer GitHub release
  2. User clicks "Update now" → download_update() streams the .exe to a temp location
  3. Download done → user clicks "Restart" → apply_update() replaces the running exe and relaunches
"""
import hashlib
import os
import sys
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Callable

import httpx
from PySide6.QtCore import QThread, Signal

RELEASES_URL = "https://api.github.com/repos/minute-creative/nexus/releases/latest"
RELEASES_PAGE = "https://github.com/minute-creative/Nexus/releases/latest"


class UpdateInfo:
    def __init__(self, tag: str, name: str, notes: str, download_url: str, exe_size: int,
                 exe_name: str = "", expected_sha: str = ""):
        self.tag = tag
        self.name = name
        self.notes = notes
        self.download_url = download_url
        self.exe_size = exe_size
        self.exe_name = exe_name
        self.expected_sha = expected_sha   # SHA-256 from the release manifest, if any


class UpdateChecker(QThread):
    update_available = Signal(object)  # UpdateInfo
    no_update = Signal()
    error = Signal(str)

    def __init__(self, current_tag: str):
        super().__init__()
        self.current_tag = current_tag

    def run(self):
        try:
            resp = httpx.get(
                RELEASES_URL, timeout=10,
                headers={"Accept": "application/vnd.github+json"},
            )
            if resp.status_code != 200:
                self.no_update.emit()
                return

            data = resp.json()
            tag = data.get("tag_name", "")
            if not tag or tag == self.current_tag:
                self.no_update.emit()
                return

            name = data.get("name", tag)
            notes = data.get("body", "")[:600]
            assets = data.get("assets", [])
            download_url = ""
            exe_size = 0
            exe_name = ""
            manifest_url = ""

            for a in assets:
                an = a.get("name", "")
                if an.lower().endswith(".exe") and not download_url:
                    download_url = a.get("browser_download_url", "")
                    exe_size = a.get("size", 0)
                    exe_name = an
                if an.lower() == "sha256sums.txt":
                    manifest_url = a.get("browser_download_url", "")

            if not download_url:
                download_url = RELEASES_PAGE

            expected_sha = _fetch_expected_sha(manifest_url, exe_name) if manifest_url else ""

            info = UpdateInfo(tag, name, notes, download_url, exe_size, exe_name, expected_sha)
            self.update_available.emit(info)

        except Exception as e:
            self.error.emit(str(e))


class UpdateDownloader(QThread):
    progress = Signal(int, int)   # bytes_downloaded, total_bytes
    finished = Signal(str)        # path to downloaded exe
    error = Signal(str)

    def __init__(self, url: str, expected_size: int = 0, expected_sha: str = ""):
        super().__init__()
        self.url = url
        self.expected_size = expected_size
        self.expected_sha = (expected_sha or "").lower().strip()

    def run(self):
        temp_dir = Path(tempfile.gettempdir()) / "nexus_update"
        part = None
        try:
            temp_dir.mkdir(exist_ok=True)
            dest = temp_dir / "Nexus_new.exe"
            part = dest.with_suffix(".exe.part")

            with httpx.stream("GET", self.url, timeout=120, follow_redirects=True) as resp:
                total = int(resp.headers.get("content-length", self.expected_size or 0))
                downloaded = 0
                with open(part, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=131072):
                        f.write(chunk)
                        downloaded += len(chunk)
                        self.progress.emit(downloaded, total)

            part.rename(dest)
            # Integrity check: verify the downloaded exe against the SHA-256 from the
            # release manifest before it is ever executed. Fail closed on mismatch.
            sha = hashlib.sha256(dest.read_bytes()).hexdigest().lower()
            if self.expected_sha:
                if sha != self.expected_sha:
                    dest.unlink(missing_ok=True)
                    self.error.emit(
                        "Update rejected: the downloaded file failed its integrity "
                        "check (SHA-256 mismatch). It was deleted and NOT run."
                    )
                    return
            else:
                # No manifest published for this release — cannot verify integrity.
                print(f"[updater] WARNING: no SHA-256 manifest to verify {dest.name} "
                      f"(got {sha})")
            self.finished.emit(str(dest))

        except Exception as e:
            if part is not None:
                try:
                    part.unlink(missing_ok=True)
                except Exception:
                    pass
            self.error.emit(str(e))


def _fetch_expected_sha(manifest_url: str, exe_name: str) -> str:
    """Fetch and parse a sha256sums.txt manifest; return the SHA-256 for *exe_name*.

    Manifest format is the standard `sha256sum` output: `<hex>  <filename>` per line.
    Returns "" if the manifest can't be fetched or the file isn't listed.
    """
    if not manifest_url or not exe_name:
        return ""
    try:
        resp = httpx.get(manifest_url, timeout=10, follow_redirects=True)
        if resp.status_code != 200:
            return ""
        for line in resp.text.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[-1].lstrip("*") == exe_name:
                return parts[0].lower()
    except Exception:
        pass
    return ""


def apply_update(new_exe_path: str):
    """Replace the running exe with the downloaded one and relaunch.

    On Windows, we can't overwrite a running exe directly, so we:
    1. Rename current exe → Nexus_old.exe
    2. Copy new exe → current location
    3. Relaunch from the new exe
    4. The new process deletes Nexus_old.exe on startup
    """
    current = Path(sys.executable)

    # If running from Python (dev mode), just open the new exe
    if not getattr(sys, 'frozen', False):
        os.startfile(new_exe_path)
        sys.exit(0)
        return

    old = current.with_name("Nexus_old.exe")
    try:
        if old.exists():
            old.unlink()
        current.rename(old)
        shutil.copy2(new_exe_path, str(current))
        os.startfile(str(current))
        sys.exit(0)
    except Exception:
        # Fallback: batch script approach.
        # Paths are sanitised: interior double-quotes doubled so the bat parser
        # never sees an unbalanced quote (standard cmd.exe escaping).
        def _bat_path(p: str) -> str:
            return p.replace('"', '""')

        bat = current.parent / "_nexus_update.bat"
        bat.write_text(
            f'@echo off\n'
            f'timeout /t 2 /nobreak >nul\n'
            f'copy /y "{_bat_path(new_exe_path)}" "{_bat_path(str(current))}"\n'
            f'start "" "{_bat_path(str(current))}"\n'
            f'del "%~f0"\n',
            encoding="utf-8",
        )
        os.startfile(str(bat))
        sys.exit(0)


def cleanup_old_exe():
    """Delete leftover Nexus_old.exe from a previous update."""
    if not getattr(sys, 'frozen', False):
        return
    old = Path(sys.executable).with_name("Nexus_old.exe")
    try:
        if old.exists():
            old.unlink()
    except Exception:
        pass
    # Also clean temp
    try:
        temp = Path(tempfile.gettempdir()) / "nexus_update"
        if temp.exists():
            shutil.rmtree(temp, ignore_errors=True)
    except Exception:
        pass
