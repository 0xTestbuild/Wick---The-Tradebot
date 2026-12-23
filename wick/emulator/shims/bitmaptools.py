"""The two functions that Wick uses, with the same rules for the order of the pixels."""


def readinto(bitmap, file, bits_per_pixel):
    each, row = 8 // bits_per_pixel, (bitmap.width * bits_per_pixel + 7) // 8
    for y in range(bitmap.height):
        data = file.read(row)
        if len(data) != row:
            raise EOFError
        for x in range(bitmap.width):
            bitmap[x, y] = (data[x // each] >> bits_per_pixel * (x % each)) & ((1 << bits_per_pixel) - 1)


def blit(dest_bitmap, source_bitmap, x, y, *, x1=0, y1=0, x2=None, y2=None):
    part = (x1, y1, source_bitmap.width if x2 is None else x2, source_bitmap.height if y2 is None else y2)
    dest_bitmap.image.paste(source_bitmap.image.crop(part), (x, y))
