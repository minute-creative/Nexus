"""Windows toast notifications — graceful no-op on Linux/Mac."""

from __future__ import annotations

import sys

_IS_WINDOWS = sys.platform == "win32"


def send_toast(title: str, body: str, app_id: str = "Nexus.AI") -> bool:
    """Send a Windows toast notification.

    Returns True if shown, False on non-Windows or if all backends unavailable.
    Tries winrt (Win10+) first, then win10toast-click as fallback.
    """
    if not _IS_WINDOWS:
        return False
    return _try_winrt(title, body, app_id) or _try_win10toast(title, body)


def should_notify() -> bool:
    """Return True when the app is in background and notifications make sense."""
    if not _IS_WINDOWS:
        return False
    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        state = QApplication.applicationState()
        return state != Qt.ApplicationState.ApplicationActive
    except Exception:
        return False


# ── Backends ─────────────────────────────────────────────────────────────────

def _try_winrt(title: str, body: str, app_id: str) -> bool:
    try:
        import asyncio
        import winrt.windows.ui.notifications as notif
        import winrt.windows.data.xml.dom as dom

        template = notif.ToastNotificationManager.get_template_content(
            notif.ToastTemplateType.TOAST_TEXT02
        )
        texts = template.get_elements_by_tag_name("text")
        texts[0].append_child(template.create_text_node(title))
        texts[1].append_child(template.create_text_node(body))

        notifier = notif.ToastNotificationManager.create_toast_notifier(app_id)
        toast = notif.ToastNotification(template)
        notifier.show(toast)
        return True
    except Exception:
        return False


def _try_win10toast(title: str, body: str) -> bool:
    try:
        from win10toast import ToastNotifier
        ToastNotifier().show_toast(title, body, duration=5, threaded=True)
        return True
    except Exception:
        return False
