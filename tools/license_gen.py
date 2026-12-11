"""Nexus license key generator (ADMIN TOOL — keep the private key secret).

Security model
--------------
Licenses are signed with an Ed25519 private key that lives only on your machine.
The app embeds only the matching PUBLIC key, which can verify a license but can
never forge one. Decompiling Nexus therefore does not let anyone mint licenses.

Only whoever holds the private key file can issue licenses. Guard it like a
password; share it only with people you trust to issue keys.

Usage
-----
    # One time, on your machine. Creates the keypair.
    python tools/license_gen.py init

    # Issue a license.
    python tools/license_gen.py issue --name "Jane Doe" --email jane@x.com \
        --tier pro --days 365

    # Bind a license to one machine (ask the user to run
    #   `python -m backend.license_manager fingerprint` and send you the value):
    python tools/license_gen.py issue --name "Jane" --email j@x.com \
        --tier pro --days 365 --hardware-id a1b2c3...

    # Sanity-check a license locally.
    python tools/license_gen.py verify <LICENSE_STRING>

Files
-----
    ~/.nexus_admin/license_private.pem   private key (NEVER commit / share loosely)
    backend/license_public_key.pem       public key (safe to commit — the app needs it)
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

PRIVATE_KEY_PATH = Path.home() / ".nexus_admin" / "license_private.pem"
PUBLIC_KEY_PATH = Path(__file__).resolve().parent.parent / "backend" / "license_public_key.pem"


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def cmd_init(_args) -> int:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization

    if PRIVATE_KEY_PATH.exists():
        print(f"Private key already exists at {PRIVATE_KEY_PATH}", file=sys.stderr)
        print("Refusing to overwrite. Delete it by hand only if you are certain.", file=sys.stderr)
        return 1

    priv = Ed25519PrivateKey.generate()
    PRIVATE_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    PRIVATE_KEY_PATH.write_bytes(priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ))
    try:
        PRIVATE_KEY_PATH.chmod(0o600)
    except OSError:
        pass

    PUBLIC_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    PUBLIC_KEY_PATH.write_bytes(priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ))

    print(f"Private key written to {PRIVATE_KEY_PATH} (keep this secret, back it up).")
    print(f"Public key written to  {PUBLIC_KEY_PATH} (commit this to the repo).")
    print("\nNext: commit backend/license_public_key.pem so the app can verify licenses.")
    return 0


def _load_private():
    from cryptography.hazmat.primitives import serialization
    if not PRIVATE_KEY_PATH.exists():
        print(f"No private key at {PRIVATE_KEY_PATH}. Run `init` first.", file=sys.stderr)
        sys.exit(1)
    return serialization.load_pem_private_key(PRIVATE_KEY_PATH.read_bytes(), password=None)


def cmd_issue(args) -> int:
    priv = _load_private()
    issued = date.today()
    expires = None if args.days <= 0 else (issued + timedelta(days=args.days)).isoformat()
    payload = {
        "license_id": str(uuid.uuid4()),
        "name": args.name,
        "email": args.email,
        "tier": args.tier,
        "issued": issued.isoformat(),
        "expires": expires,
        "hardware_id": args.hardware_id or None,
    }
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    sig = priv.sign(body)
    license_str = f"{_b64e(body)}.{_b64e(sig)}"

    if args.out:
        Path(args.out).write_text(license_str)
        print(f"License written to {args.out}")
    print("\n--- LICENSE KEY (give this to the user) ---")
    print(license_str)
    print("--- END ---")
    print(f"\ntier={args.tier}  expires={expires or 'never'}  "
          f"bound={'yes' if payload['hardware_id'] else 'no'}")
    return 0


def cmd_verify(args) -> int:
    # Verifies using the public key, exactly as the app will.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from backend.license_manager import verify_license
    ok, info, reason = verify_license(args.license)
    print(f"valid={ok}  reason={reason}")
    if info:
        print(json.dumps(info, indent=2))
    return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(description="Nexus license generator (admin).")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Create the signing keypair (run once).")

    pi = sub.add_parser("issue", help="Issue a signed license.")
    pi.add_argument("--name", required=True)
    pi.add_argument("--email", required=True)
    pi.add_argument("--tier", default="pro", choices=["trial", "pro", "team", "enterprise"])
    pi.add_argument("--days", type=int, default=365, help="Validity in days; 0 = perpetual.")
    pi.add_argument("--hardware-id", default="", help="Bind to one machine's fingerprint.")
    pi.add_argument("--out", default="", help="Also write the license to this file.")

    pv = sub.add_parser("verify", help="Verify a license string locally.")
    pv.add_argument("license")

    args = p.parse_args()
    return {"init": cmd_init, "issue": cmd_issue, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
