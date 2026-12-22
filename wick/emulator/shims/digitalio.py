import world


class Direction:
    INPUT, OUTPUT = "in", "out"


class Pull:
    UP, DOWN = "up", "down"


class DriveMode:
    PUSH_PULL, OPEN_DRAIN = "pp", "od"


class DigitalInOut:
    def __init__(self, pin):
        pin.claim()
        self.pin, self.direction, self.pull = pin, Direction.INPUT, None

    def switch_to_input(self, pull=None):
        self.direction, self.pull = Direction.INPUT, pull

    def switch_to_output(self, value=False, drive_mode=None):
        self.direction = Direction.OUTPUT

    @property
    def value(self):
        assert self.pin.name == "D5" and self.pull == Pull.UP, "only Pause is read, and it needs its pull up"
        world.looks += 1
        return not world.pause_pressed

    def deinit(self):
        self.pin.release()
