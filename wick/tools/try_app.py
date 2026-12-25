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
    p = subprocess.Popen([str(EXE), "--no-browser", "--model", "tux"], env={**os.environ, "WICK_HOME": str(home)})
    address, end = home / "data" / "window.txt", time.monotonic() + 60
    while not (address.exists() and address.read_text()):
        if p.poll() is not None or time.monotonic() > end:
            raise SystemExit(f"The app did not open its window. Exit code {p.poll()}")
        time.sleep(0.2)
    base, token = address.read_text().split("#")

    def ask(path: str, body: dict | None = None) -> bytes:
        r = urllib.request.Request(base + path, json.dumps(body).encode() if body else None, {"X-Wick": token})
        return urllib.request.urlopen(r, timeout=10).read()
    assert b"<title>Wick</title>" in ask("") and b"Aggressive" in ask("api/state")
    end = time.monotonic() + 40
    while any(m["price"] is None for m in json.loads(ask("api/state"))["markets"] if m["kind"] == "crypto") and time.monotonic() < end:
        time.sleep(1)
    s = json.loads(ask("api/state"))
    print("Prices:", {m["symbol"]: m["price"] or m["problem"] for m in s["markets"]})
    assert all(m["price"] or m["kind"] == "stock" for m in s["markets"]), "no live coin prices"
    ask("api/do", {"action": "quit"})
    print("Closed with exit code", p.wait(20))
    if sys.platform == "darwin":
        dock()
    return p.returncode


def dock() -> None:
    """Starts the Mac app like a click does, clicks again, and quits it from the Dock. A small script stands in for the browser."""
    home, app = Path(tempfile.mkdtemp()), APP / "Wick.app"
    browser, seen, address = home / "browser.sh", home / "opened.txt", home / "data" / "window.txt"
    browser.write_text(f'#!/bin/sh\necho "$1" >> "{seen}"\n')
    browser.chmod(0o755)

    def pages() -> list[str]:
        return seen.read_text().split() if seen.exists() else []

    def wait(what: str, done) -> None:
        end = time.monotonic() + 40
        while not done():
            if time.monotonic() > end:
                raise SystemExit(f"Mac app: {what} did not happen. Pages opened: {len(pages())}")
            time.sleep(0.2)
    subprocess.run(["open", str(app), "--env", f"WICK_HOME={home}", "--env", f"BROWSER={browser} %s"], check=True, timeout=60)
    wait("the first page", lambda: len(pages()) == 1)
    time.sleep(3)
    subprocess.run(["open", str(app)], check=True, timeout=60)
    wait("the page after a second click", lambda: len(pages()) == 2)
    assert pages()[0] == pages()[1] == address.read_text()
    subprocess.run(["osascript", "-e", f'tell application "{app}" to quit'], check=True, timeout=60)
    wait("a clean end", lambda: not address.exists())
    wait("the end of the program", lambda: subprocess.run(["pgrep", "-f", str(app)], capture_output=True).returncode == 1)
    print("Mac app: a second click opens the page again, and Quit ends it")


if __name__ == "__main__":
    sys.exit(main())
