import world


def enable(*, console=True, data=False):
    world.usb_setup.update(console=console, data=data)


class _Data:
    timeout = write_timeout = None

    @property
    def connected(self):
        return world.link.client is not None

    @property
    def in_waiting(self):
        return min(len(world.link.rx), 256)          # the real buffer is small as well

    def read(self, n=-1):
        with world.lock:
            n = len(world.link.rx) if n < 0 else n
            d, world.link.rx = world.link.rx[:n], world.link.rx[n:]
        return d

    def write(self, b):
        return world.link.write(b)


data = _Data()
