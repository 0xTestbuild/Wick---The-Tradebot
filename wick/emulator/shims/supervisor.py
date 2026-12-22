import world


class _Runtime:
    display = None

    @property
    def usb_connected(self):
        return world.usb


runtime = _Runtime()


def set_usb_identification(manufacturer=None, product=None, vid=-1, pid=-1):
    world.usb_setup.update(manufacturer=manufacturer, product=product)
