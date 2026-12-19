# AppleBridge

**AppleBridge connects a real Apple IIe to a Linux shell and disk-image library over a serial connection.** Originally built around a Raspberry Pi Zero W, it can run on a suitable Linux host with Python 3, a supported serial interface, and access to the Apple II serial cable. The Pi is not required.

The project combines an interactive serial bridge, a paced Smart Display terminal, and an experimental ADTPro 2.1.0 Wide-compatible disk-image server under one SSH-friendly text menu.

## Features and status

| Mode | Purpose | Configuration | Status |
| --- | --- | --- | --- |
| **Bridge Mode** | Interactive Linux shell on the Apple IIe through a serial terminal program | 1200 baud, 8N1, 80 columns; 18 ms output pacing | Tested on a physical Apple IIe |
| **Smart Display** | Alternative terminal with selectable pacing and display filtering | Safe 1200; Adaptive 1200; experimental 2400/4800; experimental mono | Terminal operation tested; higher speeds and native mono effects not verified |
| **ADTPro-Wide** | Serve `.DSK` images to an ADTPro client on the Apple IIe for writing to floppy | 19200 baud, 8N1; matching client settings required | Physical floppy downloads/writes tested; not all protocol directions or error cases verified |
| **Unified TUI** | Choose modes, inspect images, and manage the optional `applebridge.service` | Run over SSH or a local Linux terminal | Tested with the above modes |

ADTPro-Wide uses `--experimental-wide-get`. **Use a disposable floppy for new transfer tests.** Successful image downloads and writes do not establish that uploads from the Apple II are supported or verified.

## Hardware and software

- Apple IIe with a working serial interface, such as a **Super Serial Card**, and appropriate serial cable/adapter. The original tested setup used an SSC in slot 2 and a PL2303 USB-to-RS-232 adapter.
- A terminal application on the Apple IIe for Bridge/Smart Display (the tested setup uses **ASCII Express Professional 4.20**). ADTPro-Wide instead requires an **ADTPro client disk** booted on the Apple IIe.
- A **Linux** host with Python 3, `pip`, and a usable serial device. A Raspberry Pi Zero W is one tested example, not a requirement.
- The Python package **pyserial** (`pyserial>=3.5,<4`).
- SSH access is convenient for operating the TUI remotely, but not essential if the Linux host has a local terminal.

This repository currently uses Linux-specific PTY, terminal, device-path, and optional systemd functionality. **Windows and macOS are not claimed as supported hosts.**

## Installation (Linux)

### 1. Connect the hardware

Connect the Apple IIe serial port to the Linux host's serial adapter using the appropriate RS-232 cabling. Do not assume every USB serial cable is wired as a null modem. Confirm the card's slot and communication settings on the Apple IIe.

### 2. Clone and install Python dependencies

Run on the **Linux host**:

```bash
git clone https://github.com/vcx312/AppleBridge.git
cd AppleBridge
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

The virtual environment keeps dependencies separate from the system Python. Activate it again in future terminal sessions before running the menu. The menu launches its child programs using the same Python interpreter.

### 3. Identify your serial port

On the **Linux host**:

```bash
ls -l /dev/serial/by-id/ 2>/dev/null
ls -l /dev/ttyUSB* /dev/ttyACM* 2>/dev/null
```

The default is `/dev/ttyUSB0`. Prefer a stable `/dev/serial/by-id/...` path when available. Your Linux account must have permission to open the serial device (often via the `dialout` group); group changes may require signing out and back in.

To select a different port for the TUI:

```bash
export APPLEBRIDGE_PORT=/dev/ttyUSB0
```

Replace the value with your actual port. Do not run two serial modes against the same port simultaneously.

### 4. Prepare a disk-image directory (for ADTPro-Wide)

```bash
mkdir -p ~/adtpro-disks
```

Put supported, valid `.DSK` disk images there. A standard 140 KB floppy image is **143,360 bytes**. Keep names simple, for example `DCOM.DSK`, with no trailing spaces. The TUI defaults to `~/adtpro-disks`; override it with:

```bash
export APPLEBRIDGE_DISKS="$HOME/adtpro-disks"
```

### 5. Start the unified menu

From the cloned `AppleBridge` directory, with the virtual environment active:

```bash
python3 applebridge-menu.py
```

The menu is interactive and must run in a terminal (for example, an SSH session). Start with **Status and disk images** to confirm the serial port and image directory.

## Using the modes

### Bridge Mode

1. On the Apple IIe, launch ASCII Express or another compatible serial terminal.
2. Configure **1200 baud, 8 data bits, no parity, 1 stop bit (8N1), 80 columns**.
3. In the Linux TUI, select **1) Bridge Mode** and confirm the launch.
4. Use the Linux shell from the Apple IIe. Stop the mode with **Ctrl+C in the Linux/SSH console** to return to the menu.

This mode uses the `applebridge.py` terminal implementation, not the separate FastTerminal engine. The shell is on the Linux host; the Apple IIe is the serial terminal.

### Smart Display Terminal

Select **3) Smart Display** in the unified menu, then choose:

| Profile | Intended behavior |
| --- | --- |
| 1. Safe | 1200 baud, 18 ms per-character pacing |
| 2. Adaptive | 1200 baud, 12 ms pacing plus 60 ms after LF |
| 3. Fast 2400 | Experimental 2400-baud profile |
| 4. Fast 4800 | Experimental 4800-baud profile |
| 5. Adaptive native mono | Adaptive profile with experimental monochrome control bytes |

Set the Apple IIe terminal's baud rate to match the selected profile before launching. The mono profile attempts to map formatting to native control bytes, but **inverse-video effects have not been verified in ASCII Express**. Fastfetch text displaying correctly does not prove those effects work. Higher-speed profiles can drop characters on real hardware.

Stop the active mode with **Ctrl+C in the Linux/SSH console**. The menu returns to the Smart Display profile selector.

### ADTPro-Wide disk transfer

1. Copy a valid `.DSK` image into `~/adtpro-disks` (or your configured `APPLEBRIDGE_DISKS` directory).
2. Boot the **ADTPro client disk** on the physical Apple IIe, not ASCII Express.
3. Configure the ADTPro client's serial interface and baud rate to match the host: **19200 baud** by default. Select the correct serial card/slot.
4. In the Linux TUI, select **2) ADTPro-Wide**, then confirm launch.
5. From the Apple IIe ADTPro client, request the directory/image and write it to a **scratch floppy**. Verify the result by booting or reading the floppy.
6. End the host session with **Ctrl+C** in the Linux/SSH console.

The menu launches the equivalent of:

```bash
python3 applebridge.py --mode adtpro --experimental-wide-get \
  --port /dev/ttyUSB0 --baud 19200 \
  --disks "$HOME/adtpro-disks" --log-level INFO
```

Change the port if yours differs. `SIZE missing/invalid` means the server could not locate or accept the requested image; check exact filename, directory, and image size. An `invalid filename characters` protocol error may also indicate malformed serial input or loss of framing, not just a bad filename.

## Optional background service

The repository includes an **example** `applebridge.service`, but the TUI does **not** require systemd. Its service-management choices assume a Linux system with `systemctl`, `sudo`, and a service named `applebridge.service` already installed.

The checked-in service file contains `YOUR_USERNAME` placeholders and a home-directory script path. **Do not install it unchanged.** If you choose to configure it, update `User`, `WorkingDirectory`, and `ExecStart` to your real account, repository path, and Python interpreter. Keep in mind that the service and interactive modes cannot own the same serial port simultaneously.

When launching a mode, the TUI stops an active `applebridge.service` and attempts to restore it afterward. If it was inactive beforehand, the menu leaves it inactive. Check service state after an interrupted session.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Serial port missing or permission denied | Confirm `APPLEBRIDGE_PORT`, USB connection, `/dev/serial/by-id/`, and user serial-device permissions. |
| Serial port busy | Stop the other program or service using the same device. |
| ADTPro client times out | Confirm **both sides** use the same baud rate and 8N1, then restart the client if a prior session ended mid-transfer. |
| Image not listed / `SIZE missing/invalid` | Check `APPLEBRIDGE_DISKS`, exact filename (including trailing spaces), `.DSK` extension, and file size. |
| Fastfetch layout or ANSI effects look wrong | Verify 80-column mode; use a conservative Smart Display profile. ANSI cursor positioning and native monochrome effects may not be supported by the Apple IIe terminal software. |
| High-speed output loses characters | Return to 1200 baud and Safe or Adaptive timing. |
| Service fails to start | Inspect `systemctl status applebridge.service` and `journalctl -u applebridge.service -n 25 --no-pager`. |

## Tests and development

Run the automated tests from the repository root:

```bash
python3 -m unittest discover -s tests -q
```

The consolidated project passed **69 tests** during integration on the development host. Automated protocol tests do not replace validation with real Apple IIe hardware. The `fixtures/` and `tests/reference/` files are required by some tests.

## Project notes

AppleBridge began as a serial-to-Linux terminal bridge for an Apple IIe, later gaining ADTPro-Wide image serving and paced Smart Display profiles. The project retains experimental protocol and display options so they can be improved without overstating hardware compatibility.

**Visuals:** None generated for this README.

## License

AppleBridge is distributed under the GNU General Public License,
version 2 or (at your option) any later version.

See [LICENSE](LICENSE) for the complete license terms.

## Acknowledgments

AppleBridge's ADTPro-Wide implementation was developed through
reverse engineering and close study of the publicly available
ADTPro Java server implementation and communication protocol.

Special thanks to **David Schmidt and the ADTPro contributors**
for their work developing and maintaining Apple Disk Transfer ProDOS.

ADTPro is licensed under the GNU General Public License.

Original project: https://github.com/ADTPro/adtpro

AppleBridge is an independent project and is not officially
affiliated with or endorsed by the ADTPro development team.

Copyright and license notices belonging to original ADTPro
contributors remain applicable to any portions of their code
incorporated or adapted in AppleBridge.
