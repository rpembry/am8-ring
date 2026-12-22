"""Single-session AM8 HID worker for Linux x86-64. Reads only complete color reports."""

import ctypes
import fcntl
import hashlib
import os
from pathlib import Path
import re
import select
import stat
import struct
import sys
import time

CONFIG = "fad905f458c010d6117c07f5bebdb9b470ffabbf6985e504f6d86b55a9e5b8f3"
HID = bytes.fromhex(
    "0600ff0aaa55a101150026ff007508960001090181029600010901910295080901b102c0"
)
B5 = bytes.fromhex("a55a000e42000704022b020217020242350116")
B5_073 = bytes.fromhex("a55a000e42000703022b020217020242350116")
AM8 = "fifine AM8"
OLDER_NAME = "fifine Microphone"
RESULTS = {
    "supported": "B5 0.7.4, supported for lighting.",
    "older": "B5 0.7.3, unsupported. The tested unit kept its preset.",
    "mismatch": "B5 0.7.4, unsupported USB name for lighting.",
    "unknown": "Unknown firmware or library versions, unsupported for lighting.",
}
VERSION = bytes.fromhex("a55a000016").ljust(256, b"\0")
SYS = Path("/sys/bus/usb/devices")


def need(test, why):
    if not test:
        raise ValueError(why)


def identify(port, check_only=False):
    need(
        re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*(?:\.[1-9][0-9]*)*", port),
        "Expected physical USB port",
    )
    d = SYS / port
    ino = d.stat().st_ino
    desc = (d / "descriptors").read_bytes()
    product = (d / "product").read_text().strip()
    need(
        (d / "idVendor").read_text().strip() == "3142"
        and (d / "idProduct").read_text().strip() == "a010"
        and product in (AM8, OLDER_NAME)
        and (d / "manufacturer").read_text().strip() == "MV-SILICON"
        and hashlib.sha256(desc).hexdigest() == CONFIG,
        "Unsupported USB profile. See USAGE.md.",
    )
    need(check_only or product == AM8, "Lighting requires 'fifine AM8'. Try --check.")
    need(not (SYS / (port + ":1.4") / "driver").is_symlink(), "Vendor interface 4 busy")
    for other in SYS.glob("*/idVendor"):
        if other.parent != d and other.read_text().strip() == "3142":
            need(
                (other.parent / "idProduct").read_text().strip() != "a010",
                "Multiple standard AM8 units",
            )
    bus, num = (int((d / name).read_text()) for name in ("busnum", "devnum"))
    need(
        bus == int(port.split("-")[0]) and 1 <= num <= 127 and bus <= 999,
        "Invalid USB address",
    )
    need(
        (d / "dev").read_text().strip() == f"189:{128*(bus-1)+num-1}"
        and d.stat().st_ino == ino,
        "USB connection changed",
    )
    return f"/dev/bus/usb/{bus:03}/{num:03}", ino, desc, product


def valid(frame):
    return (
        len(frame) == 256
        and frame[:6] == b"\xa5\x5a\xfe\x26\x0b\x0c"
        and (
            frame[6:42] == frame[6:9] * 12
            or all(
                max(frame[i : i + 3]) <= 125 and sum(frame[i : i + 3]) <= 240
                for i in range(6, 42, 3)
            )
        )
        and frame[42:] == b"\x16" + bytes(213)
    )


def control(fd, kind, request, value, data):
    if (kind, request, value) == (33, 9, 0x200):
        need(data == VERSION or valid(data), "Unsupported output")
    else:
        need(
            (kind, request, value, len(data))
            in ((129, 6, 0x2200, 36), (161, 1, 0x100, 256)),
            "Unsupported input",
        )
    need(
        os.uname().machine == "x86_64" and struct.calcsize("@BBHHHIP") == 24,
        "Linux x86-64 required",
    )
    buf = ctypes.create_string_buffer(data, len(data))
    ctl = bytearray(
        struct.pack(
            "@BBHHHIP", kind, request, value, 4, len(data), 800, ctypes.addressof(buf)
        )
    )
    need(fcntl.ioctl(fd, 0xC0185500, ctl, True) == len(data), "Short USB transfer")
    return buf.raw


def classify(report, product):
    need(
        len(report) == 256 and report[:4] == b"\xa5\x5a\x00\x0e" and report[18] == 0x16,
        "Malformed version report",
    )
    if report.startswith(B5):
        return "supported" if product == AM8 else "mismatch"
    if report.startswith(B5_073):
        return "older"
    if report[4] == 0x42 and report[14:18] == b"\x02B5\x01":
        return "b5 " + ".".join(map(str, report[5:8]))
    return "unknown"


def describe(result):
    if result in RESULTS:
        return RESULTS[result]
    match = re.fullmatch(r"b5 ([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})", result)
    need(
        match and all(int(n) < 256 for n in match.groups()),
        "Unexpected worker response",
    )
    return f"B5 {result[3:]}, unsupported firmware or library versions."


def version(fd, product):
    control(fd, 33, 9, 0x200, VERSION)
    time.sleep(0.065)
    return classify(control(fd, 161, 1, 0x100, bytes(256)), product)


def serve(fd, product, check_only=False):
    fcntl.ioctl(fd, 0x8004550F, struct.pack("@I", 4))
    need(control(fd, 129, 6, 0x2200, bytes(36)) == HID, "Different vendor HID report")
    result = version(fd, product)
    if check_only:
        print(result, flush=True)
        return
    need(result == "supported", describe(result))
    print("READY", flush=True)
    last = 0
    count = 0
    while select.select([0], [], [], 3)[0]:
        frame = os.read(0, 256)
        if not frame:
            break
        need(valid(frame), "Malformed or unsupported frame")
        time.sleep(max(0, last + 0.09 - time.monotonic()))
        last = time.monotonic()
        control(fd, 33, 9, 0x200, frame)
        count += 1
        print("OK", flush=True)
    need(version(fd, product) == "supported", "AM8 version changed during lighting")
    print("DONE", count, flush=True)


def worker(port, number, ino, uid, gid, check_only):
    path, current, desc, product = identify(port, check_only)
    need(current == ino and path == number, "Different USB connection since launch")
    check = SYS / port
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        if os.getuid() == 0:
            need(uid > 0 and gid > 0, "Use an ordinary desktop account")
            os.setgroups([])
            os.setresgid(gid, gid, gid)
            os.setresuid(uid, uid, uid)
        need(os.geteuid() == uid > 0, "Cannot drop privileges")
        st = os.fstat(fd)
        need(
            stat.S_ISCHR(st.st_mode)
            and f"{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}"
            == (check / "dev").read_text().strip(),
            "Unexpected node",
        )
        need(
            os.read(fd, 18) == desc[:18] and check.stat().st_ino == ino,
            "Device changed before claim",
        )
        serve(fd, product, check_only)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        need(len(sys.argv) == 7 and sys.argv[6] in ("check", "light"), "Invalid mode")
        worker(
            sys.argv[1], sys.argv[2], *map(int, sys.argv[3:6]), sys.argv[6] == "check"
        )
    except (OSError, ValueError) as e:
        sys.exit(str(e))
