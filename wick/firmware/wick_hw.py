"""The electronics. Pin map in docs/HARDWARE.md. Nothing else in the firmware touches a pin."""
import os

import board
import digitalio
import neopixel
import pwmio
import supervisor
from adafruit_seesaw import digitalio as ss_io
from adafruit_seesaw import neopixel as ss_pixel
from adafruit_seesaw import rotaryio, seesaw
from adafruit_st7789 import ST7789
from fourwire import FourWire

DIAL_ADDRESS = 0x36
DIAL_BUTTON = 24
DIAL_PIXEL = 6


class Hardware:
    def __init__(self):
        self.backlight = pwmio.PWMOut(board.D12, frequency=1000, duty_cycle=0)   # dark until USB has granted power
        self.pixels = neopixel.NeoPixel(board.D6, 4, brightness=1.0, auto_write=False)
        self.pixels.fill(0)
        self.pixels.show()
        self.pause_pin = digitalio.DigitalInOut(board.D5)
        self.pause_pin.switch_to_input(pull=digitalio.Pull.UP)
        if supervisor.runtime.display:                       # kept from an earlier run
            supervisor.runtime.display.deinit()
        bus = FourWire(board.SPI(), command=board.D10, chip_select=board.D9, reset=board.D11, baudrate=24_000_000)
        # The visible 170 rows start at column 35 of the controller's 240.
        self.display = ST7789(bus, width=320, height=170, colstart=35, rotation=int(os.getenv("WICK_ROTATION") or 270), auto_refresh=False)
        self.dial = None
        self.last = 0
        self.connect_dial()

    def connect_dial(self):
        """The dial sits on a cable. If it is missing the robot says so instead of guessing."""
        try:
            s = seesaw.Seesaw(board.STEMMA_I2C(), addr=DIAL_ADDRESS)
            s.pin_mode(DIAL_BUTTON, s.INPUT_PULLUP)
            self.button = ss_io.DigitalIO(s, DIAL_BUTTON)
            self.encoder = rotaryio.IncrementalEncoder(s)
            self.dial_pixel = ss_pixel.NeoPixel(s, DIAL_PIXEL, 1, auto_write=True)
            self.last = self.encoder.position
            self.dial = s
        except (OSError, ValueError, RuntimeError):
            self.dial = None
        return self.dial is not None

    def read(self):
        """(clicks since the last call, dial pressed, Pause pressed). A lost dial reads as untouched."""
        turn, pressed = 0, False
        if self.dial:
            try:
                pos = self.encoder.position
                turn, self.last = self.last - pos, pos           # the board counts clockwise as negative
                pressed = not self.button.value
            except OSError:
                self.dial = None
                turn, pressed = 0, False
        return turn, pressed, not self.pause_pin.value

    def lights(self, colours):
        for i in range(4):
            self.pixels[i] = colours[i]
        self.pixels.show()
        if self.dial:
            try:
                self.dial_pixel[0] = colours[4]
            except OSError:
                self.dial = None

    def screen_level(self, level):
        """0 to 10. The screen never goes fully dark while a warning may be on it."""
        self.backlight.duty_cycle = 0 if level is None else int(65535 * (0.08 + 0.92 * max(0, min(10, level)) / 10))
