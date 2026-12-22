"""Offline checks. Run python3 -B -m unittest -v from this directory."""

import io
import struct
import unittest
from types import SimpleNamespace
from contextlib import redirect_stdout
from unittest.mock import call, patch

import am8_chase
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


class VersionTests(unittest.TestCase):
    current = bytes.fromhex("a55a000e42000704022b020217020242350116").ljust(256, b"\0")
    older = bytes.fromhex("a55a000e42000703022b020217020242350116").ljust(256, b"\0")

    def test_known_versions_and_product(self):
        self.assertEqual(usb_worker.classify(self.current, "fifine AM8"), "supported")
        self.assertEqual(
            usb_worker.classify(self.current, "fifine Microphone"), "mismatch"
        )
        self.assertEqual(usb_worker.classify(self.older, "fifine Microphone"), "older")
        self.assertEqual(
            am8_chase.profile(bytes(13) + b"\x01", "fifine AM8"),
            "fifine AM8, USB release 1.00",
        )

    def test_unrecognized_replies(self):
        for patch_number in (1, 6):
            report = bytearray(self.current)
            report[7] = patch_number
            result = usb_worker.classify(report, "fifine AM8")
            self.assertEqual(result, f"b5 0.7.{patch_number}")
            self.assertIn(
                f"B5 0.7.{patch_number}, unsupported", usb_worker.describe(result)
            )
        for offset in (4, 14, 15, 16, 17):
            report = bytearray(self.current)
            report[offset] ^= 1
            self.assertEqual(usb_worker.classify(report, "fifine AM8"), "unknown")
        report = bytearray(self.current)
        report[8] ^= 1
        self.assertEqual(usb_worker.classify(report, "fifine AM8"), "b5 0.7.4")
        for broken in (self.current[:-1], self.current[:18] + bytes(238), bytes(256)):
            with self.assertRaises(ValueError):
                usb_worker.classify(broken, "fifine AM8")
        for result in ("b5 0.7.999", "b5 0.7.4\nREADY", "other"):
            with self.assertRaises(ValueError):
                usb_worker.describe(result)

    @patch("usb_worker.fcntl.ioctl")
    @patch("usb_worker.time.sleep")
    @patch("usb_worker.control")
    def test_check_only_queries_version(self, control, sleep, claim):
        control.side_effect = [usb_worker.HID, None, self.current]
        with redirect_stdout(io.StringIO()) as output, patch(
            "usb_worker.select.select"
        ) as wait:
            usb_worker.serve(-1, "fifine AM8", check_only=True)
        self.assertEqual(output.getvalue(), "supported\n")
        wait.assert_not_called()
        self.assertEqual(
            control.call_args_list,
            [
                call(-1, 129, 6, 0x2200, bytes(36)),
                call(-1, 33, 9, 0x200, usb_worker.VERSION),
                call(-1, 161, 1, 0x100, bytes(256)),
            ],
        )

    @patch("usb_worker.SYS")
    @patch("usb_worker.identify")
    @patch("am8_chase.os.access", return_value=True)
    @patch("am8_chase.subprocess.run")
    @patch("meter.capture")
    @patch("meter.target")
    def test_check_cli(self, target, capture, run, access, identify, sysfs):
        identify.return_value = ("device", 2, bytes(13) + b"\x01", "fifine Microphone")
        (sysfs / "port").stat.return_value.st_ino = 2
        run.return_value = SimpleNamespace(returncode=0, stdout=b"older\n")
        with redirect_stdout(io.StringIO()) as output:
            am8_chase.run(
                SimpleNamespace(port="port", direct=True, check=True, meter=False)
            )
        self.assertIn(
            "fifine Microphone, USB release 1.00. B5 0.7.3, unsupported",
            output.getvalue(),
        )
        self.assertEqual(run.call_args.args[0][-1], "check")
        self.assertEqual(run.call_args.kwargs["stdin"], am8_chase.subprocess.DEVNULL)
        target.assert_not_called()
        capture.assert_not_called()

    @patch("usb_worker.fcntl.ioctl")
    @patch("usb_worker.select.select", return_value=([], [], []))
    @patch("usb_worker.version")
    @patch("usb_worker.control", return_value=usb_worker.HID)
    def test_lighting_requires_both_version_checks(self, control, version, wait, claim):
        for result in ("older", "mismatch", "unknown", "b5 0.7.6"):
            version.return_value = result
            with self.assertRaises(ValueError):
                usb_worker.serve(-1, "fifine AM8")
        wait.assert_not_called()
        version.side_effect = ["supported", "older"]
        with redirect_stdout(io.StringIO()) as output, self.assertRaises(ValueError):
            usb_worker.serve(-1, "fifine AM8")
        self.assertEqual(output.getvalue(), "READY\n")


if __name__ == "__main__":
    unittest.main()
