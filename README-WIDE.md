> **Historical document retained for context. CURRENT instructions for the source-based 2.1.0 build: `START-HERE-SOURCE-ENCODER.md`. Earlier claims about Wide GET being disabled are superseded.**

---

# Historical development notes — NOT the current install/transfer procedure

**READ `START-HERE.md` FIRST.** Live Wide GET is now DISABLED because the guessed AS encoding repeatedly failed block 0 against the real client. Historical commands below that enable `--experimental-wide-get` no longer work. Do not follow their transfer instructions.

---

# Superseded historical notes

**Start with `START-HERE.md` for this ZIP; these notes are from an older build.**

# CURRENT DEVELOPMENT UPDATE

**See `README-2026-12-16-framing-update.md` first.** This is older historical documentation. Live Wide GET is blocked.

# AppleBridge ADTPro-Wide: raw-capture investigation build (December 16, 2026)

**This is a diagnostics update, not a working ADTPro disk-image server.**
It preserves the previous AppleBridge development modes and their synthetic tests, adds a passive serial capture/inspection mode and a regression fixture from Eric's *actual* Apple IIe traffic, and blocks the disproven `--experimental-wide-get` hardware transfer. It **never attempts a disk transfer** in capture mode. The original production service is not modified by unpacking this ZIP.

## What we changed

- Added `wide_inspect.py`: read-only, no serial writes; stores incoming bytes unchanged, presents grouped hexadecimal bytes, identifies high-bit ASCII filenames, and flags *candidate* frames with length/XOR checks (observations, not verified protocol).
- Added `fixtures/apple2e-request-2026-12-16.hex` and `tests/test_wide_inspect.py`, testing the full 34-byte capture including the four leading `15 00 00 15` bytes.
- The capture has candidate frame starts at offsets 4 and 25 (zero-based, from the **whole** capture). The first suggests a little-endian payload length `0x000f` (15), two unidentified header bytes `c4 0a`, the manually entered name `APPLETERM.DSK` with the high bit set, two NULs, and one possible XOR check byte `b4`. The second suggests length 3, unidentified `cb 09` header, payload `15 00 00`, and possible check byte `15`. Both XOR checks match the proposed boundaries; this does **not** establish a command mapping, packet envelope definition, full checksum scheme, or server response behavior.
- The previous decoder incorrectly treated byte `0x0f` as a high-bit opcode. No claim of a verified replacement parser: the complete actual ADTPro-Wide wire protocol and outgoing transfer encoder are still to be established from upstream implementation/reference traffic.
- Disabled live `--experimental-wide-get` so that unknown framing/RLE/CRC cannot write bad data onto the Apple. The original candidate codec and synthetic 25 tests are retained in `wide_mode.py` solely for historical comparison. The new capture tests make a total of 29.
- `applebridge.py` is still the launcher, and default mode is still the original 1200-baud terminal. `terminal_mode.py` preserves the behavior of Eric's uploaded `applebridge.py`; an exact copy is included as `original-applebridge.py.reference`.

## Step by step: install on the Pi, **without modifying production AppleBridge**

1. On CachyOS, save the new ZIP into `~/Downloads`, then copy it to the Pi:

   ```sh
   scp ~/Downloads/AppleBridge-ADTPro-Wide-capture-fix.zip vcx312@192.168.1.28:/home/vcx312/
   ssh vcx312@192.168.1.28
   ```

2. From this **SSH connection** (not the Apple IIe terminal), back up the previous development directory. These commands assume your known project location:

   ```sh
   mkdir -p ~/AppleBridge-dev
   cp -a ~/AppleBridge-dev/AppleBridge-ADTPro-Wide \
     ~/AppleBridge-dev/AppleBridge-ADTPro-Wide.before-capture-fix
   ```

   If the previous development directory no longer exists, skip only the `cp -a` command.

3. Extract the ZIP over **the development directory only**:

   ```sh
   unzip -o ~/AppleBridge-ADTPro-Wide-capture-fix.zip -d ~/AppleBridge-dev
   cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
   ```

4. Check syntax, test, and options **before stopping production**:

   ```sh
   python3 -m py_compile applebridge.py wide_inspect.py
   python3 -m unittest discover -s tests -v
   python3 applebridge.py --help
   ```

   On the packaging environment, `Ran 29 tests ... OK`. The Pi is untested for this exact build. PySerial is required for hardware; check using `python3 -c 'import serial; print(serial.__version__)'`, and if missing, install `python3-serial` from your distro's package manager.

5. When ready to collect bytes from the Apple, stop the production serial service **temporarily**. Only one program may own `/dev/ttyUSB0`:

   ```sh
   sudo systemctl stop applebridge.service
   sudo fuser -v /dev/ttyUSB0
   ```

   If `fuser` lists another process, find out what it is before proceeding. Do not run the original AppleBridge and this test simultaneously.

6. Start the new **passive** capture from SSH. Use a unique filename; captures are created exclusively and are never overwritten:

   ```sh
   cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
   python3 applebridge.py --mode adtpro --wide-inspect \
     --port /dev/ttyUSB0 --baud 19200 \
     --capture-seconds 60 \
     --capture-file ~/adtpro-capture-01.bin \
     --log-level DEBUG
   ```

7. Within 60 seconds, on the Apple IIe: check that its ADTPro client is using serial at 19200 baud, and cause **one** request for the same filename (or a directory request). It will probably **time out**: this mode does not reply at all. That is expected. Do **not** initiate a floppy write and do not interpret the displayed filename as evidence a transfer worked.

8. Check the output and preserved raw data on the Pi:

   ```sh
   ls -l ~/adtpro-capture-01.bin
   xxd -g1 ~/adtpro-capture-01.bin | head -40
   ```

   To run a second capture, use `~/adtpro-capture-02.bin` rather than trying to overwrite capture 01. Compare the grouping/length/XOR observations with the fixture; unknown header values remain unknown until compared with upstream ADTPro source or a known-good server trace.

9. **Restore production terminal access** as soon as collection completes (or press Ctrl+C to stop the capture early):

   ```sh
   sudo systemctl start applebridge.service
   systemctl is-active applebridge.service
   ```

   Expected status: `active`. The serial port is then back under the original service.

## Known limitations and next engineering boundary

- This code **does not** implement a verified ADTPro-Wide disk writer / server. It cannot presently receive an image on the Apple IIe; there is no safe command to do so in this ZIP.
- The XOR-matching envelopes are a working hypothesis from one human-supplied capture, not a verified specification. Captured bytes were split across console lines, so those display line breaks are **not** proven packet boundaries.
- The captured name was typed by the Apple IIe operator. It is not evidence of a successful response or filename discovery by AppleBridge.
- Before enabling any disk-data replies, compare upstream ADTPro client/server code or known-good bidirectional captures for actual header, command, response, RLE and CRC fields; then add verified interoperability tests. Public docs [Wide](https://www.adtpro.com/protocol.html) and [v1](https://www.adtpro.com/protocolv1.html) describe command flow but do not fully specify these bytes. Official project source: https://github.com/ADTPro/adtpro.
- Real hardware was not accessible to the packaging environment. The included unit tests operate on simulated serial devices and stored bytes, not a physical floppy.
