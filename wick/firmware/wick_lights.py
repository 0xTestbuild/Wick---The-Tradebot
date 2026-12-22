"""Light patterns and the current limit. A light never carries a message alone: the screen always shows the word too."""

MA_PER_CHANNEL = 18.5      # SK6812 in the Flora NeoPixel v3: constant current per colour at full value (Adafruit 1260)
LIMIT_MA = 120.0           # all lights together, see docs/HARDWARE.md for the power budget
IDLE_MA = 1.0              # each light needs about this much even when dark

GREEN, RED, AMBER, BLUE, WHITE = 0x00FF40, 0xFF1010, 0xFF8000, 0x2060FF, 0x909090
# state: (colour, pattern)
STATES = {"PAUSED": (AMBER, "steady"), "PENDING": (BLUE, "breathe"), "PARTIAL": (BLUE, "half"), "FILLED": (GREEN, "steady"), "REJECTED": (RED, "blink"),
          "UNKNOWN": (AMBER, "blink"), "STALE": (WHITE, "half"), "NOLINK": (WHITE, "half")}


def split(c):
    return (c >> 16) & 255, (c >> 8) & 255, c & 255


def wave(t, pace):
    """0 to 1 and back, without trigonometry."""
    x = (t % pace) / pace
    x = 2 * x if x < 0.5 else 2 - 2 * x
    return x * x * (3 - 2 * x)


def limit(pixels):
    """Scale all lights down together when their sum would exceed the budget."""
    ma = sum([sum(p) for p in pixels]) / 255 * MA_PER_CHANNEL + IDLE_MA * len(pixels)
    if ma <= LIMIT_MA:
        return pixels
    k = (LIMIT_MA - IDLE_MA * len(pixels)) / (ma - IDLE_MA * len(pixels))
    return [tuple([int(v * k) for v in p]) for p in pixels]


def frame(model, state, t, level, quiet, hold=0.0):
    """Five lights: 0 and 1 eyes, 2 and 3 signature detail, 4 beside the dial. level is 0 to 10. hold is the approval progress, 0 to 1."""
    if level <= 0:
        return [(0, 0, 0)] * 5
    colour, pattern = STATES.get(state, (None, "idle"))
    if quiet and pattern != "idle":
        pattern = "steady"
    if colour is None:
        k = 0.35 if quiet else 0.25 + 0.75 * wave(t, model["pace"])
        eyes, sig, dial = (model["eyes"], 0.6), (model["light"], k), (model["light"], 0.15)
    else:
        k = {"steady": 1.0, "breathe": 0.2 + 0.8 * wave(t, 1.6), "blink": 1.0 if (t % 0.5) < 0.25 else 0.1, "half": 0.4}[pattern]
        eyes = (colour, k) if model["slot"] else (model["eyes"], 0.6)
        sig, dial = (colour, k), (colour, k * 0.5)
    if hold > 0:
        dial = (GREEN, hold)
    g = level / 10 * (0.12 if quiet else 0.6)
    out = [tuple([int(v * f * g) for v in split(c)]) for c, f in (eyes, eyes, sig, sig, dial)]
    if state == "PARTIAL" and not quiet:        # one of the two signature lights stays dark: half done
        out[3] = (0, 0, 0)
    return limit(out)
