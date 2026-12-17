> **Historical document retained for context. CURRENT instructions for the source-based 2.1.0 build: `START-HERE-SOURCE-ENCODER.md`. Earlier claims about Wide GET being disabled are superseded.**

---

# START HERE — AppleBridge ADTPro-Wide block-zero NAK investigation

**Status (December 16, 2026): BLOCK ZERO NOT FIXED.** This release is a safe development and diagnostics update, **not** an ADTPro 2.1.0-compatible disk-data encoder. The saved 34-byte Apple IIe capture verifies two receive-side frames, but no authoritative 2.1.0 AS packet/RLE implementation or known-good outbound AS trace was available. The original speculative AS encoder caused repeated NAKs and is now **disabled for live use**. This ZIP cannot prove an ACK for block 0 or delivery of 280 blocks, and it does not include APPLETERM.DSK.

## What the evidence actually establishes

- Official Wide documentation: https://www.adtpro.com/protocol.html — describes AZ SIZE, AG GET, AK (status plus 16-bit starting block), AS page-aligned RLE data and AY summary; it does **not** prescribe the AS payload byte grammar or detailed compression algorithm. The public document calls AS data RLE but does not show its internal field layout. The version-1 document (https://www.adtpro.com/protocolv1.html) is **not** a substitute for Wide packets.
- The exact included `fixtures/apple2e-request-2026-12-16.bin` is 34 bytes. After four loose `15 00 00 15` bytes, the apparent framed RX packets parse as `c1 0f 00 c4 0a` + 15-byte payload + `b4`, and `c1 03 00 cb 09 15 00 00 15`. Both XOR checks match. The latter is nominal AK with `15 00 00`, meaning NAK/start block 0. The former nominal AD includes a filename, which **does not agree** with the public directory flow. It is not enough to assert send-side compatibility.
- The original `wide_mode._candidate_data_payload()` invents a 2-byte block prefix and a `0x90,value,count` RLE convention. Local tests only prove consistency with that same invented format, not Apple IIe interoperability. No 2.1.0 AS source comparison was successfully completed in this environment. Upstream project: https://github.com/ADTPro/adtpro.
- This update disables `--experimental-wide-get` before opening any port, and `wide_mode.run_wide()` rejects direct activation. `relay_connection` now handles short serial writes without truncating data. Production `terminal_mode.py` is preserved unchanged.

## Copy from CachyOS to the Raspberry Pi Zero W

Save `AppleBridge-ADTPro-Wide-safe-debug.zip` in `~/Downloads` on CachyOS, then:

```bash
scp ~/Downloads/AppleBridge-ADTPro-Wide-safe-debug.zip vcx312@192.168.1.28:/home/vcx312/
ssh vcx312@192.168.1.28
mkdir -p ~/AppleBridge-dev
if test -d ~/AppleBridge-dev/AppleBridge-ADTPro-Wide; then
    cp -a ~/AppleBridge-dev/AppleBridge-ADTPro-Wide ~/AppleBridge-dev/AppleBridge-ADTPro-Wide.backup-before-safe-debug
fi
unzip -o ~/AppleBridge-ADTPro-Wide-safe-debug.zip -d ~/AppleBridge-dev
cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
```

Do **not** unpack over `/home/vcx312/applebridge.py` or alter `applebridge.service`. Installing this ZIP requires no production service stop; the source is isolated under `~/AppleBridge-dev`.

## Test safely, with the production terminal still running

```bash
python3 -m py_compile applebridge.py wide_mode.py wide_framing.py serial_relay.py
python3 -m unittest discover -s tests -v
python3 applebridge.py --mode adtpro --decode-capture fixtures/apple2e-request-2026-12-16.bin --log-level INFO
python3 applebridge.py --mode adtpro --experimental-wide-get --port /dev/ttyUSB0
```

The last command must exit immediately with `Live Wide GET DISABLED`, and must not open the serial device. The unit tests are **offline simulations** only. They are not a device/Apple IIe validation.

## How to finish the actual transfer using official ADTPro instead

The safe supported path is to run the official ADTPro 2.1.0 host software on a desktop machine with a **direct serial connection** to the Apple IIe (or the official project's explicitly documented supported transport). This avoids relying on the invented Python AS encoder. The original Super Serial Card slot 2 / 19200 baud settings are user-reported, not verified from this ZIP. Match client and host settings, select a spare scratch floppy, provide `APPLETERM.DSK` to the official host's configured disk-image directory, and verify it is exactly 143360 bytes (= 280 × 512) before receiving. Physical wiring and a compatible host transport remain required. Do not write to your ADTPro boot floppy.

A transparent byte-preserving `--mode relay` is included for development and has a synthetic loopback test. **Do not assume the official ADTPro host's TCP mode speaks raw serial bytes**: it may use a different framing/connection model. Validate the host transport with a known-good reference first; direct desktop serial avoids that ambiguity. No working end-to-end Pi relay to official ADTPro 2.1.0 was demonstrated here.

If you do separately validate a compatible raw-TCP ADTPro connection through an SSH tunnel, the Pi-side *development only* command is:

```bash
sudo systemctl stop applebridge.service
sudo fuser -v /dev/ttyUSB0          # MUST show no process using serial
cd ~/AppleBridge-dev/AppleBridge-ADTPro-Wide
python3 applebridge.py --mode relay --port /dev/ttyUSB0 --baud 19200 \
  --listen 127.0.0.1 --tcp-port 5000 --allow-host 127.0.0.1 --log-level INFO
```

This accepts only the loopback connection on the Pi and must be coupled with an SSH tunnel from CachyOS (`ssh -N -L 5000:127.0.0.1:5000 vcx312@192.168.1.28`). A tunnel alone does not make an incompatible ADTPro TCP transport compatible. Do not operate production terminal and development relay concurrently. Stop with Ctrl+C and **always restore production** on the Pi:

```bash
sudo systemctl start applebridge.service
systemctl is-active applebridge.service   # expected: active
```

## Acceptance criteria that remain open

1. Obtain the exact **ADTPro 2.1.0 source/tag** for the server's AS serializer and the Apple II client's decoder; establish AS payload fields, RLE grammar (including edge cases), checksum inputs/boundaries, block numbering/chunk sizes and summary handling in independent test vectors.
2. Validate the outbound bytes against a known-good official 2.1.0 host trace, not just a round-trip using the same guessed encoder.
3. Observe the real Apple IIe ACK block 0 and sequential coverage through block 279/280 as applicable, with no repeated NAK failures; verify the final summary and compare/boot the resulting scratch floppy.

**None of these three acceptance criteria is claimed as complete.** This package deliberately stops at the evidence boundary rather than calling synthetic test success a live transfer fix.
