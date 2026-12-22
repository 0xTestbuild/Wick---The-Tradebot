import world


def neopixel_write(pin, buf):
    assert pin.pin.name == "D6"
    for i in range(len(buf) // 3):
        g, r, b = buf[3 * i:3 * i + 3]
        world.lights[i] = (r, g, b)
