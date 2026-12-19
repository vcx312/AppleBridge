"""Passive, receive-only ADTPro-Wide wire inspector.

This intentionally does NOT implement an ADTPro server. It never writes to
serial, does not infer opcodes from unverified frame offsets, and does not
translate observed text into protocol success. Designed for real captures.
"""
import logging
import os
from pathlib import Path
import re
import time
from wide_framing import FrameDecoder, describe

LOG = logging.getLogger(__name__)
# Two captured packets match the following layout: C1 + LE payload length +
# high-bit command + XOR(header bytes) + payload + XOR(payload).
# This is an observed frame format, not a verified full transfer specification.
MAX_CANDIDATE_LENGTH = 4096
MAX_SEGMENT_BYTES = 8192
MAX_CAPTURE_BYTES = 8 * 1024 * 1024
CHUNK_BYTES = 4096


def _printable_name(raw):
    """Find Apple high-bit ASCII filenames, not necessarily a protocol field."""
    candidates = []
    for match in re.finditer(rb'[\xa0-\xfe]{1,100}', raw):
        word = bytes(c & 0x7f for c in match.group())
        if b'.' not in word or not all(32 <= b <= 126 for b in word):
            continue
        try:
            name = word.decode('ascii')
        except UnicodeError:
            continue
        if any(name.upper().endswith(ext) for ext in ('.DSK', '.DO', '.PO', '.NIB', '.2MG')):
            candidates.append((match.start(), name))
    return candidates


def observed_frames(raw):
    """Return bounded, XOR-matching candidate envelopes.

    Historical tuple API for the original capture-fixture tests. The two
    bytes formerly described as unknown now match a high-bit opcode followed
    by XOR(header). Check is only a capture observation, not a source-backed
    complete protocol specification.
    """
    frames = []
    pos = 0
    while pos + 6 <= len(raw):
        if raw[pos] != 0xC1:
            pos += 1
            continue
        length = int.from_bytes(raw[pos + 1:pos + 3], 'little')
        end = pos + 5 + length
        if not 1 <= length <= MAX_CANDIDATE_LENGTH or end >= len(raw):
            pos += 1
            continue
        payload = raw[pos + 5:end]
        xor = 0
        for byte in payload:
            xor ^= byte
        if xor == raw[end]:
            frames.append((pos, length, raw[pos+3:pos+5], payload))
            pos = end + 1
        else:
            pos += 1
    return frames


def inspect_bytes(raw):
    """Generate observations only. No claim of verified framing or CRC."""
    if not isinstance(raw, bytes):
        raise TypeError('raw must be bytes')
    observations = []
    parsed = FrameDecoder()
    for frame in parsed.feed(raw):
        observations.append('checksum-matched observed frame: ' + describe(frame) +
                            '; wire semantics not upstream-verified')
    if parsed.buffer:
        observations.append(f'incomplete candidate frame: {len(parsed.buffer)} buffered bytes')
    if parsed.rejected:
        observations.append(f'rejected corrupt candidate headers/frames: {parsed.rejected}')
    for offset, name in _printable_name(raw):
        observations.append(f'candidate high-bit ASCII filename at offset {offset}: {name} '
                            '(a filename may have been entered manually)')
    for start, n, unknown, payload in observed_frames(raw):
        observations.append(f'XOR-matching candidate frame at offset {start}: '
                            f'payload length={n}, opcode=0x{unknown[0]:02x}, header XOR=0x{unknown[1]:02x}, '
                            f'payload={payload.hex(" ")}; envelope hypothesis only')
    if not observations:
        observations.append('no recognizable candidate fields in this segment')
    return observations


def decode_file(path):
    """Inspect a saved capture offline, no serial port and no writes.

    Stream through a bounded parser rather than expanding the entire binary
    into a potentially multi-megabyte log line.
    """
    path = Path(path).expanduser()
    if path.stat().st_size > MAX_CAPTURE_BYTES:
        raise ValueError('capture exceeds safety cap')
    decoder = FrameDecoder()
    frames = 0
    total = 0
    with path.open('rb') as file:
        while True:
            chunk = file.read(CHUNK_BYTES)
            if not chunk:
                break
            if total == 0:
                LOG.info('First %d capture bytes: %s', min(len(chunk), 128),
                         chunk[:128].hex(' '))
            total += len(chunk)
            for frame in decoder.feed(chunk):
                frames += 1
                LOG.info('CHECKSUM-MATCHED RX FRAME: %s; no reply sent', describe(frame))
    LOG.info('Offline capture complete: %d bytes; %d frames; %d noise bytes; '
             '%d rejected candidates; %d unfinished bytes', total, frames,
             decoder.noise, decoder.rejected, len(decoder.buffer))
    return total


def run_inspector(port, baud, output_path=None, duration=60, serial_factory=None):
    """Record exact received bytes for duration seconds; send absolutely nothing.

    Exclusive creation avoids overwriting previous evidence. Capture is bounded
    to MAX_CAPTURE_BYTES; data is flushed on clean shutdown and Ctrl+C.
    """
    if duration <= 0 or duration > 3600:
        raise ValueError('duration must be 1..3600 seconds')
    if serial_factory is None:
        import serial
        serial_factory = serial.Serial
    path = Path(output_path).expanduser() if output_path else None
    file = None
    try:
        if path is not None:
            # No truncation, no implicit parent creation, no symlink following.
            descriptor = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            file = os.fdopen(descriptor, 'wb')
        with serial_factory(port, baud, bytesize=8, parity='N', stopbits=1,
                            timeout=0.2, rtscts=False, xonxoff=False) as ser:
            LOG.warning('PASSIVE INSPECTION ONLY: no bytes will be transmitted')
            deadline = time.monotonic() + duration
            total = 0
            segment = bytearray()
            streaming_decoder = FrameDecoder()
            last_received = None
            while time.monotonic() < deadline:
                chunk = ser.read(CHUNK_BYTES)
                if chunk:
                    if total + len(chunk) > MAX_CAPTURE_BYTES:
                        raise ValueError('capture reached %d-byte safety cap' % MAX_CAPTURE_BYTES)
                    total += len(chunk)
                    segment.extend(chunk)
                    for frame in streaming_decoder.feed(chunk):
                        LOG.info('CHECKSUM-MATCHED RX FRAME: %s; no reply sent', describe(frame))
                    last_received = time.monotonic()
                    if file is not None:
                        file.write(chunk)
                    if len(segment) >= MAX_SEGMENT_BYTES:
                        report_segment(bytes(segment))
                        segment.clear()
                        last_received = None
                elif segment and last_received is not None and time.monotonic() - last_received >= .75:
                    report_segment(bytes(segment))
                    segment.clear()
                    last_received = None
                    leftover = streaming_decoder.abandon_partial()
                    if leftover:
                        LOG.warning('Abandoned stale partial frame: %d bytes', len(leftover))
            if segment:
                report_segment(bytes(segment))
            LOG.info('Capture finished: %d bytes received', total)
            return total
    except KeyboardInterrupt:
        if 'segment' in locals() and segment:
            report_segment(bytes(segment))
        LOG.info('Capture interrupted; evidence saved if a file was specified')
        return total if 'total' in locals() else 0
    finally:
        if file is not None:
            file.close()


def report_segment(chunk):
    LOG.info('RX %d bytes: %s', len(chunk), chunk.hex(' '))
    for line in inspect_bytes(chunk):
        LOG.info('OBSERVATION: %s', line)
