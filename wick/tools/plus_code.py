"""The seller's tool: makes Wick Plus codes, one for each robot sold or for each month or year bought.

    python wick/tools/plus_code.py KEYFILE 90            one code with 90 days
    python wick/tools/plus_code.py KEYFILE 366 --number 3
    python wick/tools/plus_code.py --new-key KEYFILE     a new key. Then PUBLIC in plus.py must change, and old codes stop working

The key file is private: never commit it, never send it. It needs `pip install cryptography`.
Write down which order got which number.
"""
from __future__ import annotations

import argparse
import base64
import os
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "companion")]
from wick_companion import plus  # noqa: E402


def make(key: Ed25519PrivateKey, days: int, number: bytes | None = None) -> str:
    body = bytes([1]) + days.to_bytes(2, "big") + (number or secrets.token_bytes(8))
    return plus.HEAD + base64.urlsafe_b64encode(body + key.sign(b"wick plus" + body)).decode()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key", type=Path)
    p.add_argument("days", type=int, nargs="?", choices=plus.DAYS, default=90)
    p.add_argument("--number", type=int, default=1, help="how many codes")
    p.add_argument("--new-key", action="store_true")
    a = p.parse_args()
    if a.new_key:
        k = Ed25519PrivateKey.generate()
        with os.fdopen(os.open(a.key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(k.private_bytes_raw().hex())
        print("PUBLIC =", k.public_key().public_bytes_raw().hex())
        return
    k = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(a.key.read_text().strip()))
    if k.public_key().public_bytes_raw() != plus.PUBLIC:
        raise SystemExit("This key does not belong to the app's PUBLIC in plus.py")
    for _ in range(a.number):
        code = make(k, a.days)
        print(f"number {plus.read(code)[0]}, {a.days} days\n{code}\n")


if __name__ == "__main__":
    main()
