"""System-wide hotkey registration via Windows user32.dll.

Runs a background QThread that calls PeekMessageW in a tight loop so it
doesn't block the Qt event loop. On non-Windows platforms the thread starts
but immediately exits without registering anything.
"""

from __future__ import annotations

import sys
from PySide6.QtCore import QThread, Signal


class HotkeyManager(QThread):
    """Background thread that listens for registered system-wide hotkeys."""

    # Alt+Space → open quick bar
    quick_bar_triggered = Signal()
    # Ctrl+Shift+N → ask about current clipboard selection
    selection_triggered = Signal()

    MOD_ALT   = 0x0001
    MOD_CTRL  = 0x0002
    MOD_SHIFT = 0x0004
    VK_SPACE  = 0x20
    VK_N      = 0x4E

    _ID_QUICK_BAR  = 1
    _ID_SELECTION  = 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = True

    def run(self):
        if sys.platform != "win32":
            return

        import ctypes
        import ctypes.wintypes

        user32 = ctypes.windll.user32
        user32.RegisterHotKey(None, self._ID_QUICK_BAR, self.MOD_ALT, self.VK_SPACE)
        user32.RegisterHotKey(None, self._ID_SELECTION,
                              self.MOD_CTRL | self.MOD_SHIFT, self.VK_N)

        msg = ctypes.wintypes.MSG()
        while self._running:
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0312:  # WM_HOTKEY
                    if msg.wParam == self._ID_QUICK_BAR:
                        self.quick_bar_triggered.emit()
                    elif msg.wParam == self._ID_SELECTION:
                        self.selection_triggered.emit()
            else:
                self.msleep(10)  # Avoid 100% CPU spin

        user32.UnregisterHotKey(None, self._ID_QUICK_BAR)
        user32.UnregisterHotKey(None, self._ID_SELECTION)

    def stop(self):
        self._running = False
        self.wait(500)
