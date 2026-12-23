# AM8 Ring for Linux

**[I Just Wanted to Change the Color of My Microphone (AI DRAFT)](https://randallembry.substack.com/p/i-just-wanted-to-change-the-color)** is the primary guide. It covers the firmware comparison, the 12 ring positions, the USB report format and the Linux setup.

A red light circles the blue ring of a standard FIFINE AM8. Speak and the optional green meter brightens under the mute lamp. The red spot passes right through the meter.

[Install, run and troubleshoot](USAGE.md) · [See how a frame is built](animation.py) · [Inspect USB checks](usb_worker.py)

## Try it

Use an x86-64 Linux desktop with Python 3.10 or later. These commands install under your own account. Read [the compatibility notes](USAGE.md#check-compatibility) first.

```sh
git clone https://github.com/rpembry/am8-ring.git
cd am8-ring
./install.sh
~/.local/bin/am8-chase --list
```

Replace `1-2.3` with the port shown for your mic. Close other lighting controllers first. **Check the firmware before trying the effect.** The check asks the device for its version without starting the lights or opening a microphone stream.

```sh
~/.local/bin/am8-chase --port 1-2.3 --check
```

When the checker recognizes the supported profile, try a short chase. The second command adds the meter.

```sh
~/.local/bin/am8-chase --port 1-2.3 --seconds 15
~/.local/bin/am8-chase --port 1-2.3 --meter --hold
```

Press **Ctrl+C** to stop. Run `./install.sh --uninstall` from the checkout to remove the tool.

**The meter opens a local PipeWire input.** It measures volume in memory and discards the audio. It can still respond when another app is muted. Use the first command for lights alone.

## What we tested

We tested the standard USB AM8 (`3142:a010`) on Fedora. The same physical microphone reported USB release 1.00 both times. A second mic also ran the chase on B5 0.7.4. The AM8 Pro and XLR-only connections are outside this release.

| Device reply | USB product | What we observed |
| --- | --- | --- |
| B5 0.7.3 | `fifine Microphone` | Preset stayed on. All eight checks returned the previous version reply. |
| B5 0.7.4 | `fifine AM8` | On the same microphone after V5, all eight checks returned lighting replies. We saw the colors, chase and meter work. |
| Other versions | Varies | Untested. The tool leaves the lights alone. |

This independent project sends temporary lighting frames. It includes no firmware, flashing tools, background services or integration with a specific call app. You can run the offline checks with `python3 -B -m unittest -v`.

If you try it, please report your Linux distribution, USB product name, firmware version if known, and what you saw on the ring. Leave out serial numbers, recordings and device logs containing personal information.
