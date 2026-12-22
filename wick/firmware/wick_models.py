"""The six characters. Only looks and idle manner differ. Safety, order steps and warnings are the same for all."""

# accent: screen colour. light: colour of the signature light. eyes: colour of the eye lights. slot: all four lights are one bar.
# face: idle face on the screen. pace: seconds of one idle light cycle. idle: lines shown while nothing needs the owner.
MODELS = {
    "shiftforge": {"name": "SHIFTFORGE", "accent": 0xE8721C, "eyes": 0x00D8FF, "light": 0x00D8FF, "slot": False, "pace": 1.6, "face": "bar",
                   "idle": ("Engine warm.", "Brakes checked first.", "Pit lane is clear.")},
    "nightveil": {"name": "NIGHTVEIL", "accent": 0xA070FF, "eyes": 0x7A28FF, "light": 0xB030D0, "slot": False, "pace": 6.0, "face": "slits",
                  "idle": ("Waiting.", "No chase.", "Night watch.")},
    "tux": {"name": "TUX TERMINAL", "accent": 0xF5B820, "eyes": 0x40FFB0, "light": 0x40FFB0, "slot": False, "pace": 3.5, "face": "dots",
            "idle": ("$ watching --quietly", "Show the working.", "Notes are open.")},
    "raster": {"name": "RASTER", "accent": 0x50FF70, "eyes": 0xFF9000, "light": 0xFF9000, "slot": True, "pace": 4.0, "face": "pixels",
               "idle": ("Seen worse. 1987.", "Think in months.", "Coffee, then charts.")},
    "keycap": {"name": "KEYCAP CAT", "accent": 0xC8A8FF, "eyes": 0x90FFD0, "light": 0xB080FF, "slot": False, "pace": 5.0, "face": "cat",
               "idle": ("Fees first. Then nap.", "Small steps.", "Purring. No rush.")},
    "drake": {"name": "VAULT DRAKE", "accent": 0xE0A030, "eyes": 0xFF9A00, "light": 0xFF7A00, "slot": False, "pace": 4.5, "face": "dragon",
              "idle": ("The pile is counted.", "Hands off the gold.", "Guarding.")},
}
DEFAULT = "shiftforge"


def get(name):
    return MODELS.get(name or DEFAULT) or MODELS[DEFAULT]
