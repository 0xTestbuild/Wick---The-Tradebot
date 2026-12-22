import world


class PWMOut:
    def __init__(self, pin, *, duty_cycle=0, frequency=500, variable_frequency=False):
        pin.claim()
        self.duty_cycle = duty_cycle

    def __setattr__(self, k, v):
        assert 0 <= v <= 65535
        world.duty = v
