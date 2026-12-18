"""Obsidian-style memory vault — persistent facts stored as markdown files in ~/.nexus/memory/.

Supports optional encryption via a user-supplied password (Fernet/AES-128-CBC).
When encryption is enabled, every .md file is stored as .md.enc and transparently
decrypted on read. The salt is stored once in ~/.nexus/memory/.salt.
"""

from __future__ import annotations

import base64
import json
import os
import re
import uuid
from datetime import datetime, UTC
from pathlib import Path


DEFAULT_CATEGORIES = ["preferences", "people", "projects", "facts", "style"]

_HEADERS = {
    "preferences": "# Preferences\n\nWhat the user likes, dislikes, and prefers.\n",
    "people":      "# People\n\nPeople the user mentions.\n",
    "projects":    "# Projects\n\nProjects and work the user is involved in.\n",
    "facts":       "# Facts\n\nMiscellaneous facts about the user.\n",
    "style":       "# Style\n\nThe user's communication and writing style preferences.\n",
}


def _derive_key(password: str, salt: bytes) -> bytes:
    """PBKDF2-HMAC-SHA256 → 32-byte key for Fernet."""
    import hashlib
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations=260_000)
    return base64.urlsafe_b64encode(dk)


class VaultLocked(RuntimeError):
    """The vault is encrypted and no key is loaded, so nothing may be written."""


class MemoryVault:
    """Stores memories as markdown bullet lists.

    Format per line:  - {fact}  <!-- from conv:{conv_id} {date} -->

    Encryption:
        vault.set_password("secret")   — enables encryption going forward;
                                         re-encrypts any plaintext files found
        vault.lock()                   — clears the in-memory key (data stays encrypted on disk)
        vault.unlock("secret")         — re-loads the key so reads/writes work again
        vault.change_password(old, new)
    """

    def __init__(self, vault_path: str | None = None):
        self.path = Path(vault_path) if vault_path else Path.home() / ".nexus" / "memory"
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / "custom").mkdir(exist_ok=True)
        self._pending_path = self.path / "pending.json"
        self._fernet = None   # cryptography.fernet.Fernet instance or None
        self._ensure_default_files()
        self._index: dict[str, set[str]] | None = None

    # ── Encryption API ──────────────────────────────────────────────────────

    _KEYCHAIN_MARKER = ".keychain"
    _KEYCHAIN_KEY_NAME = "memory-vault-key"

    @property
    def is_encrypted(self) -> bool:
        return (self.path / ".salt").exists() or (self.path / self._KEYCHAIN_MARKER).exists()

    @property
    def uses_keychain(self) -> bool:
        return (self.path / self._KEYCHAIN_MARKER).exists()

    @property
    def is_unlocked(self) -> bool:
        return self._fernet is not None

    def set_password(self, password: str) -> None:
        """Enable encryption with *password*. Re-encrypts existing plaintext files."""
        from cryptography.fernet import Fernet
        salt = os.urandom(16)
        (self.path / ".salt").write_bytes(salt)
        key = _derive_key(password, salt)
        self._fernet = Fernet(key)
        self._save_pending_raw(self._load_pending_raw())
        # Re-encrypt any existing plaintext .md files
        for f in list(self._all_plaintext_files()):
            data = f.read_bytes()
            enc_path = f.with_suffix(".md.enc")
            enc_path.write_bytes(self._fernet.encrypt(data))
            f.unlink()
        self._index = None

    def unlock(self, password: str) -> bool:
        """Unlock an already-encrypted vault. Returns False on wrong password."""
        from cryptography.fernet import Fernet, InvalidToken
        salt_file = self.path / ".salt"
        if not salt_file.exists():
            return False
        salt = salt_file.read_bytes()
        key = _derive_key(password, salt)
        fernet = Fernet(key)
        # Verify by attempting to decrypt one file
        for enc_file in self._all_enc_files():
            try:
                fernet.decrypt(enc_file.read_bytes())
            except InvalidToken:
                return False
            break
        self._fernet = fernet
        self._index = None
        self._seal_pending()
        return True

    def lock(self) -> None:
        """Remove the key from memory. Vault stays encrypted on disk."""
        self._fernet = None
        self._index = None

    def change_password(self, old_password: str, new_password: str) -> bool:
        """Re-key the vault. Returns False if old_password is wrong."""
        if not self.unlock(old_password):
            return False
        # Read all memories before re-keying
        all_data: dict[Path, bytes] = {}
        for enc_file in self._all_enc_files():
            all_data[enc_file] = self._fernet.decrypt(enc_file.read_bytes())  # type: ignore[union-attr]
        pending = self._load_pending_raw()
        # Write new salt + key
        from cryptography.fernet import Fernet
        salt = os.urandom(16)
        (self.path / ".salt").write_bytes(salt)
        key = _derive_key(new_password, salt)
        self._fernet = Fernet(key)
        for enc_file, plaintext in all_data.items():
            enc_file.write_bytes(self._fernet.encrypt(plaintext))
        self._save_pending_raw(pending)
        return True

    def remove_encryption(self, password: str) -> bool:
        """Decrypt all files and remove encryption. Returns False on wrong password."""
        if not self.unlock(password):
            return False
        for enc_file in list(self._all_enc_files()):
            plaintext = self._fernet.decrypt(enc_file.read_bytes())  # type: ignore[union-attr]
            md_path = enc_file.with_suffix("").with_suffix(".md")  # strip .enc then .md → re-add
            # enc_file is like preferences.md.enc → stem is preferences.md
            md_path = enc_file.parent / enc_file.stem  # preferences.md
            md_path.write_bytes(plaintext)
            enc_file.unlink()
        pending = self._load_pending_raw()
        (self.path / ".salt").unlink(missing_ok=True)
        self._fernet = None
        self._index = None
        self._save_pending_raw(pending)
        return True

    # ── OS-keychain encryption (no password) ─────────────────────────────────

    def use_os_keychain(self) -> None:
        """Enable encryption with a random key held in the OS keychain.

        Zero-friction: no password to type. The key lives in the OS credential
        store, never beside the data. Re-encrypts any existing plaintext files.
        """
        from cryptography.fernet import Fernet
        from backend import secure_key
        key = secure_key.get_or_create_key(self._KEYCHAIN_KEY_NAME)
        self._fernet = Fernet(key.encode())
        (self.path / self._KEYCHAIN_MARKER).write_text("1")
        self._seal_pending()
        for f in list(self._all_plaintext_files()):
            data = f.read_bytes()
            f.with_suffix(".md.enc").write_bytes(self._fernet.encrypt(data))
            f.unlink()
        self._index = None

    def unlock_from_keychain(self) -> bool:
        """Load the keychain key and unlock. False if no key is available."""
        from cryptography.fernet import Fernet
        from backend import secure_key
        key = secure_key.get_key(self._KEYCHAIN_KEY_NAME)
        if not key:
            return False
        self._fernet = Fernet(key.encode())
        self._index = None
        self._seal_pending()
        return True

    def auto_unlock(self) -> bool:
        """Unlock a keychain-backed vault at startup. Call on app launch.

        Returns True if the vault was unlocked (or needs no unlocking), False if
        it is password-encrypted and still needs a password.
        """
        if not self.is_encrypted:
            return True
        if self.uses_keychain:
            return self.unlock_from_keychain()
        return False

    def disable_keychain(self) -> bool:
        """Decrypt all files, remove the keychain key and marker. False if locked."""
        if not self.unlock_from_keychain():
            return False
        from backend import secure_key
        for enc_file in list(self._all_enc_files()):
            plaintext = self._fernet.decrypt(enc_file.read_bytes())  # type: ignore[union-attr]
            (enc_file.parent / enc_file.stem).write_bytes(plaintext)
            enc_file.unlink()
        pending = self._load_pending_raw()
        (self.path / self._KEYCHAIN_MARKER).unlink(missing_ok=True)
        secure_key.delete_key(self._KEYCHAIN_KEY_NAME)
        self._fernet = None
        self._index = None
        self._save_pending_raw(pending)
        return True

    # ── Public API ──────────────────────────────────────────────────────────

    def remember(self, category: str, fact: str, source_conv_id: str = "") -> bool:
        fact = fact.strip()
        if not fact or self._is_locked():
            return False
        if self._is_duplicate(category, fact):
            return False
        file = self._category_file(category)
        date = datetime.now(UTC).strftime("%Y-%m-%d")
        annotation = f"  <!-- from conv:{source_conv_id} {date} -->" if source_conv_id else f"  <!-- {date} -->"
        content = self._read_file(file)
        content += f"- {fact}{annotation}\n"
        self._write_file(file, content)
        self._index = None
        return True

    def recall(self, query: str, top_k: int = 5) -> list[str]:
        if not query.strip():
            return []
        terms = set(query.lower().split())
        idx = self._get_index()
        candidates: dict[str, int] = {}
        for term in terms:
            for fact in idx.get(term, ()):
                candidates[fact] = candidates.get(fact, 0) + 1
        scored = sorted(candidates.items(), key=lambda x: x[1], reverse=True)
        return [f for f, _ in scored[:top_k]]

    def get_context_prompt(self, query: str) -> str:
        memories = self.recall(query)
        if not memories:
            return ""
        lines = "\n".join(f"- {m}" for m in memories)
        return f"What you know about this user:\n{lines}"

    def forget(self, fact: str) -> bool:
        """Remove exactly *fact*. Longer facts that begin the same way stay."""
        fact = fact.strip()
        if not fact or self._is_locked():
            return False
        for file in self._all_files():
            content = self._read_file(file)
            lines = content.splitlines(keepends=True)
            new_lines = [l for l in lines if self._fact_of(l) != fact]
            if len(new_lines) < len(lines):
                self._write_file(file, "".join(new_lines))
                self._index = None
                return True
        return False

    def wipe(self):
        if self._is_locked():
            raise VaultLocked("Unlock the memory vault first.")
        self._save_pending_raw([])
        for file in self._all_files():
            text = self._read_file(file)
            header = "\n".join(l for l in text.splitlines() if l.startswith("#") or not l.startswith("-"))
            self._write_file(file, header.rstrip() + "\n")
        self._index = None

    def all_memories(self) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {}
        for cat in DEFAULT_CATEGORIES:
            facts = [f for f, _ in self._facts_from_file(self._category_file(cat))]
            if facts:
                result[cat] = facts
        return result

    def build_context(self, max_chars: int = 800) -> str:
        """Build a concise system-prompt summary of approved memories."""
        memories = self.all_memories()
        if not memories:
            return ""
        lines = ["What I know about the user:"]
        length = len(lines[0])
        for _cat, facts in memories.items():
            for fact in facts:
                entry = f"- {fact}"
                if length + 1 + len(entry) > max_chars:
                    return "\n".join(lines) if len(lines) > 1 else ""
                lines.append(entry)
                length += 1 + len(entry)
        return "\n".join(lines) if len(lines) > 1 else ""

    # ── Pending Approval Queue ──────────────────────────────────────────────

    def _seal_pending(self) -> None:
        """Encrypt a suggestions file left in plain text by an older version."""
        if self._fernet is not None and self._pending_path.exists():
            self._save_pending_raw(self._load_pending_raw())

    def _load_pending_raw(self) -> list[dict]:
        enc_path = self._pending_path.with_name("pending.json.enc")
        try:
            if self._pending_path.exists():
                text = self._pending_path.read_text(encoding="utf-8")
            elif enc_path.exists() and self._fernet is not None:
                text = self._fernet.decrypt(enc_path.read_bytes()).decode("utf-8")
            else:
                return []
            data = json.loads(text)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_pending_raw(self, entries: list[dict]) -> None:
        if self._is_locked():
            return
        enc_path = self._pending_path.with_name("pending.json.enc")
        text = json.dumps(entries, indent=2)
        try:
            if self._fernet is not None:
                enc_path.write_bytes(self._fernet.encrypt(text.encode("utf-8")))
                self._pending_path.unlink(missing_ok=True)
            else:
                self._pending_path.write_text(text, encoding="utf-8")
                enc_path.unlink(missing_ok=True)
        except OSError:
            pass

    def add_pending(self, category: str, fact: str, source_conv_id: str = "") -> str:
        fact = fact.strip()
        if not fact or self._is_locked():
            return ""
        if self._is_duplicate(category, fact):
            return ""
        entries = self._load_pending_raw()
        cat_norm = category.strip().lower() or "facts"
        fact_norm = fact.lower()
        for existing in entries:
            if (
                existing.get("status") == "pending"
                and existing.get("category", "").lower() == cat_norm
                and existing.get("fact", "").strip().lower() == fact_norm
            ):
                return existing.get("id", "")
        pid = uuid.uuid4().hex
        entries.append(
            {
                "id": pid,
                "category": cat_norm,
                "fact": fact,
                "conv": source_conv_id,
                "ts": datetime.now(UTC).isoformat(),
                "status": "pending",
            }
        )
        self._save_pending_raw(entries)
        return pid

    def list_pending(self) -> list[dict]:
        entries = self._load_pending_raw()
        pending = [e for e in entries if e.get("status") == "pending"]
        return list(reversed(pending))

    def approve(self, pending_id: str) -> bool:
        entries = self._load_pending_raw()
        for entry in entries:
            if entry.get("id") == pending_id and entry.get("status") == "pending":
                if self._is_locked():
                    return False
                self.remember(
                    entry.get("category", "facts"),
                    entry.get("fact", ""),
                    entry.get("conv", ""),
                )
                entry["status"] = "approved"
                self._save_pending_raw(entries)
                return True
        return False

    def reject(self, pending_id: str) -> bool:
        entries = self._load_pending_raw()
        for entry in entries:
            if entry.get("id") == pending_id and entry.get("status") == "pending":
                entry["status"] = "rejected"
                self._save_pending_raw(entries)
                return True
        return False

    def pending_count(self) -> int:
        return len(self.list_pending())

    # ── File I/O (encryption-aware) ─────────────────────────────────────────

    def _read_file(self, md_path: Path) -> str:
        """Read a category file, decrypting if needed."""
        enc_path = md_path.with_name(md_path.name + ".enc")
        if enc_path.exists():
            if self._fernet is None:
                return ""  # locked
            return self._fernet.decrypt(enc_path.read_bytes()).decode()
        if md_path.exists():
            return md_path.read_text(encoding="utf-8")
        return _HEADERS.get(md_path.stem, f"# {md_path.stem.capitalize()}\n")

    def _write_file(self, md_path: Path, content: str) -> None:
        """Write a category file, encrypted when the vault is encrypted."""
        if self._is_locked():
            # Writing now would replace the encrypted file with a plain one.
            raise VaultLocked("Unlock the memory vault first.")
        enc_path = md_path.with_name(md_path.name + ".enc")
        if self._fernet is not None:
            enc_path.write_bytes(self._fernet.encrypt(content.encode()))
            md_path.unlink(missing_ok=True)
        else:
            md_path.write_text(content, encoding="utf-8")
            enc_path.unlink(missing_ok=True)

    def _all_plaintext_files(self):
        return list(self.path.glob("*.md")) + list((self.path / "custom").glob("*.md"))

    def _all_enc_files(self):
        return list(self.path.glob("*.md.enc")) + list((self.path / "custom").glob("*.md.enc"))

    def _all_files(self) -> list[Path]:
        """Return logical file paths (without .enc suffix) for all categories."""
        md = list(self.path.glob("*.md")) + list((self.path / "custom").glob("*.md"))
        enc = [f.with_suffix("").with_suffix(".md") if f.suffix == ".enc" else f
               for f in self._all_enc_files()]
        seen: set[Path] = set()
        result = []
        for f in md + enc:
            if f not in seen:
                seen.add(f)
                result.append(f)
        return result

    # ── Internals ──────────────────────────────────────────────────────────

    def _is_locked(self) -> bool:
        return self.is_encrypted and self._fernet is None

    @staticmethod
    def _fact_of(line: str) -> str | None:
        stripped = line.strip()
        if not stripped.startswith("- "):
            return None
        return re.sub(r"\s*<!--.*?-->", "", stripped[2:]).strip()

    def _get_index(self) -> dict[str, set[str]]:
        if self._index is None:
            idx: dict[str, set[str]] = {}
            for fact, _ in self._all_facts():
                for word in fact.lower().split():
                    idx.setdefault(word, set()).add(fact)
            self._index = idx
        return self._index

    def _ensure_default_files(self):
        for cat in DEFAULT_CATEGORIES:
            f = self._category_file(cat)
            enc = f.with_name(f.name + ".enc")
            if not f.exists() and not enc.exists():
                f.write_text(_HEADERS.get(cat, f"# {cat.capitalize()}\n"), encoding="utf-8")

    def _category_file(self, category: str) -> Path:
        safe = re.sub(r"[^\w-]", "_", category.lower())
        return self.path / f"{safe}.md"

    def _all_facts(self) -> list[tuple[str, str]]:
        result = []
        for f in self._all_files():
            result.extend(self._facts_from_file(f))
        return result

    def _facts_from_file(self, file: Path) -> list[tuple[str, str]]:
        content = self._read_file(file)
        if not content:
            return []
        facts = []
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("- "):
                raw = stripped[2:]
                fact = re.sub(r"\s*<!--.*?-->", "", raw).strip()
                meta = re.search(r"<!-- (.*?) -->", raw)
                facts.append((fact, meta.group(1) if meta else ""))
        return facts

    def _is_duplicate(self, category: str, fact: str) -> bool:
        fact_lower = fact.lower()
        for existing, _ in self._facts_from_file(self._category_file(category)):
            if existing.lower() == fact_lower:
                return True
            existing_words = set(existing.lower().split())
            fact_words = set(fact_lower.split())
            if existing_words and fact_words:
                overlap = len(existing_words & fact_words) / max(len(existing_words), len(fact_words))
                if overlap >= 0.8:
                    return True
        return False
