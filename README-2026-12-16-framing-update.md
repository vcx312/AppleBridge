> **Historical document retained for context. CURRENT instructions for the source-based 2.1.0 build: `START-HERE-SOURCE-ENCODER.md`. Earlier claims about Wide GET being disabled are superseded.**

---

# Historical development notes — NOT the current install/transfer procedure

**READ `START-HERE.md` FIRST.** Live Wide GET is now DISABLED because the guessed AS encoding repeatedly failed block 0 against the real client. Historical commands below that enable `--experimental-wide-get` no longer work. Do not follow their transfer instructions.

---

# Superseded historical notes

**Start with `START-HERE.md` for this ZIP; these notes are from an older build.**

# AppleBridge ADTPro-Wide captured-framing update (2026-12-16)

**This is a development/diagnostics ZIP, not a working ADTPro floppy-image transfer server.** The original 1200-baud terminal mode remains the default. The production installation at `/home/vcx312/applebridge.py` and systemd service are untouched by this ZIP. `applebridge.py` is still the development launcher; `wide_framing.py` is a supporting receive-only decoder, not an application to run separately.

## What changed

Compared with the December 16 capture-fix ZIP:

- `wide_framing.py`: bounded, incremental parser for the **observed receive-side frame**: `C1` + two-byte little-endian payload length + one-byte high-bit opcode + XOR of the preceding four header bytes + payload + XOR of payload. Both captured frames obey the header and payload XOR checks; packet lengths and data bytes are preserved. Resynchronization drops corrupt candidate frames, can abandon stale incomplete packets, and never writes to serial.
- The exact two user-supplied packets decode to `C4` (`AD` in the published opcode list) containing the **manually typed** `APPLETERM.DSK` bytes, and `CB` (`AK`) carrying `15 00 00` (NAK, block zero). **Important conflict:** The public ADTPro-Wide directory flow does not describe a filename-bearing `AD` packet. Therefore the opcode labels are provisional and **must not** drive live responses; the frame observations alone do not establish their meaning.
- Added offline `--decode-capture`, to inspect saved `.bin` data without opening the serial device, and integrated frame notices into existing passive `--wide-inspect`. The inspector sends **no responses**.
- Added capture-verified tests for both XOR checks, fragmented reads at every byte boundary, malformed lengths, corrupted checksums, incomplete packets, bounded memory, and the offline launch path. Older prototype tests are retained for comparison.
- Live `--experimental-wide-get` remains **blocked**, because official transmit framing, image-data encoding, CRC/RLE, directory formatting, and completion handshake have not been validated against source or a known-good server. No option in this ZIP can serve an ADTPro-Wide disk download.

The public ADTPro protocol document is at https://www.adtpro.com/protocol.html and the upstream project is at https://github.com/ADTPro/adtpro. The docs describe the high-level flow but do not provide sufficient byte-level details for interoperability. Upstream source could not be retrieved in this packaging environment; there has been **no hardware test**. Do not write a physical floppy using the old candidate codec.

## Install, test and capture, step by step

**1.** Download `AppleBridge-ADTPro-Wide-framing-update.zip` to `~/Downloads` on your CachyOS workstation. Transfer it and SSH into your Pi:

```sh
scp ~/Downloads/AppleBridge-ADTPro-Wide-framing-update.zip vcx312@192.168.1.28:/home/vcx312/
ssh vcx312@192.168.1.28
```

**2.** Back up only the development project. Do not overwrite `/home/vcx312/applebridge.py`:

```sh
mkdir -p ~/AppleBridge-dev
cp -a ~/AppleBridge-dev/AppleBridge-ADTPro-Wide \
  ~/AppleBridge-dev/AppleBridge-ADTPro-Wide.before-framing-update
unzip -o ~/AppleBridge-ADTPro-Wide-framing-update.zip -d ~/AppleBridge-dev
cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
```

**3.** Check syntax and run all tests without using the serial port:

```sh
python3 -m py_compile applebridge.py wide_framing.py wide_inspect.py
python3 -m unittest discover -s tests -v
python3 applebridge.py --help
```

The packaged tests were run against simulated I/O. The result printed on the Pi is what matters there. `python3-serial`/PySerial is required to use hardware; install it if `python3 -c 'import serial'` fails.

**4.** Examine the **existing saved capture**, without stopping production or opening `/dev/ttyUSB0`:

```sh
python3 applebridge.py --mode adtpro --decode-capture ~/adtpro-capture-01.bin --log-level DEBUG
```

Expected observations: checksum-matched `0xC4` with `APPLETERM.DSK` (nominal `AD` opcode, but payload inconsistent with the documented directory flow) and `0xCB` with `NAK`, starting block zero. If the original saved capture is missing, inspect the bundled exact 34-byte binary fixture:

```sh
python3 applebridge.py --mode adtpro \
  --decode-capture fixtures/apple2e-request-2026-12-16.bin --log-level INFO
```

**5.** Only if you want a fresh **passive** capture: use an SSH connection to the Pi, stop the production serial service temporarily, confirm the port is free, then begin listening before sending one request from the Apple IIe. No data will be transmitted back, so the ADTPro client may time out.

```sh
sudo systemctl stop applebridge.service
sudo fuser -v /dev/ttyUSB0
python3 applebridge.py --mode adtpro --wide-inspect \
  --port /dev/ttyUSB0 --baud 19200 --capture-seconds 60 \
  --capture-file ~/adtpro-capture-framing-02.bin --log-level DEBUG
```

Choose a **new** capture filename every time; the program will not overwrite an existing file. Do **not** start a Receive/disk-write operation on the Apple IIe while the server remains unverified. Stop the inspector, then restore your working AppleBridge service:

```sh
sudo systemctl start applebridge.service
systemctl is-active applebridge.service
```

Expected: `active`. The Pi deployment and actual Apple IIe transfer are **not** performed by this ZIP; they require your separate SSH/hardware access. The next work for real floppy transfers is to validate the upstream source's outbound `AS` frame encoder, RLE/CRC, client ACK/NAK semantics, and actual command payloads with bidirectional reference traces.
