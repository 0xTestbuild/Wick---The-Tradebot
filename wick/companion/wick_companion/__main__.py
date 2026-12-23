"""Command line of the companion. python -m wick_companion --help"""
from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import wick_proto as proto
from .bridge import AUTO_PHRASE, MODELS, Bridge
from .link import candidates, probe

WICK = Path(__file__).resolve().parents[2]


def home() -> Path:
    if v := os.environ.get("WICK_HOME"):
        return Path(v)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Wick"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Wick"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "wick"


class Settings:
    """Looks and habits only. Keys and account numbers have no place in this file."""
    KEYS = {"model": str, "level": int, "quiet": bool, "streaming": bool, "budget": int, "risk": str, "ai_veto": bool, "stock_key": bool, "auto": list, "held": bool, "account": str, "exchange": str, "real": dict, "demo": dict}

    def __init__(self) -> None:
        self.path = home() / "settings.json"
        try:
            raw = json.loads(self.path.read_text())
        except (OSError, ValueError):
            raw = {}
        self.v = {k: raw[k] for k, t in self.KEYS.items() if type(raw.get(k)) is t}
        if self.v.get("model") not in MODELS:
            self.v.pop("model", None)

    def save(self, k: str, v: Any) -> None:
        self.v[k] = v
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".new")
        tmp.write_text(json.dumps(self.v, indent=1))
        tmp.replace(self.path)


def log(s: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {s}", flush=True)


def start_virtual(a: argparse.Namespace) -> tuple[subprocess.Popen, str]:
    if not (WICK / "emulator" / "run.py").exists():
        raise SystemExit("The virtual robot comes with the source code, not with the installed app")
    cmd = [sys.executable, str(WICK / "emulator" / "run.py"), "--port", "0", "--web", str(a.web), "--model", a.model or Settings().v.get("model", "shiftforge"), "--quit-with-parent"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    line = p.stdout.readline()
    if not line:
        raise SystemExit("The virtual robot did not start")
    info = json.loads(line)
    log(f"Virtual robot: open {info['url']} in a browser")
    return p, f"socket://127.0.0.1:{info['port']}"


def run(a: argparse.Namespace) -> int:
    cfg = Settings()
    if a.model:
        cfg.save("model", a.model)
    data = a.data or home() / "data"

    def demo():
        from .simulator import SimDesk
        return SimDesk(data)

    desk = None
    if a.desk == "sim":
        desk = demo()
    elif a.desk == "horizonlab":
        from .horizonlab import open_replay
        desk = open_replay(a.db or data / "horizonlab.sqlite", log=log, steps_s=a.speed)
    link: Any = None
    virtual, port = start_virtual(a) if a.virtual else (None, a.port)
    b = Bridge(desk, lambda m: link.send(m) if link else None, open_demo=demo, model=cfg.v.get("model"), level=cfg.v.get("level", 4), quiet=cfg.v.get("quiet", False),
               streaming=cfg.v.get("streaming", False), save=cfg.save, log=log)
    log("All trading here uses simulated funds. " + (desk.note if desk else "The robot offers a demo."))
    if a.auto:
        typed = input(f"Automatic entries with simulated funds. Type {AUTO_PHRASE} to switch them on: ")
        log("Automatic entries are on until you close the companion" if b.set_auto(True, typed.strip()) else "Automatic entries stay off")
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    said, wait = "", 0.0
    try:
        while True:
            if link is None and time.monotonic() >= wait:
                found = [port] if port else candidates()
                for name in found:
                    r = probe(name, meanwhile=b.tick)
                    if isinstance(r, str):
                        if said != name + r:
                            log(f"{name}: {r}")
                            said = name + r
                        continue
                    link, hello = r
                    said = ""
                    log(f"Wick found on {name}, robot program {hello.get('fw')}, {b.model or hello.get('model')}")
                    b.receive(hello)
                    break
                if not found and said != "none":
                    said = "none"
                    log("No Wick found. Plug it in with a data cable. Waiting")
                wait = time.monotonic() + 1.0
            if link is not None:
                for m in link.read():
                    b.receive(m)
                if not link.open:
                    link = None
                    b.disconnected()
                    log("Wick was unplugged. Waiting for it to come back")
            b.tick()
            time.sleep(0.01)
    except KeyboardInterrupt:
        log("Companion closed. Orders already sent stay with the simulated broker")
    finally:
        if link:
            link.close()
        if b.desk:
            b.desk.close()
        if virtual:
            virtual.terminate()
    return 0


def app(a: argparse.Namespace) -> int:
    """The window with practice account, live rehearsal and settings."""
    import webbrowser

    from .app import App, only_one, serve
    data = a.data or home() / "data"
    lock, address = only_one(data), data / "window.txt"
    if lock is None:
        log("Wick is already running. Opening its window")
        if address.exists() and not a.no_browser:
            webbrowser.open(address.read_text())
        return 0
    cfg = Settings()
    if a.model:
        cfg.save("model", a.model)
    virtual, port = start_virtual(a) if a.virtual else (None, a.port)
    x = App(cfg, data, port=port, log=log)
    server, url = serve(x, a.page)
    address.unlink(missing_ok=True)
    os.close(os.open(address, os.O_CREAT | os.O_WRONLY, 0o600))            # only this user may read it
    address.write_text(url)
    log(f"Wick companion: {url}")
    log("Practice uses real market prices and pretend money. Real money needs your own account, see Live account. Close with Ctrl+C")
    if not a.no_browser:
        webbrowser.open(url)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        x.run()
    except KeyboardInterrupt:
        pass
    finally:
        log("Companion closed. While it is closed nothing is bought. Practice stops are not watched. Stops for real money rest at your exchange")
        time.sleep(0.3)                     # the window still gets its last answer
        server.shutdown()
        x.close()
        address.unlink(missing_ok=True)
        lock.close()
        if virtual:
            virtual.terminate()
    return 0


def doctor(a: argparse.Namespace) -> int:
    """Checks the way from the cable to the robot program and says what to do about the first problem."""
    print(f"System: {platform.system()} {platform.release()}, Python {platform.python_version()}")
    names = [a.port] if a.port else candidates()
    if not names:
        print("PROBLEM: no Wick on USB.\n  Try another cable: charge only cables carry no data.\n  A drive named RPI-RP2 means the robot still needs CircuitPython, see wick/docs/SETUP.md.")
        if sys.platform.startswith("linux"):
            print("  Linux: run `lsusb`. The robot is 239a:80f2.")
        return 1
    for n in names:
        r = probe(n)
        if isinstance(r, str):
            print(f"PROBLEM: {n}: {r}.")
            if sys.platform.startswith("linux") and "permission" in r:
                print("  Install the rule and replug the robot:\n    sudo cp wick/companion/linux/70-wick.rules /etc/udev/rules.d/ && sudo udevadm control --reload")
            continue
        link, hello = r
        print(f"OK: {n}, robot program {hello.get('fw')}, shell {hello.get('model')}, protocol {hello.get('v')} (this computer: {proto.VERSION})")
        if a.reconnect:
            print("Pull the cable now, then plug it in again. Waiting up to 60 seconds")
            end = time.monotonic() + 60
            while link.open and time.monotonic() < end:
                list(link.read())
                time.sleep(0.05)
            if link.open:
                print("PROBLEM: the cable was not pulled, or the computer did not notice")
                return 1
            print("Unplugging was noticed")
            while time.monotonic() < end:
                for m in names if a.port else candidates():
                    r = probe(m, 3)
                    if not isinstance(r, str):
                        r[0].close()
                        print(f"OK: Wick came back on {m}")
                        return 0
                time.sleep(0.5)
            print("PROBLEM: Wick did not come back")
            return 1
        link.close()
        return 0
    return 1


def main(argv: list[str] | None = None) -> int:
    if sys.stdout is None:                      # the installed app has no terminal
        home().mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(home() / "companion.log", "w", buffering=1, encoding="utf-8")
    p = argparse.ArgumentParser(prog="wick", description="Wick companion. Practice with pretend money, or real money in your own exchange account.")
    sub = p.add_subparsers(dest="cmd")
    w = sub.add_parser("app", help="open the companion's window. This is the default")
    w.add_argument("--page", type=int, default=0, help="port of the window's page")
    w.add_argument("--no-browser", action="store_true", help="only print the address")
    w.add_argument("--port", help="serial port of the robot. Normally found by itself")
    w.add_argument("--virtual", action="store_true", help="use the virtual robot in the browser instead of a real one")
    w.add_argument("--web", type=int, default=7412, help="port of the virtual robot's page")
    w.add_argument("--model", choices=MODELS, help="which bot is on duty. Remembered")
    w.add_argument("--data", type=Path, help="folder for the records")
    r = sub.add_parser("run", help="connect the robot. Without --desk it offers the demo on its screen")
    r.add_argument("--desk", choices=("ask", "sim", "horizonlab"), default="ask")
    r.add_argument("--virtual", action="store_true", help="use the virtual robot in the browser instead of a real one")
    r.add_argument("--web", type=int, default=7412, help="port of the virtual robot's page")
    r.add_argument("--port", help="serial port. Normally found by itself")
    r.add_argument("--model", choices=MODELS, help="which shell the electronics sit in. Remembered")
    r.add_argument("--auto", action="store_true", help="offer automatic entries. Needs a typed phrase at every start")
    r.add_argument("--speed", type=float, default=8, help="Horizon Lab replay: half hour steps per second")
    r.add_argument("--db", type=Path, help="Horizon Lab replay: database file")
    r.add_argument("--data", type=Path, help="folder for the simulator's records")
    d = sub.add_parser("doctor", help="check cable, permission and robot program")
    d.add_argument("--port")
    d.add_argument("--reconnect", action="store_true", help="also check that unplugging and replugging works")
    argv = sys.argv[1:] if argv is None else argv
    a = p.parse_args(argv if argv and not (argv[0].startswith("--") and argv[0] != "--help") else ["app", *argv])
    return {"app": app, "run": run, "doctor": doctor}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
