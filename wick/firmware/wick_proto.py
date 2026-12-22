"""One message per line: JSON, a tab, the CRC32 of the JSON as 8 hex digits, a newline. See docs/PROTOCOL.md.

The same file is used by the firmware and by the companion, so both ends agree by construction.
"""
import binascii
import json

VERSION = 1
MAX_LINE = 1024
# The fields of a preview, in the order they are shown and checked.
PREVIEW = ("id", "mode", "side", "symbol", "qty", "type", "price", "fee", "total")


def crc(data):
    return "%08x" % (binascii.crc32(data) & 0xFFFFFFFF)


def encode(msg):
    body = json.dumps(msg).encode()
    if len(body) > MAX_LINE - 10:
        raise ValueError("message too long")
    return body + b"\t" + crc(body).encode() + b"\n"


def decode(line):
    """The message, or None when the line is damaged, too long or not an object with a type."""
    line = line.rstrip(b"\r\n")
    if len(line) > MAX_LINE or len(line) < 10 or line[-9:-8] != b"\t":
        return None
    body, tail = bytes(line[:-9]), bytes(line[-8:])
    if crc(body).encode() != tail:
        return None
    try:
        msg = json.loads(body.decode())
    except (ValueError, UnicodeError):
        return None
    return msg if isinstance(msg, dict) and isinstance(msg.get("t"), str) else None


def digest(preview):
    """Fingerprint of exactly what the owner sees. The robot computes it from the fields on its screen, the computer from
    the order it would send. An approval counts only when both agree."""
    return crc("|".join([str(preview[k]) for k in PREVIEW]).encode())


class Lines:
    """Collects bytes and returns whole messages. Damaged lines are counted and dropped."""

    def __init__(self):
        self.buf = b""
        self.bad = 0
        self.skip = False

    def feed(self, data):
        out = []
        self.buf += data
        while True:
            i = self.buf.find(b"\n")
            if i < 0:
                break
            line, self.buf = self.buf[:i], self.buf[i + 1:]
            if self.skip:                    # the rest of a line that was too long
                self.skip = False
                continue
            if not line.strip():
                continue
            msg = decode(line)
            if msg is None:
                self.bad += 1
            else:
                out.append(msg)
        if len(self.buf) > MAX_LINE:
            self.buf = b""
            self.bad += 1
            self.skip = True
        return out
