"""Names that the Adafruit libraries use in type hints. A robot does not have this module, a PC evaluates the hints."""


def __getattr__(name):
    return object
