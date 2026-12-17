# AppleBridge ADTPro 2.1.0 Wide source encoder — DEVELOPMENT build

**Status: source-matched encoder; real Apple IIe/floppy transfer NOT YET hardware-verified.** This release supersedes the old `START-HERE.md`, `README-WIDE.md` and historical capture/framing notes. All installation/test steps for this ZIP are here; old documents are retained solely for history. The live opt-in is now enabled; DO NOT test on your ADTPro boot disk or any disk containing valuable data.

## What changed

- `wide_codec.py`: exact `CommsThread.sendPacketWide()` AS payload envelope, decoded-length bytes, 256-byte-page delta/RLE (zero delta followed by ending byte index; a full-page ending index is 0), continuous `prev` byte, 16-bit CRC-CCITT/XMODEM polynomial `0x1021`, initial 0, little-endian CRC trailer. No ordinary RLE `0x90` marker; no XOR payload trailer for AS.
- `wide_mode.py`: GET (`AG`) accepts the last byte **after** the NUL-terminated filename as a requested blocks-per-packet count, sends `0x00` status then waits for initial AK ACK/block 0. Each AS carries start block LE, compressed data and CRC. After client AK ACK for the next block, it advances; on NAK or wrong block it resends the identical AS, up to a bounded retry limit. Never crosses any 40-block boundary, never reads past image end. Returns after final AK, then handles AY error-count summary as a separate command. Reads are bounded after the first command byte but idle waits do not expire. No uploads or host disk writes.
- `wide_framing.py`: zero-length AX frames are exactly five bytes (no payload XOR). For normal incoming AZ/AG/AK/AY/CD, XOR framing is retained. Directory request `AD` with `filespec + NUL + page` now responds with an AS 1KiB screen and waits for AK; directory formatting is conservative and is not yet bitwise-matched to Java's UI.
- `applebridge.py`: Wide transfer runs **only** with `--mode adtpro --experimental-wide-get`; default production-like terminal mode remains unchanged. `terminal_mode.py` and `original-applebridge.py.reference` are unmodified from the supplied development baseline.
- `tests/test_wide_source.py`: byte-level AS encoder/decoder validation, 25 independent Java encoder vectors, 140KiB transfer simulation, 40-block boundaries, last partial packet, NAK/retry/CAN/malformed requests. `tests/reference/ADTProWideOracle.java` is an independent Java extraction of the supplied 2.1.0 core; regenerate vectors with a JDK if desired.

References: user's `ADTPro-Protocol-Source.txt`, `CommsThread.java`: `sendDiskWide()` near lines 1702–1866; `sendPacketWide()` near 2174–2307; `receivePacketWide()` near 3428–3585; `doCrc()` near 3745–3769; Wide packet spec near 5070–5609. This source file is not bundled in the ZIP; keep the supplied original independently.

## A. Transfer ZIP from CachyOS to Pi Zero W without affecting production

Save `AppleBridge-ADTPro-Wide-source-encoder-dev.zip` to `~/Downloads` on CachyOS:

```bash
scp ~/Downloads/AppleBridge-ADTPro-Wide-source-encoder-dev.zip vcx312@192.168.1.28:/home/vcx312/
ssh vcx312@192.168.1.28
mkdir -p ~/AppleBridge-dev
if test -d ~/AppleBridge-dev/AppleBridge-ADTPro-Wide; then
  cp -a ~/AppleBridge-dev/AppleBridge-ADTPro-Wide ~/AppleBridge-dev/AppleBridge-ADTPro-Wide.before-source-encoder
fi
unzip -o ~/AppleBridge-ADTPro-Wide-source-encoder-dev.zip -d ~/AppleBridge-dev
cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
```

Do **not** extract into `/home/vcx312/` replacing the production `applebridge.py` and do **not** edit/replace `applebridge.service`. The ZIP contains development files only. Production remains on its existing service until a deliberate hardware test.

## B. Verify offline first (no serial port access)

```bash
cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
python3 -m py_compile applebridge.py wide_mode.py wide_codec.py wide_framing.py
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 applebridge.py --help
python3 applebridge.py --mode adtpro --decode-capture fixtures/apple2e-request-2026-12-16.bin
```

Build-time result in the packaging environment: `Ran 46 tests ... OK` (offline only). The `tests/reference/java_vectors.json` fixture checks Java-source packet hashes without needing a JVM on the Pi. No APPLETERM.DSK is shipped. The tests make their own synthetic disk images in temporary locations.

## C. Prepare scratch test and transfer (exclusive serial access)

1. On the Pi, copy the actual disk image into a **development-only** read-only image directory (adjust the source path to the location of your own image):

```bash
mkdir -p ~/adtpro-disks
cp ~/APPLETERM.DSK ~/adtpro-disks/APPLETERM.DSK
stat -c '%n: %s bytes' ~/adtpro-disks/APPLETERM.DSK
sha256sum ~/adtpro-disks/APPLETERM.DSK
```

Expected 140KiB `.dsk`: `143360 bytes = 280 blocks × 512`. The code only accepts `.dsk`, `.do`, `.po` and serves files inside the configured directory; it does not perform disk-order conversion.

2. On the **Apple IIe**: insert a disposable, previously backed-up, writable scratch floppy in the destination drive (NOT the ADTPro boot disk). Connect the Super Serial Card/USB serial hardware as previously configured. Set the ADTPro client to **serial 19200 baud, 8N1** (if the client permits), matching the Pi.

3. From a second SSH session on Pi, stop the production serial owner for the test only and check that the port is free:

```bash
sudo systemctl stop applebridge.service
sudo fuser -v /dev/ttyUSB0
```

If `fuser` shows a process, **do not launch the development server** until the conflicting serial owner is identified and stopped. Serial port ownership cannot be shared. Do not disable the production service permanently.

4. Start the new experimental server in the SSH shell (not in the Apple IIe terminal session):

```bash
cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
python3 -c 'import serial; print(serial.__version__)'
python3 applebridge.py --mode adtpro --experimental-wide-get \
  --port /dev/ttyUSB0 --baud 19200 --disks ~/adtpro-disks --log-level DEBUG \
  2>&1 | tee ~/adtpro-source-encoder-hardware-test.log
```

If the import fails, install PySerial in an appropriate virtual environment with `python3 -m pip install -r requirements.txt` or install your distro's `python3-serial`. This opt-in opens `/dev/ttyUSB0` and sends real disk-data frames; it is **not** a passive test.

5. On the Apple IIe, use the ADTPro 2.1.0 client's **Receive/Get** operation to select `APPLETERM.DSK`, target the scratch disk, and observe the disk operation. Expected server sequence for a client requesting 2 blocks per packet: `GET ... 280 blocks ... BAOCNT=2`; then first AS 0–1, ACK block 2, AS 2–3, ... AS 278–279, final ACK block **280**, then `AY ... 0 errors` if successful. Packet sizes/boundaries differ when the client asks for other BAOCNT values.

6. Do not treat a simulated ACK as proof of a real write. Confirm on real hardware: first ACK after block 0 (rather than repeated `NAK`), progress past the 40/80/120/160/200/240 boundaries, final ACK 280, AY zero errors, and a readable/bootable **scratch disk**. If the source contains known data, compare using a supported image-readback path before marking it verified. If a NAK loop, timeout or cancel occurs, stop the test without retrying on a valuable disk and retain the captured debug log for diagnosis.

7. Stop the development server with Ctrl+C, and always restore production service on Pi:

```bash
sudo systemctl start applebridge.service
systemctl is-active applebridge.service
```

Expected `active` means production terminal mode has been restored. If not active, inspect `sudo journalctl -u applebridge.service -n 60 --no-pager` before concluding restoration worked.

## Limitations / risk boundary

- This package **has not** been run against Eric's actual Apple IIe, cable, serial port or physical floppy. `46 tests OK` does not establish a successful hardware receive or readable disk. The Java oracle is an independent adaptation of the supplied source's encoder, **not** a captured upstream application binary trace.
- `AD` directory response layout is approximated; packet codec is source-matched, but directory screen formatting and indexed-directory filename shortcuts are not fully reproduced. For an initial hardware test, request `APPLETERM.DSK` by exact name and do not rely on interactive directory browsing.
- Only image GET/SIZE, limited directory/CD, ACK/Summary/Home are supported in Wide mode. Write-to-host, nibble, and batch commands are unsupported. The plain `--mode adtpro` branch remains the old v1 prototype; it is not interchangeable with `--experimental-wide-get`.
- Hardware validation is an explicit acceptance gate. **Until verified, call this a development encoder, not a production-safe/working ADTPro replacement.**
