"""Starts the built app, asks it for its state, and closes it: python wick/tools/try_app.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "dist" / "app"
EXE = {"win32": APP / "Wick" / "Wick.exe", "darwin": APP / "Wick.app" / "Contents" / "MacOS" / "Wick"}.get(sys.platform, APP / "Wick" / "Wick")


def main() -> int:
    home = Path(tempfile.mkdtemp())
    p = subprocess.Popen([str(EXE), "--no-browser", "--model", "keycap"], env={**os.environ, "WICK_HOME": str(home)})
    address, end = home / "data" / "window.txt", time.monotonic() + 60
    while not (address.exists() and address.read_text()):
        if p.poll() is not None or time.monotonic() > end:
            raise SystemExit(f"The app did not open its window. Exit code {p.poll()}")
        time.sleep(0.2)
    base, token = address.read_text().split("#")

    def ask(path: str, body: dict | None = None) -> bytes:
        r = urllib.request.Request(base + path, json.dumps(body).encode() if body else None, {"X-Wick": token})
        return urllib.request.urlopen(r, timeout=10).read()
    assert b"Wick companion" in ask("") and b"Aggressive" in ask("api/state")
    end = time.monotonic() + 40
    while any(m["price"] is None for m in json.loads(ask("api/state"))["markets"]) and time.monotonic() < end:
        time.sleep(1)
    s = json.loads(ask("api/state"))
    print("Prices:", {m["symbol"]: m["price"] or m["problem"] for m in s["markets"]})
    ask("api/do", {"action": "quit"})
    print("Closed with exit code", p.wait(20))
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
