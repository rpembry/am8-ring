"""Install or remove am8-chase for this user. No privileged changes."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sys

SOURCE = Path(__file__).resolve().parent
PROGRAM = "am8-chase"
MAIN = "am8_chase.py"
FILES = (MAIN, "animation.py", "usb_worker.py", "meter.py")
MANIFEST = "installed.json"


def hashes(app):
    return {
        name: hashlib.sha256((app / name).read_bytes()).hexdigest() for name in FILES
    }


def install(app, link):
    if os.path.lexists(app) or os.path.lexists(link):
        raise ValueError(
            "Existing installation or name conflict. Check the paths before uninstalling."
        )
    sources = {name: (SOURCE / name).read_bytes() for name in FILES}
    for name, data in sources.items():
        compile(data, name, "exec")
    link.parent.mkdir(parents=True, exist_ok=True)
    app.mkdir(mode=0o700, parents=True)
    written = []
    try:
        for name, data in sources.items():
            path = app / name
            with path.open("xb") as f:
                written.append(path)
                f.write(data)
        (app / MAIN).chmod(0o700)
        with (app / MANIFEST).open("x") as f:
            written.append(app / MANIFEST)
            json.dump(hashes(app), f)
        link.symlink_to(app / MAIN)
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        app.rmdir()
        raise
    print("Installed", link)
    print("Find your port with", link, "--list")


def uninstall(app, link):
    if not link.is_symlink() or link.readlink() != app / MAIN:
        raise ValueError("Expected the original am8-chase link")
    if app.is_symlink() or not app.is_dir() or app.stat().st_uid != os.getuid():
        raise ValueError("Unexpected installation directory")
    paths = list(app.iterdir())
    if {p.name for p in paths} != {*FILES, MANIFEST} or any(
        p.is_symlink() or not p.is_file() for p in paths
    ):
        raise ValueError("Installed files changed. Preserving the directory.")
    if json.loads((app / MANIFEST).read_text()) != hashes(app):
        raise ValueError("Installed files were modified. Preserving the directory.")
    link.unlink()
    for path in paths:
        path.unlink()
    app.rmdir()
    print("Removed", link)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prefix",
        type=Path,
        default=Path.home() / ".local",
        help="User installation prefix (default ~/.local)",
    )
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    if os.getuid() == 0:
        parser.error("Run as your normal user without sudo")
    if not args.uninstall and (
        platform.system() != "Linux"
        or platform.machine() != "x86_64"
        or sys.version_info < (3, 10)
    ):
        parser.error(
            "Requires x86-64 Linux with /usr/bin/python3 version 3.10 or newer"
        )
    prefix = args.prefix.expanduser().resolve()
    try:
        action = uninstall if args.uninstall else install
        action(prefix / "lib" / PROGRAM, prefix / "bin" / PROGRAM)
    except (OSError, ValueError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
