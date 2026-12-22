import world
from microcontroller import Pin

for _n in ("A0", "A1", "A2", "A3", "D4", "D5", "D6", "D9", "D10", "D11", "D12", "D13", "SCK", "MOSI", "MISO", "NEOPIXEL"):
    globals()[_n] = Pin(_n)


class _I2C:
    def try_lock(self):
        return True

    def unlock(self):
        pass

    def _there(self, address):
        if address != 0x36 or not world.dial_present:
            raise OSError(19, "No such device")

    def writeto(self, address, buf, start=0, end=None):
        self._there(address)
        world.seesaw.write(bytes(buf)[start:end])

    def readfrom_into(self, address, buf, start=0, end=None):
        self._there(address)
        end = len(buf) if end is None else end
        buf[start:end] = world.seesaw.read(end - start)


_i2c, _spi = _I2C(), object()


def STEMMA_I2C():
    return _i2c


def SPI():
    return _spi
