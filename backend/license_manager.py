"""In-app license verification.

Verifies Ed25519-signed license keys against the embedded PUBLIC key
(backend/license_public_key.pem). The public key can only verify, never forge,
so shipping it in the app is safe.

A license is `<base64url(payload)>.<base64url(signature)>` where payload is the
canonical JSON produced by tools/license_gen.py.

Checks, in order: signature valid -> not expired -> (if bound) hardware matches.

If no public key is embedded (e.g. a dev checkout before `license_gen.py init`),
verification returns (False, None, "no_public_key") and the app can treat the
build as unlicensed / dev mode rather than crashing.

CLI:
    python -m backend.license_manager fingerprint   # the user runs this, sends you the value
    python -m backend.license_manager status         # show stored-license status
"""

from __future__ import annotations

import base64
import hashlib
import json
import platform
import sys
import uuid
from datetime import date
from pathlib import Path

_PUBLIC_KEY_PATH = Path(__file__).resolve().parent / "license_public_key.pem"
_LICENSE_STORE = Path.home() / ".nexus" / "license.key"


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hardware_fingerprint() -> str:
    """A stable per-machine id. Same machine -> same value across runs.

    Uses the MAC address (uuid.getnode) + hostname + machine arch, hashed. Not a
    hardened anti-spoof measure — it stops casual license sharing, which is the
    goal. Determined users can spoof it; that is what the server check (later)
    is for.
    """
    parts = [
        f"{uuid.getnode():012x}",      # MAC-derived node id
        platform.node(),               # hostname
        platform.machine(),            # arch
        platform.system(),             # OS
    ]
    raw = "|".join(parts).encode()
    return hashlib.sha256(raw).hexdigest()[:32]


def _load_public_key():
    if not _PUBLIC_KEY_PATH.exists():
        return None
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_public_key(_PUBLIC_KEY_PATH.read_bytes())


def verify_license(license_str: str, bind_check: bool = True) -> tuple[bool, dict | None, str]:
    """Return (valid, payload_or_None, reason).

    reason is one of: ok, no_public_key, malformed, bad_signature, expired,
    wrong_machine.
    """
    pub = _load_public_key()
    if pub is None:
        return False, None, "no_public_key"

    from cryptography.exceptions import InvalidSignature

    try:
        body_b64, sig_b64 = license_str.strip().split(".", 1)
        body = _b64d(body_b64)
        sig = _b64d(sig_b64)
    except Exception:
        return False, None, "malformed"

    try:
        pub.verify(sig, body)
    except InvalidSignature:
        return False, None, "bad_signature"
    except Exception:
        return False, None, "malformed"

    try:
        payload = json.loads(body)
    except Exception:
        return False, None, "malformed"

    expires = payload.get("expires")
    if expires:
        try:
            if date.fromisoformat(expires) < date.today():
                return False, payload, "expired"
        except ValueError:
            return False, payload, "malformed"

    if bind_check and payload.get("hardware_id"):
        if payload["hardware_id"] != hardware_fingerprint():
            return False, payload, "wrong_machine"

    return True, payload, "ok"


def save_license(license_str: str) -> bool:
    """Store a license after verifying it. Returns True if stored."""
    ok, _, _ = verify_license(license_str)
    if not ok:
        return False
    _LICENSE_STORE.parent.mkdir(parents=True, exist_ok=True)
    _LICENSE_STORE.write_text(license_str.strip())
    return True


def load_license() -> str | None:
    if _LICENSE_STORE.exists():
        return _LICENSE_STORE.read_text().strip()
    return None


def current_status() -> dict:
    """Status for the UI: {licensed, tier, expires, reason, name}."""
    lic = load_license()
    if not lic:
        return {"licensed": False, "tier": None, "expires": None,
                "reason": "no_license", "name": None}
    ok, info, reason = verify_license(lic)
    info = info or {}
    return {
        "licensed": ok,
        "tier": info.get("tier"),
        "expires": info.get("expires"),
        "reason": reason,
        "name": info.get("name"),
    }


def _main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    if cmd == "fingerprint":
        print(hardware_fingerprint())
        return 0
    if cmd == "status":
        print(json.dumps(current_status(), indent=2))
        return 0
    if cmd == "verify" and len(argv) > 1:
        ok, info, reason = verify_license(argv[1])
        print(f"valid={ok} reason={reason}")
        return 0 if ok else 1
    print("usage: python -m backend.license_manager [fingerprint|status|verify <lic>]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
