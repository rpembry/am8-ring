"""Offline checks. Run python3 -B -m unittest -v from this directory."""

import struct
import unittest

import animation
import meter
import usb_worker


class RingTests(unittest.TestCase):
    def test_all_chase_positions_and_levels(self):
        for level, (center, side) in enumerate(((0, 0), (14, 0), (52, 14), (120, 80))):
            for slot in range(1, 13):
                with self.subTest(level=level, slot=slot):
                    frame = animation.chase(slot, level)
                    self.assertTrue(usb_worker.valid(frame))
                    self.assertEqual(frame[:6], bytes.fromhex("a55afe260b0c"))
                    self.assertEqual(frame[42:], b"\x16" + bytes(213))
                    pixels = list(struct.iter_unpack("3B", frame[6:42]))
                    expected = [(0, 0, 23)] * 12
                    if center:
                        expected[7] = (0, center, 0)
                    if side:
                        expected[6] = expected[8] = (0, side, 0)
                    expected[slot - 1] = (125, 0, 0)
                    self.assertEqual(pixels, expected)

    def test_invalid_position_or_level(self):
        for args in ((0, 0), (13, 0), (1, -1), (1, 4)):
            with self.assertRaises(ValueError):
                animation.chase(*args)

    def test_rms_steps(self):
        for expected, amplitude in enumerate((0, 180, 400, 1000)):
            pcm = struct.pack("<hh", amplitude, -amplitude) * 480
            self.assertEqual(meter.level(pcm), expected)

    def test_loudest_window_wins(self):
        loud = struct.pack("<h", 1000) * 960
        self.assertEqual(meter.level(bytes(1920) + loud + bytes(1920)), 3)

    def test_malformed_reports(self):
        frame = animation.chase(1, 1)
        for data in (frame[:-1], frame + b"\0", bytes(256), usb_worker.VERSION):
            self.assertFalse(usb_worker.valid(data))
        for offset in (*range(6), *range(42, 256)):
            broken = bytearray(frame)
            broken[offset] ^= 1
            self.assertFalse(usb_worker.valid(bytes(broken)), offset)

    def test_mixed_color_limits(self):
        frame = animation.chase(1, 0)
        for rgb in ((126, 0, 0), (100, 100, 41)):
            self.assertFalse(usb_worker.valid(frame[:6] + bytes(rgb) + frame[9:]))


if __name__ == "__main__":
    unittest.main()
