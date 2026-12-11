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
    def __init__(self, tag: str, name: str, notes: str, download_url: str, exe_size: int):
        self.tag = tag
        self.name = name
        self.notes = notes
        self.download_url = download_url
        self.exe_size = exe_size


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

            for a in assets:
                if a.get("name", "").lower().endswith(".exe"):
                    download_url = a.get("browser_download_url", "")
                    exe_size = a.get("size", 0)
                    break

            if not download_url:
                download_url = RELEASES_PAGE

            info = UpdateInfo(tag, name, notes, download_url, exe_size)
            self.update_available.emit(info)

        except Exception as e:
            self.error.emit(str(e))


class UpdateDownloader(QThread):
    progress = Signal(int, int)   # bytes_downloaded, total_bytes
    finished = Signal(str)        # path to downloaded exe
    error = Signal(str)

    def __init__(self, url: str, expected_size: int = 0):
        super().__init__()
        self.url = url
        self.expected_size = expected_size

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
            # SHA-256 logged for future verification against a release manifest.
            # TODO: fetch sha256sums.txt from the GitHub release, parse the .exe
            # line, assert match, and raise ValueError on mismatch.
            sha = hashlib.sha256(dest.read_bytes()).hexdigest()
            print(f"[updater] downloaded {dest.name} SHA-256={sha}")
            self.finished.emit(str(dest))

        except Exception as e:
            if part is not None:
                try:
                    part.unlink(missing_ok=True)
                except Exception:
                    pass
            self.error.emit(str(e))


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
