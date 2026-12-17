> **Historical document retained for context. CURRENT instructions for the source-based 2.1.0 build: `START-HERE-SOURCE-ENCODER.md`. Earlier claims about Wide GET being disabled are superseded.**

---

# Historical development notes — NOT the current install/transfer procedure

**READ `START-HERE.md` FIRST.** Live Wide GET is now DISABLED because the guessed AS encoding repeatedly failed block 0 against the real client. Historical commands below that enable `--experimental-wide-get` no longer work. Do not follow their transfer instructions.

---

# Superseded historical notes

**Start with `START-HERE.md` for this ZIP; these notes are from an older build.**

# CURRENT DEVELOPMENT UPDATE

**See `README-2026-12-16-framing-update.md` first.** This is older historical documentation. Live Wide GET is blocked.

# IMPORTANT: December 16, 2026 capture-fix update

**Use `README-WIDE.md` for instructions for this ZIP.** The prior README below documents the historical experimental build; the `--experimental-wide-get` action is now explicitly BLOCKED due to an incompatible observed packet format. Use `--wide-inspect` to capture traffic passively. No verified floppy image transfer is implemented. Do not overwrite the production AppleBridge service.

---

## AppleBridge: preserved terminal + ADTPro protocol prototype

This is an incremental **development build**. It offers an immediately testable transport for **official ADTPro** via a desktop relay, and an experimental protocol prototype (not a verified ADTPro 2.1.0 disk-writing server on the Pi). The uploaded original applebridge.py has been preserved in terminal_mode.py with its same serial defaults, PTY size, bash launch, high-bit stripping, CR conversion, and paced output. The new applebridge.py chooses one mode at process start. No software attempts to share /dev/ttyUSB0 concurrently. Do not replace your working service until you've tested this build.

### Hardware requirements
- Pi Zero W with Python 3, a USB serial adapter at /dev/ttyUSB0 and permission to access it (dialout group).
- Existing Apple IIe Super Serial Card in slot 2 with a properly wired serial cable.
- The Apple-side ADTPro client is installed; the client baud setting must match host baud (default **19200 in ADTPro mode**). AppleBridge terminal remains **1200**, 8N1 by default.
- Python dependency only: python3 -m pip install -r requirements.txt (or OS package python3-serial). **No JVM**.

### Install alongside a working service
mkdir -p ~/applebridge-test ~/adtpro-disks
# Copy the extracted folder's .py files into ~/applebridge-test/
cd ~/applebridge-test
python3 applebridge.py --help
# Keep original service running until ready to try a mode switch.
sudo systemctl stop applebridge.service
# See below for test commands. After test, Ctrl+C then:
sudo systemctl start applebridge.service
Do not run the original service and the test simultaneously: only one process may hold the serial port.

#### Terminal mode (original default)
python3 applebridge.py
# identical to: python3 applebridge.py --mode terminal --port /dev/ttyUSB0 --baud 1200

#### ADTPro prototype mode (control commands only by default)
cp ~/APPLETERM.DSK ~/adtpro-disks/APPLETERM.DSK
python3 applebridge.py --mode adtpro --port /dev/ttyUSB0 --baud 19200 --disks ~/adtpro-disks
The server currently implements **legacy ADTPro v1** ping (Y), file size (Z), directory (D), CD (C), and a guarded **experimental** G (image receive from server to Apple). It deliberately **does not implement ADTPro-Wide**, which the 2.1.0 client may use. The public v1 flow docs give packet fields but not the exact RLE grammar or CRC variant. Experimental encoder/CRC in adtpro_mode.py are _candidates_, **not a verified interoperability implementation**. Disk writes are therefore blocked by default: G replies 'not found/disabled' rather than sending possibly invalid bytes. Uploads, DOS-ADT and other commands remain unsupported. The prototype does not yet solve the user's intended end-to-end floppy-writing use case.
Developers evaluating v1 against a known-good server and a scratch disk only:python3 applebridge.py --mode adtpro --baud 19200 --disks ~/adtpro-disks --experimental-v1-get --log-level DEBUG
Never use that switch on a valuable floppy. Do not consider a local simulated unit test proof of communication with a real ADTPro 2.1.0 client. Official ADTPro is still required for reliable writing until wire framing/RLE/CRC are verified with reference captures or upstream code.

#### ADTPro relay mode (route official ADTPro on CachyOS through the Pi)

Unlike the protocol prototype, this mode does **not parse or modify any bytes**; the real ADTPro Java server on CachyOS handles the entire protocol. It is the mode to use for actual floppy writing once your CachyOS ADTPro is able to open its local serial PTY. This solves the Pi ARMv6/JSSC crash by keeping Java off the Pi; it does **not** solve the separate ADTPro 2.1.0 JSSC serial-port dropdown limitation, which may require a local tty0tty virtual serial pair or a supported serial device.
Pi, over SSH, after stopping the working service:sudo systemctl stop applebridge.service
cd ~/applebridge-test
python3 applebridge.py --mode relay --port /dev/ttyUSB0 --baud 19200 --listen 127.0.0.1 --tcp-port 5000 --allow-host 127.0.0.1
CachyOS, in a separate shell: create an authenticated SSH forward and local pseudo-terminal. Never expose the relay port to the internet.ssh -N -L 5000:127.0.0.1:5000 vcx312@192.168.1.28
# In ANOTHER CachyOS shell:
socat -d -d PTY,link=/tmp/apple-adtpro,rawer,echo=0 TCP:127.0.0.1:5000
In ADTPro on CachyOS, open the local serial device provided by socat **if** JSSC recognizes it, at **19200**, with the Apple IIe client also at 19200. A PTY that appears in the filesystem is **not guaranteed** to appear in the ADTPro 2.1.0 port dropdown (you encountered that already). If it does not appear, the blocker remains on the desktop ADTPro/JSSC side rather than the Pi. Once connected, select APPLETERM.DSK from the client and write to a scratch floppy. Stop the Pi relay with Ctrl+C and restore sudo systemctl start applebridge.service afterwards.

#### Other details
- Directory root is read-only, no absolute paths, no parent traversal or outside symlinks are served.
- Files are restricted to .dsk, .do, .po with a length that's a positive multiple of 512 bytes and within legacy block count limits. This is a length check, **not** image validation or a format conversion. No .2mg headers or .nib images.
- It does not auto-detect mode from high-bit ASCII. Select mode manually and restart to switch.
- Long timeouts and occasional warnings may occur if the Apple client uses ADTPro-Wide; don't assume a baud or cable failure from those alone. The prototype stops on framing errors rather than continuing on an unsynchronized stream.

### Verification
python3 -m unittest discover -s tests -v
Tests cover mode defaults, read-only root/path security, v1 size/ping/CD/directory control responses, get-reject safety, synthetic half-block flow, preservation of the terminal-mode interface, and binary-transparent relay transport via PTY and TCP sockets. They **do not** simulate the actual Apple II client or certify end-to-end floppy writing.

### Protocol references
- [https://adtpro.com/protocolv1.html](https://adtpro.com/protocolv1.html) (legacy v1 commands and ACK/NAK flow)
- [https://adtpro.com/protocol.html](https://adtpro.com/protocol.html) (ADTPro-Wide, used by new clients)
- [https://adtpro.com/configserial.html](https://adtpro.com/configserial.html) (baud/client serial configuration)
- [https://github.com/ADTPro/adtpro](https://github.com/ADTPro/adtpro) (upstream implementation for verification)


## Wide development update

See [README-WIDE.md](README-WIDE.md) for the opt-in Wide candidate, synthetic tests, and critical interoperability limitations. The original default terminal and legacy v1 behaviors are retained.
