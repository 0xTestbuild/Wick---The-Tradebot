"""Shared pieces: a hand moved clock, a recording robot, and the real firmware on the virtual robot."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

WICK = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WICK / "companion")]

from wick_companion import wick_proto as proto  # noqa: E402
from wick_companion.bridge import Bridge  # noqa: E402
from wick_companion.link import Link  # noqa: E402
from wick_companion.simulator import SimDesk  # noqa: E402

LIB = WICK / "dist" / "CIRCUITPY" / "lib"


class Clock:
    t = 100.0

    def __call__(self) -> float:
        return self.t


class Rig:
    """The bridge with a recorded wire instead of a robot, and time that moves only on request."""

    def __init__(self, home=":memory:", desk=None, **kw):
        self.clock = Clock()
        self.desk = desk or SimDesk(home, clock=self.clock)
        self.sent: list[dict] = []
        self.log: list[str] = []
        self.b = Bridge(self.desk, self.sent.append, clock=self.clock, log=self.log.append, **kw)

    def go(self, seconds: float = 0.1, alive: bool = True) -> None:
        end = self.clock.t + seconds
        while self.clock.t < end:
            self.clock.t = round(self.clock.t + 0.1, 3)
            if alive and self.b.linked:
                self.b.receive({"t": "alive", "dial": True})
            self.b.tick()

    def plug(self, resume: bool = True) -> None:
        self.b.receive({"t": "hello", "v": proto.VERSION, "fw": "test", "model": "tux"})
        if resume:
            self.b.receive({"t": "resume"})

    def last(self, t: str) -> dict:
        return next(m for m in reversed(self.sent) if m["t"] == t)

    def look(self, kind: str, symbol: str) -> dict:
        """Turn to a plan or a holding and press. Returns the preview."""
        self.b.receive({"t": "turn", "n": 1})
        self.b.view = next(i for i, (k, x) in enumerate(self.b.views()) if k == kind and x.symbol == symbol)
        self.b.receive({"t": "press"})
        return self.last("preview")

    def approve(self, p: dict) -> None:
        self.b.receive({"t": "approve", "id": p["id"], "digest": proto.digest(p)})


@pytest.fixture
def rig():
    return Rig()


@pytest.fixture
def shares(monkeypatch):
    """Shares and funds as they will be when Alpaca's prices are allowed again. The apps ship with them switched off."""
    from wick_companion import feeds, platforms
    monkeypatch.setitem(platforms.PLATFORMS, platforms.AlpacaPaper.key, platforms.AlpacaPaper)
    feeds.OFF.discard("stock")
    yield
    feeds.OFF.add("stock")


class Robot:
    """The unchanged firmware on simulated electronics, in its own process."""

    def __init__(self, model: str):
        self.p = subprocess.Popen([sys.executable, str(WICK / "emulator" / "run.py"), "--port", "0", "--web", "0", "--model", model, "--quit-with-parent"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.info = json.loads(self.p.stdout.readline())

    def get(self, path: str) -> bytes:
        with urllib.request.urlopen(self.info["url"] + path, timeout=5) as r:
            return r.read()

    def state(self) -> dict:
        return json.loads(self.get("state"))

    def do(self, **kw) -> None:
        r = urllib.request.Request(self.info["url"] + "input", json.dumps(kw).encode(), {"Content-Type": "application/json"})
        urllib.request.urlopen(r, timeout=5).close()

    def close(self) -> None:
        self.p.terminate()
        self.p.wait(5)
        self.p.stdout.close()


class Bench:
    """Robot, serial link and companion together, in real time."""

    def __init__(self, model: str, desk=None, **kw):
        self.robot = Robot(model)
        self.desk = desk or SimDesk(fill_after_s=0.4, step_s=0.3)
        self.link: Link | None = None
        self.log: list[str] = []
        self.b = Bridge(self.desk, lambda m: self.link and self.link.send(m), log=self.log.append, **kw)

    def pump(self) -> None:
        if self.link is not None:
            for m in self.link.read():
                self.b.receive(m)
            if not self.link.open:
                self.link = None
                self.b.disconnected()
        self.b.tick()
        time.sleep(0.005)

    def wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.pump()

    def until(self, what, seconds: float = 8.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.pump()
            if x := what():
                return x
        raise AssertionError(f"not reached in {seconds} s. Screen: {self.words()}. Log: {self.log[-5:]}")

    def words(self) -> str:
        return " | ".join(self.robot.state()["words"])

    def see(self, *parts: str, seconds: float = 8.0) -> str:
        return self.until(lambda: (w := self.words()) and all(p in w for p in parts) and w, seconds)

    def plug(self) -> None:
        self.robot.do(usb=True)
        self.link = Link(f"socket://127.0.0.1:{self.robot.info['port']}")
        self.until(lambda: self.b.linked)

    def noticed(self, rounds: int = 2) -> None:
        """Wait until the robot has gone through its loop this often, however slow this computer is."""
        n = self.robot.state()["looks"]
        self.until(lambda: self.robot.state()["looks"] >= n + rounds)

    def key(self, name: str, seconds: float) -> None:
        self.robot.do(**{name: True})
        self.noticed()
        self.wait(seconds)
        self.robot.do(**{name: False})
        self.noticed()
        self.wait(0.08)

    def tap(self) -> None:
        """A short press of the dial. The robot counts only presses under 0.6 s by its own clock, which `key` can't promise on a slow computer."""
        self.robot.do(tap=True)
        self.noticed(3)                 # down in one round, up in the next
        self.wait(0.08)

    def turn(self, n: int) -> None:
        self.robot.do(turn=n)
        self.noticed(5)                 # see the turn, tell the companion, get the answer, draw it
        self.wait(0.15)

    def close(self) -> None:
        if self.link:
            self.link.close()
        self.robot.close()
        self.desk.close()


@pytest.fixture
def bench():
    made = []

    def make(model: str = "shiftforge", **kw) -> Bench:
        if not LIB.exists():
            pytest.skip("run python wick/tools/build_firmware.py first")
        made.append(Bench(model, **kw))
        return made[-1]
    yield make
    for b in made:
        b.close()
