"""Create the RS256 key pair for access tokens in .keys/ (skipped if both files already exist).

Auth reads jwt_private.pem. Catalog, Inventory, Orders, and the gateway read only jwt_public.pem.
"""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

KEY_DIR = Path(__file__).resolve().parent.parent / ".keys"


def main() -> None:
    private_path, public_path = KEY_DIR / "jwt_private.pem", KEY_DIR / "jwt_public.pem"
    if private_path.exists() and public_path.exists():
        print(f"Keys already exist in {KEY_DIR}")
        return
    KEY_DIR.mkdir(mode=0o700, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(private_pem)
    public_path.write_bytes(public_pem)
    print(f"Wrote {private_path} and {public_path}")


if __name__ == "__main__":
    main()
