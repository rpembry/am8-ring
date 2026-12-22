#!/usr/bin/python3 -IB
"""Move a red light around a blue AM8 ring. Press Ctrl+C to release it."""

from pathlib import Path
import argparse, hashlib, os, signal, subprocess, sys, time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import animation
import meter
from contextlib import nullcontext
import resource
import usb_worker as usb

BOOT = """import os,sys,hashlib
from pathlib import Path
d=(Path(os.environ['CREDENTIALS_DIRECTORY'])/'ring.py').read_bytes()
if hashlib.sha256(d).hexdigest()!=sys.argv.pop():raise SystemExit('worker source changed')
exec(compile(d,'ring-worker','exec'))
"""


def command(port, path, ino, direct, check_only):
    args = [
        port,
        path,
        str(ino),
        str(os.getuid()),
        str(os.getgid()),
        "check" if check_only else "light",
    ]
    file = HERE / "usb_worker.py"
    if os.access(path, os.R_OK | os.W_OK):
        return ["/usr/bin/python3", "-IB", str(file), *args]
    usb.need(not direct, "No USB write permission with --direct")
    print("Requesting authentication for one temporary USB worker.", flush=True)
    data = file.read_bytes()
    props = [
        "DevicePolicy=closed",
        "DeviceAllow=" + path + " rw",
        "NoNewPrivileges=yes",
        "ProtectSystem=strict",
        "ProtectHome=yes",
        "UMask=0077",
        "RestrictAddressFamilies=AF_UNIX",
        "CapabilityBoundingSet=CAP_SETUID CAP_SETGID",
        "SetCredential=ring.py:"
        + data.decode().replace("\\", "\\\\").replace("\n", "\\n"),
    ]
    out = ["/usr/bin/systemd-run", "--pipe", "--quiet", "--collect", "--wait"]
    for prop in props:
        out += ["-p", prop]
    return out + [
        "/usr/bin/python3",
        "-IB",
        "-c",
        BOOT,
        *args,
        hashlib.sha256(data).hexdigest(),
    ]


def list_ports():
    found = 0
    for vendor in sorted(usb.SYS.glob("*/idVendor")):
        d = vendor.parent
        try:
            if (
                vendor.read_text().strip() != "3142"
                or (d / "idProduct").read_text().strip() != "a010"
            ):
                continue
        except FileNotFoundError:
            continue
        found += 1
        try:
            _, _, desc, product = usb.identify(d.name, check_only=True)
            state = f"{profile(desc, product)}, firmware unverified"
        except (ValueError, OSError) as error:
            state = str(error)
        print(f"Port {d.name}  {state}")
    if not found:
        print("No standard AM8 (3142:a010) found.")


def profile(desc, product):
    return f"{product}, USB release {desc[13]:x}.{desc[12]:02x}"


def run(args):
    path, ino, desc, product = usb.identify(args.port, args.check)
    device = usb.SYS / args.port
    cmd = command(args.port, path, ino, args.direct, args.check)
    if args.check:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        usb.need(
            result.returncode == 0 and device.stat().st_ino == ino,
            "Version check failed or USB connection changed",
        )
        key = result.stdout.decode("ascii").strip()
        print(f"{profile(desc, product)}. {usb.describe(key)}")
        return
    serial = meter.target(device) if args.meter else None
    count = 0
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    p = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        bufsize=0,
        start_new_session=True,
    )
    handlers = {}
    try:
        usb.need(p.stdout.readline() == b"READY\n", "AM8 session did not start")
        for sig in (signal.SIGINT, signal.SIGTERM):
            handlers[sig] = signal.signal(sig, stop)
        usb.need(device.stat().st_ino == ino, "USB connection changed")
        if serial:
            print(
                "Opening the selected AM8 input for local levels. No audio saved.",
                flush=True,
            )
        with meter.capture(serial) if serial else nullcontext(None) as read:
            print("B5 0.7.4 verified. Press Ctrl+C to stop.", flush=True)
            due = time.monotonic()
            deadline = None if args.hold else due + args.seconds
            while not stopping and (deadline is None or time.monotonic() < deadline):
                frame = animation.chase(1 + (7 + count) % 12, read() if read else 0)
                usb.need(
                    p.stdin.write(frame) == 256 and p.stdout.readline() == b"OK\n",
                    "Lighting transfer failed",
                )
                count += 1
                due = max(due + 0.1, time.monotonic() + 0.085)
                time.sleep(
                    max(0, (min(due, deadline) if deadline else due) - time.monotonic())
                )
    finally:
        try:
            p.stdin.close()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.terminate()
                p.wait(timeout=3)
            receipt = p.stdout.read().splitlines()
        finally:
            p.stdout.close()
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
    usb.need(
        p.returncode == 0 and receipt and receipt[-1] == f"DONE {count}".encode(),
        "Could not confirm the final version check",
    )
    print(f"Released the AM8 after {count} frames. B5 0.7.4 verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select = parser.add_mutually_exclusive_group(required=True)
    select.add_argument(
        "--list", action="store_true", help="List AM8 USB ports from sysfs only"
    )
    select.add_argument("--port", help="Physical USB port from --list")
    parser.add_argument(
        "--meter",
        action="store_true",
        help="Open this mic for a local green speech meter",
    )
    parser.add_argument(
        "--direct", action="store_true", help="Use existing USB permissions only"
    )
    timer = parser.add_mutually_exclusive_group()
    timer.add_argument(
        "--check",
        action="store_true",
        help="Query firmware only, without lighting or audio",
    )
    timer.add_argument(
        "--seconds", type=int, default=15, help="Run for 1–3600 seconds (default 15)"
    )
    timer.add_argument("--hold", action="store_true", help="Continue until Ctrl+C")
    args = parser.parse_args()
    if args.check and (args.list or args.meter):
        parser.error("Use --check with --port and without --meter")
    try:
        if args.list:
            return list_ports()
        usb.need(os.getuid() != 0, "Run from your ordinary desktop account")
        usb.need(1 <= args.seconds <= 3600, "Choose 1–3600 seconds or --hold")
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        run(args)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        parser.error(str(e))
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
