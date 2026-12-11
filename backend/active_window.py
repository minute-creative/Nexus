"""Active window context — detects the foreground app and injects relevant context.

Windows: uses GetForegroundWindow + GetWindowText + GetClassName via ctypes.
Returns app name, window title, and optionally selected text (via clipboard snapshot).
"""
from __future__ import annotations

import sys
import re
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class WindowContext:
    app_name: str = ""          # e.g. "Visual Studio Code"
    window_title: str = ""      # e.g. "main.py — myproject"
    app_class: str = ""         # Win32 class name
    detected_context: str = ""  # human-readable summary for system prompt

    def to_prompt_fragment(self) -> str:
        """Format as a brief system-prompt injection."""
        if not self.app_name and not self.window_title:
            return ""
        parts = [f"The user currently has **{self.app_name}** open."]
        if self.window_title:
            parts.append(f'Window: "{self.window_title}".')
        if self.detected_context:
            parts.append(self.detected_context)
        return " ".join(parts)


# ── Platform implementations ─────────────────────────────────────────────────

def get_active_window() -> WindowContext:
    if sys.platform == "win32":
        return _get_windows()
    elif sys.platform == "darwin":
        return _get_macos()
    elif sys.platform.startswith("linux"):
        return _get_linux()
    return WindowContext()


def _get_windows() -> WindowContext:
    try:
        import ctypes
        import ctypes.wintypes as wt

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return WindowContext()

        # Window title
        length = user32.GetWindowTextLengthW(hwnd) + 1
        title_buf = ctypes.create_unicode_buffer(length)
        user32.GetWindowTextW(hwnd, title_buf, length)
        title = title_buf.value

        # Window class (identifies the app)
        class_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buf, 256)
        class_name = class_buf.value

        # Process name from PID
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app_name = _get_process_name_windows(pid.value)

        ctx = WindowContext(
            app_name=app_name,
            window_title=title,
            app_class=class_name,
        )
        ctx.detected_context = _infer_context(app_name, title)
        return ctx
    except Exception:
        return WindowContext()


def _get_process_name_windows(pid: int) -> str:
    try:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        buf = ctypes.create_unicode_buffer(260)
        size = ctypes.c_ulong(260)
        # QueryFullProcessImageNameW
        kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        kernel32.CloseHandle(handle)
        path = buf.value
        if path:
            from pathlib import Path
            return Path(path).stem
        return ""
    except Exception:
        return ""


def _get_macos() -> WindowContext:
    try:
        import subprocess
        script = (
            'tell application "System Events" to get name of first application process '
            'whose frontmost is true'
        )
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=3
        )
        app_name = result.stdout.strip()
        ctx = WindowContext(app_name=app_name)
        ctx.detected_context = _infer_context(app_name, "")
        return ctx
    except Exception:
        return WindowContext()


def _get_linux() -> WindowContext:
    try:
        import subprocess
        # Try xdotool
        result = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowname"],
            capture_output=True, text=True, timeout=3
        )
        title = result.stdout.strip()
        ctx = WindowContext(window_title=title)
        ctx.detected_context = _infer_context("", title)
        return ctx
    except Exception:
        return WindowContext()


# ── Context inference ─────────────────────────────────────────────────────────

_APP_HINTS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"code|vscode|vscodium", re.I), "They are coding in an editor."),
    (re.compile(r"terminal|powershell|cmd|bash|wsl", re.I), "They are working in a terminal."),
    (re.compile(r"chrome|firefox|edge|brave|safari", re.I), "They are browsing the web."),
    (re.compile(r"word|docs|pages|libreoffice|writer", re.I), "They are writing a document."),
    (re.compile(r"excel|sheets|numbers|calc", re.I), "They are working in a spreadsheet."),
    (re.compile(r"slack|teams|discord|zoom|meet", re.I), "They are in a communication app."),
    (re.compile(r"photoshop|illustrator|figma|gimp|inkscape", re.I), "They are working on a design."),
    (re.compile(r"outlook|thunderbird|mail|gmail", re.I), "They are reading or writing email."),
    (re.compile(r"notion|obsidian|logseq|roam|onenote", re.I), "They are taking notes."),
]


def _infer_context(app_name: str, title: str) -> str:
    combined = f"{app_name} {title}"
    for pattern, hint in _APP_HINTS:
        if pattern.search(combined):
            return hint
    return ""


# ── Watcher thread ────────────────────────────────────────────────────────────

class ActiveWindowWatcher:
    """Poll the active window every N seconds and call on_change when it switches."""

    def __init__(self, interval: float = 2.0, on_change: Callable[[WindowContext], None] | None = None):
        self._interval = interval
        self._on_change = on_change
        self._running = False
        self._last: WindowContext | None = None
        self._thread = None

    def start(self):
        import threading
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def current(self) -> WindowContext:
        return self._last or WindowContext()

    def _loop(self):
        import time
        while self._running:
            ctx = get_active_window()
            if self._on_change and (
                self._last is None
                or ctx.app_name != self._last.app_name
                or ctx.window_title != self._last.window_title
            ):
                self._last = ctx
                try:
                    self._on_change(ctx)
                except Exception:
                    pass
            else:
                self._last = ctx
            time.sleep(self._interval)
