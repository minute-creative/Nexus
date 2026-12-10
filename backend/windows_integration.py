"""Windows registry integration: startup, file associations, toast notifications."""

from __future__ import annotations

import sys
from pathlib import Path


def set_start_with_windows(enabled: bool, exe_path: str | None = None) -> bool:
    """Add/remove Nexus from HKCU startup. Returns True on success."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path,
                            access=winreg.KEY_SET_VALUE) as key:
            if enabled:
                path = exe_path or sys.executable
                winreg.SetValueEx(key, "Nexus", 0, winreg.REG_SZ,
                                  f'"{path}" --minimized')
            else:
                try:
                    winreg.DeleteValue(key, "Nexus")
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def is_start_with_windows() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.QueryValueEx(key, "Nexus")
            return True
    except (FileNotFoundError, OSError):
        return False


def register_gguf_association(exe_path: str | None = None) -> bool:
    """Associate .gguf files with Nexus in HKCU (no admin required)."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        path = exe_path or sys.executable

        # .gguf → NexusGGUF
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Classes\.gguf") as k:
            winreg.SetValue(k, "", winreg.REG_SZ, "NexusGGUF")

        # NexusGGUF description
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Classes\NexusGGUF") as k:
            winreg.SetValue(k, "", winreg.REG_SZ, "GGUF Model File")

        # Open command
        cmd = f'"{path}" --load-model "%1"'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Classes\NexusGGUF\shell\open\command") as k:
            winreg.SetValue(k, "", winreg.REG_SZ, cmd)

        # Notify shell
        try:
            import ctypes
            ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
        except Exception:
            pass

        return True
    except Exception:
        return False


def show_toast(title: str, message: str, duration_ms: int = 4000):
    """Show a Windows balloon/toast notification via tray icon or win11toast."""
    # Caller should use QSystemTrayIcon.showMessage — this is a fallback for
    # contexts where no tray icon is available.
    try:
        from win11toast import notify  # type: ignore
        notify(title, message, duration="short")
    except Exception:
        pass  # Silently skip if win11toast not installed


def get_startup_model_path() -> str | None:
    """Return --load-model argument if Nexus was launched by double-clicking a .gguf."""
    for i, arg in enumerate(sys.argv):
        if arg == "--load-model" and i + 1 < len(sys.argv):
            p = Path(sys.argv[i + 1])
            if p.exists() and p.suffix.lower() == ".gguf":
                return str(p)
    return None


def was_launched_minimized() -> bool:
    return "--minimized" in sys.argv
