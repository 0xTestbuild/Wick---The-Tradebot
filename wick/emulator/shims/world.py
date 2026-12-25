"""The simulated electronics that the CircuitPython stand-ins talk to. One robot per process."""
import socket
import struct
import threading

dial_position = 0              # as the dial board counts it
dial_pressed = False
dial_tap = False               # a short press: down for one round of the program's loop, however slow this computer is
pause_pressed = False
looks = 0                      # how often the program has read the Pause key, once per round of its loop
dial_present = True
usb = True
lights = [(0, 0, 0)] * 5
duty = 0
screen = None                  # PIL image of what the display controller was last sent
words = []                     # the texts on that picture
init_sequence = b""
display_args = {}
usb_setup = {}
lock = threading.RLock()


class Link:
    """The USB serial port, carried over a local TCP connection. Closing it is pulling the plug."""

    def __init__(self, port=0):
        self.server = socket.create_server(("127.0.0.1", port))
        self.port = self.server.getsockname()[1]
        self.client = None
        self.rx = b""
        self.log = []          # every line sent by the robot, for the tests
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            c, _ = self.server.accept()
            if not usb or self.client is not None:
                c.close()
                continue
            c.settimeout(0.2)
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.rx, self.client = b"", c
            threading.Thread(target=self._read, args=(c,), daemon=True).start()

    def _read(self, c):
        while self.client is c:
            try:
                d = c.recv(4096)
            except TimeoutError:
                continue
            except OSError:
                d = b""
            if not d:
                self.drop()
                return
            with lock:
                self.rx = (self.rx + d)[-4096:]

    def drop(self):
        c, self.client = self.client, None
        if c is not None:
            c.close()

    def write(self, data):
        self.log.append(bytes(data))
        try:
            if self.client is not None:
                self.client.sendall(data)
        except OSError:
            self.drop()
        return len(data)


link = None


class Seesaw:
    """Register level model of the dial board (Adafruit 5880): button on pin 24, light on pin 6, encoder 0."""

    def __init__(self):
        self.reg = b""
        self.buf = bytearray(8)

    def write(self, b):
        b = bytes(b)
        if len(b) < 2:
            return
        self.reg = b[:2]
        if b[0] == 0x0E and b[1] == 0x04:
            at = struct.unpack(">H", b[2:4])[0]
            self.buf[at:at + len(b) - 4] = b[4:]
        elif b[0] == 0x0E and b[1] == 0x05:
            lights[4] = (self.buf[1], self.buf[0], self.buf[2])

    def read(self, n):
        global dial_tap
        r = tuple(self.reg)
        if r == (0x00, 0x01):
            d = b"\x55"
        elif r == (0x00, 0x02):
            d = struct.pack(">I", 5880 << 16)
        elif r == (0x01, 0x04):
            down, dial_tap = dial_pressed or dial_tap, False
            d = struct.pack(">I", 0xFFFFFFFF & ~((1 << 24) if down else 0))
        elif r[0] == 0x11 and r[1] & 0xF0 == 0x30:
            d = struct.pack(">i", dial_position)
        else:
            d = b"\0" * n
        return (d + b"\0" * n)[:n]


seesaw = Seesaw()
