"""Encryption at rest for trained LoRA adapters.

A user's fine-tuned adapter is the "make the AI yours" asset — the distilled
shape of their writing or codebase. It should not sit on disk as plaintext
weights that a stolen laptop or a snooping process can lift.

This module encrypts every file in an adapter directory in place with a Fernet
key held in the OS keychain (see secure_key), and decrypts on demand to a
temporary directory for loading. The key never lives beside the weights.

Layout after encryption:
    adapter_dir/
        adapter_model.safetensors.enc
        adapter_config.json.enc
        .adapter_enc               (marker: this directory is encrypted)
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from backend import secure_key

_KEY_NAME = "lora-adapter-key"
_MARKER = ".adapter_enc"
_ENC_SUFFIX = ".enc"


def _fernet():
    from cryptography.fernet import Fernet
    return Fernet(secure_key.get_or_create_key(_KEY_NAME).encode())


def is_encrypted(adapter_dir: str | Path) -> bool:
    return (Path(adapter_dir) / _MARKER).exists()


def encrypt_adapter_dir(adapter_dir: str | Path) -> int:
    """Encrypt every non-marker file in *adapter_dir* in place.

    Returns the number of files encrypted. Idempotent: an already-encrypted
    directory is left untouched and returns 0.
    """
    adapter_dir = Path(adapter_dir)
    if is_encrypted(adapter_dir):
        return 0
    f = _fernet()
    count = 0
    for path in sorted(adapter_dir.rglob("*")):
        if not path.is_file() or path.name == _MARKER or path.suffix == _ENC_SUFFIX:
            continue
        enc_path = path.with_name(path.name + _ENC_SUFFIX)
        enc_path.write_bytes(f.encrypt(path.read_bytes()))
        path.unlink()
        count += 1
    (adapter_dir / _MARKER).write_text("1")
    return count


def decrypt_adapter_dir(adapter_dir: str | Path, dest: str | Path | None = None) -> Path:
    """Decrypt an encrypted adapter directory to *dest* (a fresh temp dir if None).

    Returns the directory holding the plaintext adapter files, ready to load.
    The caller owns *dest* and should remove it when finished.
    """
    adapter_dir = Path(adapter_dir)
    if not is_encrypted(adapter_dir):
        return adapter_dir
    if dest is None:
        dest = Path(tempfile.mkdtemp(prefix="nexus_adapter_"))
    else:
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
    f = _fernet()
    for path in sorted(adapter_dir.rglob("*" + _ENC_SUFFIX)):
        rel = path.relative_to(adapter_dir)
        out = dest / rel.with_name(rel.name[: -len(_ENC_SUFFIX)])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f.decrypt(path.read_bytes()))
    return dest
