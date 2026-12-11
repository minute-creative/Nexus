"""OS-keychain-backed key storage for Nexus secrets.

Stores 32-byte Fernet keys in the operating system's credential store via the
`keyring` library:
    Windows  -> Credential Manager (DPAPI, per-user)
    macOS    -> Keychain
    Linux    -> Secret Service (GNOME Keyring / KWallet)

A random key held in the OS keychain is strictly safer than a key derived from a
file sitting next to the data it protects: a stolen disk image does not carry the
keychain, which is encrypted under the user's login credentials.

Fallback: on a headless machine with no keychain backend, the key is written to
~/.nexus/keys/<name>.key with 0600 permissions and `used_fallback` reports True
so callers can warn the user that disk-theft protection is reduced.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path

_SERVICE = "Nexus"
_FALLBACK_DIR = Path.home() / ".nexus" / "keys"

# Set to True the first time the file fallback is used in this process.
used_fallback = False


def _keyring():
    """Return a usable keyring module, or None if no real backend is available."""
    try:
        import keyring
        from keyring.backends.fail import Keyring as FailKeyring
        try:
            from keyring.backends.null import Keyring as NullKeyring
        except Exception:
            NullKeyring = ()  # type: ignore[assignment]
        backend = keyring.get_keyring()
        if isinstance(backend, FailKeyring) or (NullKeyring and isinstance(backend, NullKeyring)):
            return None
        return keyring
    except Exception:
        return None


def _new_key() -> str:
    """A fresh urlsafe-base64 32-byte key, valid as a Fernet key."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def _fallback_path(name: str) -> Path:
    return _FALLBACK_DIR / f"{name}.key"


def _read_fallback(name: str) -> str | None:
    p = _fallback_path(name)
    if p.exists():
        return p.read_text().strip()
    return None


def _write_fallback(name: str, key: str) -> None:
    global used_fallback
    _FALLBACK_DIR.mkdir(parents=True, exist_ok=True)
    p = _fallback_path(name)
    p.write_text(key)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    used_fallback = True


def get_key(name: str) -> str | None:
    """Return the stored key for *name*, or None if none exists."""
    kr = _keyring()
    if kr is not None:
        try:
            val = kr.get_password(_SERVICE, name)
            if val:
                return val
        except Exception:
            pass
    return _read_fallback(name)


def get_or_create_key(name: str) -> str:
    """Return the stored key for *name*, creating and persisting one if absent."""
    existing = get_key(name)
    if existing:
        return existing
    key = _new_key()
    kr = _keyring()
    if kr is not None:
        try:
            kr.set_password(_SERVICE, name, key)
            return key
        except Exception:
            pass
    _write_fallback(name, key)
    return key


def delete_key(name: str) -> None:
    """Remove the key for *name* from both the keychain and the file fallback."""
    kr = _keyring()
    if kr is not None:
        try:
            kr.delete_password(_SERVICE, name)
        except Exception:
            pass
    p = _fallback_path(name)
    if p.exists():
        p.unlink()


def is_keychain_available() -> bool:
    """True if a real OS keychain backend is usable (not the file fallback)."""
    return _keyring() is not None
