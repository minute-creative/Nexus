"""Crash detection and reporting: write a crash log on unhandled exception,
detect it on next launch, offer the user a chance to report anonymously."""

from __future__ import annotations

import json
import sys
import traceback
from datetime import datetime, UTC
from pathlib import Path


_CRASH_FILE = Path.home() / ".nexus" / "logs" / "last_crash.json"


def install_hook():
    """Replace sys.excepthook so unhandled exceptions are logged to disk."""
    _orig = sys.excepthook

    def _hook(exc_type, exc_value, exc_tb):
        _write_crash(exc_type, exc_value, exc_tb)
        _orig(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def _write_crash(exc_type, exc_value, exc_tb):
    try:
        _CRASH_FILE.parent.mkdir(parents=True, exist_ok=True)
        tb_str = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        data = {
            "timestamp": datetime.now(UTC).isoformat(),
            "exception": str(exc_type.__name__),
            "message": str(exc_value),
            "traceback": tb_str,
            "platform": sys.platform,
            "python": sys.version,
        }
        _CRASH_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


def has_crash_report() -> bool:
    return _CRASH_FILE.exists()


def get_crash_report() -> dict | None:
    if not _CRASH_FILE.exists():
        return None
    try:
        return json.loads(_CRASH_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def clear_crash_report():
    try:
        _CRASH_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def crash_summary(report: dict) -> str:
    exc = report.get("exception", "Unknown error")
    msg = report.get("message", "")
    ts = report.get("timestamp", "")[:10]
    return f"{exc}: {msg} (on {ts})"
