class FourWire:
    def __init__(self, spi, *, command, chip_select, reset=None, baudrate=24_000_000, polarity=0, phase=0):
        for p in (command, chip_select, reset):
            p.claim()
        self.pins = (command.name, chip_select.name, reset.name)
