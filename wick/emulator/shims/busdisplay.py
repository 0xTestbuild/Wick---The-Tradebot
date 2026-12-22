"""Stands where the display controller is: keeps the start sequence and the picture that the last refresh sent."""
import world
from PIL import Image


class BusDisplay:
    def __init__(self, bus, init_sequence, *, width, height, colstart=0, rowstart=0, rotation=0, auto_refresh=True, **kw):
        assert (width, height, colstart, rowstart) == (320, 170, 35, 0) and rotation in (90, 270)
        self.width, self.height, self.root_group = width, height, None
        world.init_sequence = bytes(init_sequence)
        world.display_args = {"pins": bus.pins, "width": width, "height": height, "colstart": colstart, "rotation": rotation}
        world.screen = Image.new("RGB", (width, height))

    def refresh(self, **kw):
        im = Image.new("RGB", (self.width, self.height))
        if self.root_group is not None:
            self.root_group.draw(im, 0, 0, 1)
        world.screen = im
        world.words = [x for x in (getattr(i, "text", None) for i in self.root_group or ()) if x]
        return True

    def deinit(self):
        pass
