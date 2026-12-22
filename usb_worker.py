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
VERSION = bytes.fromhex("a55a000016").ljust(256, b"\0")
SYS = Path("/sys/bus/usb/devices")


def need(test, why):
    if not test:
        raise ValueError(why)


def identify(port):
    need(
        re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*(?:\.[1-9][0-9]*)*", port),
        "Expected physical USB port",
    )
    d = SYS / port
    ino = d.stat().st_ino
    desc = (d / "descriptors").read_bytes()
    need(
        (d / "product").read_text().strip() == "fifine AM8"
        and (d / "manufacturer").read_text().strip() == "MV-SILICON"
        and hashlib.sha256(desc).hexdigest() == CONFIG,
        "Unsupported USB profile. Expected 'fifine AM8' with the tested B5 0.7.4 layout. See USAGE.md.",
    )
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
    return f"/dev/bus/usb/{bus:03}/{num:03}", ino, desc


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


def version(fd):
    control(fd, 33, 9, 0x200, VERSION)
    time.sleep(0.065)
    need(
        control(fd, 161, 1, 0x100, bytes(256)).startswith(B5),
        "Expected B5 0.7.4 with matching library versions",
    )


def serve(fd):
    fcntl.ioctl(fd, 0x8004550F, struct.pack("@I", 4))
    need(control(fd, 129, 6, 0x2200, bytes(36)) == HID, "Different vendor HID report")
    version(fd)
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
    version(fd)
    print("DONE", count, flush=True)


def worker(port, number, ino, uid, gid):
    path, current, desc = identify(port)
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
        serve(fd)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        worker(sys.argv[1], sys.argv[2], *map(int, sys.argv[3:]))
    except (OSError, ValueError) as e:
        sys.exit(str(e))
