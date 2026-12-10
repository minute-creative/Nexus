import json
import threading
from typing import Optional, Callable
import httpx

RELEASES_URL = "https://api.github.com/repos/minute-creative/nexus/releases/latest"
RELEASES_PAGE = "https://github.com/minute-creative/Nexus/releases/latest"


def check_for_update(current_tag: Optional[str] = None, callback: Optional[Callable] = None):
    """Check GitHub releases in background thread. Calls callback(tag, url, notes) if newer."""
    def _check():
        try:
            resp = httpx.get(RELEASES_URL, timeout=8, headers={"Accept": "application/vnd.github+json"})
            if resp.status_code != 200:
                return
            data = resp.json()
            tag = data.get("tag_name", "")
            name = data.get("name", tag)
            notes = data.get("body", "")[:500]
            assets = data.get("assets", [])
            download_url = RELEASES_PAGE
            for a in assets:
                if a.get("name", "").endswith(".exe"):
                    download_url = a.get("browser_download_url", RELEASES_PAGE)
                    break
            if tag and tag != current_tag and callback:
                callback(name, download_url, notes)
        except Exception:
            pass

    t = threading.Thread(target=_check, daemon=True)
    t.start()
