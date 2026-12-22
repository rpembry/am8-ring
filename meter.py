"""Optional local speech meter. Never capture from an unspecified source."""

from array import array
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import select
import subprocess
import time


def target(device):
    """Resolve the selected USB device to one PipeWire capture node."""
    usb = device.resolve(strict=True)
    graph = json.loads(subprocess.check_output(["/usr/bin/pw-dump"], timeout=4))
    props = {item["id"]: item.get("info", {}).get("props", {}) for item in graph}
    matches = []
    for item in graph:
        node = props[item["id"]]
        if (
            item["type"] != "PipeWire:Interface:Node"
            or node.get("media.class") != "Audio/Source"
        ):
            continue
        owner = props.get(int(node.get("device.id", -1)), {})
        card = str(owner.get("api.alsa.card", node.get("api.alsa.card", "")))
        serial = str(node.get("object.serial", ""))
        if not card.isdecimal() or not serial.isdecimal() or int(serial) == 0:
            continue
        # The class link can point to an interface or its containing USB device.
        alsa = Path("/sys/class/sound") / ("card" + card)
        if alsa.resolve().is_relative_to(usb):
            matches.append(serial)
    if len(matches) != 1:
        raise ValueError("Need exactly one PipeWire input on that USB device")
    return matches[0]


def level(pcm):
    """Find the loudest 20 ms RMS window. Use three steps above the noise floor."""
    samples = array("h", pcm)
    peak = 0
    for start in range(0, len(samples), 960):
        window = samples[start : start + 960]
        peak = max(peak, math.sqrt(sum(x * x for x in window) / len(window)))
    db = 20 * math.log10(max(1, peak) / 32768)
    return sum(db >= threshold for threshold in (-48.5, -41.7, -32.7))


@contextmanager
def capture(serial):
    """Start only after USB verification. All processing is local, in memory."""
    command = [
        "/usr/bin/pw-record",
        "--target",
        serial,
        "-P",
        "{ node.dont-fallback=true node.dont-reconnect=true node.dont-move=true }",
        "--raw",
        "--format=s16",
        "--channels=1",
        "--rate=48000",
        "--latency=20ms",
        "-",
    ]
    recorder = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, bufsize=0
    )
    try:
        stream = recorder.stdout
        os.set_blocking(stream.fileno(), False)
        if not select.select([stream], [], [], 1.8)[0]:
            raise ValueError("No signal stream from the selected input")
        last = hold = time.monotonic()

        def read():
            nonlocal last, hold
            now = time.monotonic()
            data = stream.read()
            if data == b"" or recorder.poll() is not None or now - last > 0.8:
                raise ValueError("Microphone stream interrupted")
            if data:
                last = now
                step = level(data)
                if step:
                    hold = now + 0.2
                    return step
            return int(now < hold)

        yield read
    finally:
        recorder.terminate()
        try:
            recorder.wait(timeout=2)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
        recorder.stdout.close()
