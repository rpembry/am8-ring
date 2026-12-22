"""AM8 order viewed from the foam end, with the mute lamp facing you."""

BLUE = bytes((0, 0, 23))
RED = bytes((125, 0, 0))
CENTER = (0, 14, 52, 120)
SIDES = (0, 0, 14, 80)


def chase(slot, level):
    """Center the meter under the mute lamp and grow symmetrically. The chase always wins."""
    if slot not in range(1, 13) or level not in range(4):
        raise ValueError("Expected slot 1..12 and level 0..3")
    pixels = [BLUE] * 12
    if level:
        pixels[7] = bytes((0, CENTER[level], 0))
        if level >= 2:
            pixels[6] = pixels[8] = bytes((0, SIDES[level], 0))
    pixels[slot - 1] = RED
    return (bytes.fromhex("a55afe260b0c") + b"".join(pixels) + b"\x16").ljust(
        256, b"\0"
    )
