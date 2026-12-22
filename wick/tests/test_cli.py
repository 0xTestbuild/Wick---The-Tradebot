"""The commands from the setup guide, as separate programs. The real serial driver is tried on a pseudo terminal, where the system has one."""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

import pytest
from conftest import LIB, WICK, Robot

from wick_companion import link
from wick_companion import wick_proto as proto

ENV = {**os.environ, "PYTHONPATH": str(WICK / "companion"), "PYTHONUNBUFFERED": "1"}
needs_lib = pytest.mark.skipif(not LIB.exists(), reason="run python wick/tools/build_firmware.py first")


@needs_lib
def test_run_with_the_virtual_robot_and_the_demo_offer(tmp_path):
    p = subprocess.Popen([sys.executable, "-m", "wick_companion", "run", "--virtual", "--web", "0", "--model", "keycap"], stdout=subprocess.PIPE, text=True, env={**ENV, "WICK_HOME": str(tmp_path)})
    url = next(x.split()[4] for x in p.stdout if "Virtual robot" in x)

    def words():
        return " | ".join(json.loads(urllib.request.urlopen(url + "state", timeout=5).read())["words"])

    def see(s):
        end = time.monotonic() + 10
        while s not in words():
            assert time.monotonic() < end, words()
            time.sleep(0.05)

    def dial(v):
        urllib.request.urlopen(urllib.request.Request(url + "input", json.dumps({"dial": v}).encode(), {"Content-Type": "application/json"}), timeout=5).close()
    try:
        see("TRY A DEMO?")
        dial(True)
        time.sleep(0.15)
        dial(False)
        see("ACME SHORT TERM")
    finally:
        p.send_signal(signal.SIGTERM)
        p.wait(10)
        p.stdout.close()
    assert json.loads((tmp_path / "settings.json").read_text()) == {"model": "keycap"} and (tmp_path / "data" / "sim-ledger.sqlite").exists()
    with pytest.raises(OSError):
        words()                         # the virtual robot ended with the companion


@needs_lib
def test_doctor_finds_the_robot():
    r = Robot("drake")
    try:
        out = subprocess.run([sys.executable, "-m", "wick_companion", "doctor", "--port", f"socket://127.0.0.1:{r.info['port']}"], capture_output=True, text=True, env=ENV, timeout=20)
    finally:
        r.close()
    assert out.returncode == 0 and "OK:" in out.stdout and "shell drake" in out.stdout


def test_doctor_without_a_robot(monkeypatch, capsys):
    from wick_companion import __main__ as m
    monkeypatch.setattr(m, "candidates", lambda: [])
    assert m.main(["doctor"]) == 1 and "no Wick on USB" in capsys.readouterr().out


def test_only_wick_ports_are_tried(monkeypatch):
    class P:
        def __init__(self, device, product=None, manufacturer=None, vid=None, pid=None):
            self.device, self.product, self.manufacturer, self.vid, self.pid = device, product, manufacturer, vid, pid
    monkeypatch.setattr(link.list_ports, "comports", lambda: [P("printer", "3D Printer", "X", 1, 2), P("feather", "Feather RP2040", "Adafruit", *link.BOARD), P("robot", "Wick robot", "Wick", *link.BOARD), P("bare")])
    assert link.candidates() == ["robot", "feather"]


@pytest.mark.skipif(sys.platform == "win32", reason="no pseudo terminals")
def test_real_serial_driver_writes_nothing_before_a_valid_hello():
    import pty
    import threading
    import tty
    robot, computer = pty.openpty()
    tty.setraw(computer)
    name = os.ttyname(computer)
    got = link.probe(name, 0.3)
    os.set_blocking(robot, False)
    assert isinstance(got, str)
    with pytest.raises(BlockingIOError):
        os.read(robot, 100)
    threading.Timer(0.2, lambda: os.write(robot, proto.encode({"t": "hello", "v": proto.VERSION, "model": "tux"}))).start()
    found, hello = link.probe(name, 3)
    assert hello["model"] == "tux"
    found.send({"t": "welcome", "v": proto.VERSION})
    time.sleep(0.1)
    assert list(proto.Lines().feed(os.read(robot, 500))) == [{"t": "welcome", "v": proto.VERSION}]
    os.close(robot)
    end = time.monotonic() + 3
    while found.open and time.monotonic() < end:
        list(found.read())
        time.sleep(0.02)
    assert not found.open
    os.close(computer)
