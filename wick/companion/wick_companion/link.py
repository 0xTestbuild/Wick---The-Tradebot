"""Finds the robot on USB and carries messages. It opens a serial port and nothing else: no hotkeys, no overlay, no input device."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator

try:
    import serial
    from serial.tools import list_ports
except ImportError:             # a phone has no robot on USB
    serial = list_ports = None

from . import wick_proto as proto

BOARD = (0x239A, 0x80F2)         # Adafruit Feather RP2040 running CircuitPython


def candidates() -> list[str]:
    """Ports that name themselves Wick first, then other Feather RP2040 boards. Nothing else is touched."""
    if list_ports is None:
        return []
    named, board = [], []
    for p in list_ports.comports():
        if (p.product or "").startswith("Wick") or (p.manufacturer or "") == "Wick":
            named.append(p.device)
        elif (p.vid, p.pid) == BOARD:
            board.append(p.device)
    return named + board


class Link:
    """One open port. Any error means the robot is gone, and the caller learns it from `open` turning False."""

    def __init__(self, port: str):
        self.name = port
        kw = {} if "://" in port else {"exclusive": True}
        self.port = serial.serial_for_url(port, baudrate=115200, timeout=0, write_timeout=1.0, **kw)
        self.lines = proto.Lines()
        self.open = True

    def send(self, msg: dict) -> None:
        if not self.open:
            return
        try:
            self.port.write(proto.encode(msg))
        except (serial.SerialException, OSError):
            self.close()

    def read(self) -> Iterator[dict]:
        if not self.open:
            return
        try:
            data = self.port.read(4096)
        except (serial.SerialException, OSError):
            self.close()
            return
        if data:
            yield from self.lines.feed(data)

    def close(self) -> None:
        self.open = False
        try:
            self.port.close()
        except (serial.SerialException, OSError):
            pass


def probe(port: str, seconds: float = 4.0, meanwhile: Callable[[], None] = lambda: None) -> tuple[Link, dict] | str:
    """Listen first. A port that does not introduce itself as Wick gets no data from us. Returns why when it is not usable."""
    try:
        link = Link(port)
    except (serial.SerialException, OSError, ValueError) as e:
        text = str(e)
        if "ermission" in text or "denied" in text:
            return "no permission to open it, or another program uses it"
        return text.splitlines()[0]
    end = time.monotonic() + seconds
    while time.monotonic() < end and link.open:
        for m in link.read():
            if m["t"] == "hello":
                return link, m
        meanwhile()                 # exits and fills go on while we listen
        time.sleep(0.02)
    link.close()
    return "it did not introduce itself as Wick"
