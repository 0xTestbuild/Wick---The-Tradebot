"""Turns dial, press, hold and Pause into messages, and messages into screens. It holds no money logic and no keys.

Rules that live here because only the robot can enforce them:
- An approval needs a preview on the screen, a press that began after that preview appeared, and a full hold.
- Without a fresh word from the computer there is nothing to approve and the screen says NO LINK.
- Pause is repeated until the computer confirms it.
"""
import os
import time

import supervisor
import usb_cdc

import wick_lights
import wick_models
import wick_proto
from wick_hw import Hardware
from wick_ui import UI

FIRMWARE = "1.1.0"
HOLD_S = 1.2            # length of the approval hold
SETTLE_S = 0.4          # a preview must have been visible this long before the press that approves it
RESUME_S = 1.0          # length of the Pause hold that resumes
LINK_S = 3.0            # silence after which the link counts as lost
REPEAT_S = 0.7


class App:
    def __init__(self, hw, port, now):
        self.hw, self.port, self.now = hw, port, now
        self.model_name = os.getenv("WICK_MODEL") or wick_models.DEFAULT
        self.model = wick_models.get(self.model_name)
        self.ui = UI(hw.display, self.model)
        self.lines = wick_proto.Lines()
        self.status = {}
        self.card = None
        self.preview = None
        self.preview_at = self.preview_end = 0
        self.heard = self.sent = self.lights_at = -100
        self.welcomed = False
        self.level, self.quiet = 4, False
        self.dial_down = self.pause_down = None      # time the control went down
        self.done = False                            # this press has already been used
        self.pause_wanted = None                     # time of the last pause message that is not yet confirmed
        self.approving = None                        # [message, time sent, tries]
        self.hold = 0.0
        self.t0 = now()
        self.dial_check = self.t0

    # --- serial ---
    def send(self, msg):
        if self.port is None or not self.port.connected:
            return
        self.port.write(wick_proto.encode(msg))
        self.sent = self.now()

    def receive(self):
        if self.port is None:
            return
        if not self.port.connected:
            self.heard = -100
            return
        n = self.port.in_waiting
        if n:
            for msg in self.lines.feed(self.port.read(min(n, 512))):
                self.handle(msg)

    @property
    def linked(self):
        return self.welcomed and self.now() - self.heard < LINK_S

    def handle(self, m):
        t = m["t"]
        if t == "welcome":
            if m.get("v") != wick_proto.VERSION:
                self.card = {"title": "UPDATE WICK", "lines": ["The companion speaks", "another version."]}
                return
            self.welcomed = True
            self.preview = self.approving = None
        elif not self.welcomed:
            return
        self.heard = self.now()
        if t == "status":
            self.status = m
            self.level, self.quiet = m.get("level", 4), bool(m.get("quiet"))
            if m.get("model") and m["model"] != self.model_name:
                self.model_name = m["model"]
                self.model = self.ui.model = wick_models.get(self.model_name)
                self.ui.shown = None
            if m.get("paused"):
                self.pause_wanted = None
            if m.get("streaming"):
                self.preview = None
        elif t == "card":
            self.card, self.preview, self.approving = m, None, None
        elif t == "preview":
            if all([isinstance(m.get(k), str) for k in wick_proto.PREVIEW]):
                if self.preview is None or self.preview["id"] != m["id"]:
                    self.preview, self.preview_at, self.approving = m, None, None
                    self.preview_end = self.now() + m.get("ttl", 0)

    # --- controls ---
    def controls(self):
        now = self.now()
        turn, dial, pause = self.hw.read()
        # Pause: acts on the way down, so it never waits for a release. Holding it resumes, but only from a pause that was already in force.
        if pause and self.pause_down is None:
            self.pause_down = now
            self.resume_ok = bool(self.status.get("paused")) and self.linked
            self.resumed = False
            if not self.resume_ok:
                self.pause_wanted = -100
                self.preview = None
        elif not pause:
            self.pause_down = None
        elif self.resume_ok and not self.resumed and now - self.pause_down >= RESUME_S:
            self.resumed = True
            self.send({"t": "resume"})
        if self.pause_wanted is not None and now - self.pause_wanted >= REPEAT_S:
            self.pause_wanted = now
            self.send({"t": "pause"})
        # Dial
        self.hold = 0.0
        if turn and self.linked and not dial:
            self.preview = self.approving = None
            self.send({"t": "turn", "n": turn})
        if dial and self.dial_down is None:
            self.dial_down, self.done = now, False
            self.armed = self.can_approve() and self.preview_at is not None and now - self.preview_at >= SETTLE_S
            self.armed_id = self.preview["id"] if self.preview else None
        elif dial and not self.done and self.armed:
            if not self.can_approve() or self.preview["id"] != self.armed_id:
                self.done = True                             # the offer changed under the finger: start over
            else:
                self.hold = min(1.0, (now - self.dial_down) / HOLD_S)
                if self.hold >= 1.0:
                    self.done = True
                    self.approving = [{"t": "approve", "id": self.armed_id, "digest": wick_proto.digest(self.preview)}, -100, 0]
        elif not dial and self.dial_down is not None:
            if not self.done and now - self.dial_down < 0.6 and self.linked:
                self.send({"t": "press"})
            self.dial_down = None
        if self.approving and now - self.approving[1] >= REPEAT_S and self.approving[2] < 5 and self.linked:
            self.approving[1] = now                          # the same approval again. The computer counts it once
            self.approving[2] += 1
            self.send(self.approving[0])

    def can_approve(self):
        s = self.status
        return (self.linked and self.preview is not None and self.approving is None and self.now() < self.preview_end
                and not s.get("streaming") and not (s.get("paused") and self.preview.get("opens", True)))

    # --- output ---
    def draw(self):
        now, s = self.now(), self.status
        if self.hw.dial is None:
            self.ui.card(s.get("mode", ""), "CHECK CABLE", "warn", {"title": "DIAL MISSING", "lines": ["Plug the 4 pin cable", "into the dial board."], "foot": "Trading stays paused"})
            return "NOLINK"
        if not self.linked:
            if self.welcomed:
                self.ui.card("", "NO LINK", "warn", {"title": "LINK LOST", "title_tone": "warn", "lines": ["New entries are paused", "on the computer."], "foot": "Protective exits stay on"})
            elif self.card:
                self.ui.card("", "NO LINK", "warn", self.card)
            else:
                self.ui.idle("", "NO LINK", "warn", self.model["name"], "Start the companion")
            return "NOLINK"
        mode, state, tone = s.get("mode", "?"), s.get("state", ""), s.get("tone", "")
        if self.approving:
            self.ui.card(mode, "PENDING", "info", {"title": "APPROVAL SENT", "lines": ["Waiting for the", "computer to confirm."]})
            return "PENDING"
        if self.preview:
            self.ui.preview(mode, state, tone, self.preview, max(0, int(self.preview_end - now + 0.99)),
                            bool(s.get("paused")) and self.preview.get("opens", True))
            if self.preview_at is None:
                self.preview_at = self.now()
            self.ui.hold(self.hold)
        elif self.card and self.card.get("kind") != "idle":
            self.ui.card(mode, state, tone, self.card)
        else:
            idle, c = self.model["idle"], self.card or {}
            line = idle[int((now - self.t0) / 20) % len(idle)]
            if "amount" in c:
                self.ui.home(mode, state, tone, c, c.get("foot") or line)
            else:
                self.ui.idle(mode, state, tone, "New entries are paused" if s.get("paused") else line, c.get("foot", "Turn the dial"))
        return s.get("light", "")

    def tick(self):
        now = self.now()
        self.receive()
        if self.hw.dial is None and now - self.dial_check > 2:
            self.dial_check = now
            self.hw.connect_dial()
        self.controls()
        if self.port is not None and self.port.connected:
            if not self.linked and now - self.sent > 1:
                self.send({"t": "hello", "v": wick_proto.VERSION, "fw": FIRMWARE, "model": self.model_name, "uid": uid()})
            elif self.linked and now - self.sent > 1:
                self.send({"t": "alive", "bad": self.lines.bad, "dial": self.hw.dial is not None})
        light = self.draw()
        if now - self.lights_at > (0.5 if self.quiet else 0.05):
            self.lights_at = now
            self.hw.lights(wick_lights.frame(self.model, light, now - self.t0, self.level, self.quiet, self.hold))
        self.hw.screen_level(self.level if supervisor.runtime.usb_connected else None)


def uid():
    import binascii

    import microcontroller
    return binascii.hexlify(microcontroller.cpu.uid).decode()


def main():
    port = usb_cdc.data
    if port is not None:
        port.timeout = 0
        port.write_timeout = 0.05
    app = App(Hardware(), port, time.monotonic)
    while True:
        app.tick()
        time.sleep(0.005)
