_used = set()


class Pin:
    def __init__(self, name):
        self.name = name

    def claim(self):
        if self.name in _used:
            raise ValueError(f"{self.name} in use")
        _used.add(self.name)

    def release(self):
        _used.discard(self.name)


class cpu:
    uid = bytes.fromhex("5749434b00000001")
