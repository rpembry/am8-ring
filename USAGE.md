# Run the ring on Linux

A red spot travels clockwise on blue in about 1.2 seconds per lap. With `--meter`, the middle of the front edge glows green as you speak. Louder sounds brighten the center and spread to either side. The red spot stays visible as it passes through the meter.

## Check compatibility

- A standard FIFINE AM8 on USB, ID `3142:a010`, manufacturer `MV-SILICON`, matching the tested USB layout. Connect one AM8 at a time. The Pro and XLR-only operation are outside the scope of this tool.
- x86-64 Linux with `/usr/bin/python3` version 3.10 or newer. The Python code uses only the standard library.
- Existing read/write access to the USB device, or a desktop with systemd, `systemd-run` and an authentication agent.
- For the optional meter, local PipeWire with WirePlumber, `pw-dump` and `pw-record` in `/usr/bin`, and one capture source for the selected mic.

Two standard AM8s reported USB release 1.00. On one running B5 0.7.3 with the USB name `fifine Microphone`, 250 chase frames and 90 solid-color frames left the preset unchanged. Linux completing a transfer does not tell you what the LEDs did. Lighting requires the USB name `fifine AM8`, matching USB and HID descriptors and the full expected B5 0.7.4 reply, including library versions. This project contains no firmware or updater. Ask FIFINE about support for your particular revision before considering a change.

## Install and run

Review the files first. Run these commands from the repository as your ordinary user, without sudo.

```sh
./install.sh
~/.local/bin/am8-chase --list
```

Listing checks the Linux USB inventory without opening the microphone. Copy the physical port from the output and substitute it for the example value below.

```sh
port=1-2.3
~/.local/bin/am8-chase --port "$port" --check
```

`--check` queries the firmware on either `fifine Microphone` or `fifine AM8`. It sends no lighting frames and opens no audio stream. It prints the USB name and release, the application version for recognized B5 replies, and whether lighting is supported. A successful query can report an unsupported version. Proceed only if the result says **B5 0.7.4, supported for lighting**.

```sh
~/.local/bin/am8-chase --port "$port" --seconds 15
```

Live runs check the microphone version before and after the effect. If USB permission is needed, the desktop may prompt for authorization for a temporary systemd service. It opens the selected device, drops privileges and claims only the lighting interface. It can send a version inquiry and lighting frames. It never detaches a driver or requests a firmware update. Use `--direct` to require existing USB permissions and skip the prompt.

To enable the speech meter, run this command and press **Ctrl+C** to finish.

```sh
~/.local/bin/am8-chase --port "$port" --meter --hold
```

**The meter opens a separate local microphone stream.** It uses short RMS measurements in memory and saves or sends no audio. It targets the AM8 input on the selected USB port and requests no fallback or automatic reconnection. Muting another app might leave this stream active. Stop the meter when you finish. The lights do not establish whether any other app is sharing audio.

The default run lasts 15 seconds. Choose `--seconds` from 1 to 3600 or `--hold` for continuous operation. When the host stops refreshing the ring, the previous preset should return. If the device is busy or disconnects, close competing lighting apps, check the physical connection, and run `--list` again. If the meter cannot resolve a unique source, try the light-only command while checking your PipeWire input profile.

## Remove

Run the following from the repository after stopping the effect.

```sh
./install.sh --uninstall
```

The installer places the four Python modules under `~/.local/lib/am8-chase` and a link in `~/.local/bin`. It leaves existing files alone and refuses to remove changed or unexpected files. Use the same `--prefix PATH` for both commands if you chose another location. No permanent service or USB permission rule is installed.

To skip installation entirely, run `/usr/bin/python3 -IB am8_chase.py` from the source directory with the same arguments.
