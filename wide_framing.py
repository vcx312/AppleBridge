"""Evidence-backed ADTPro-Wide *incoming* frame decoder.

The frame layout below is supported by two captured Apple IIe packets dated
2026-12-16. It has NOT been checked against the upstream Java source and is
not sufficient to implement outbound transfer packets or floppy writes.

Observed: C1 | payload length uint16 LE | high-bit command | XOR(header 4B)
          | payload | XOR(payload) for nonempty payloads. Upstream
          sendHome()/pullPayloadWide() omit payload XOR when length is zero.

This parser rejects corrupt packets, bounds buffer use, resynchronizes after
noise, and does not map packet contents to undocumented server responses.
"""
from dataclasses import dataclass
import logging

LOG = logging.getLogger(__name__)
PREFIX = 0xC1
MAX_PAYLOAD = 4096  # defensive receive-only limit; not full protocol maximum
HEADER_SIZE = 5
TRAILER_SIZE = 1
MAX_BUFFER = MAX_PAYLOAD + HEADER_SIZE + TRAILER_SIZE


def xor(data):
    result = 0
    for byte in data:
        result ^= byte
    return result


@dataclass(frozen=True)
class Frame:
    opcode: int
    payload: bytes

    @property
    def command(self):
        value = self.opcode & 0x7f
        return chr(value) if 65 <= value <= 90 and self.opcode & 0x80 else None


def encode_observed_for_test(opcode, payload):
    """Create synthetic *test vectors* only; never call this in serial code."""
    if not 0 <= opcode <= 255 or len(payload) > MAX_PAYLOAD:
        raise ValueError('invalid synthetic frame')
    header = bytes((PREFIX,)) + len(payload).to_bytes(2, 'little') + bytes((opcode,))
    return header + bytes((xor(header),)) + (payload + bytes((xor(payload),)) if payload else b'')


class FrameDecoder:
    """Streaming, bounded parser; no I/O and no packet-response side effects.

    Drop malformed headers/frames a byte at a time. Do not interpret a partial
    frame as complete; caller must explicitly abandon stale partial input.
    """
    def __init__(self, max_payload=MAX_PAYLOAD):
        if not 1 <= max_payload <= MAX_PAYLOAD:
            raise ValueError('invalid max_payload')
        self.maximum = max_payload
        self.buffer = bytearray()
        self.rejected = 0
        self.noise = 0

    def feed(self, data):
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError('expected bytes')
        # Process bounded chunks to avoid retaining untrusted large inputs.
        frames = []
        for start in range(0, len(data), 512):
            self.buffer.extend(data[start:start+512])
            frames.extend(self._drain())
        return frames

    def _drain(self):
        result = []
        while self.buffer:
            pos = self.buffer.find(PREFIX)
            if pos == -1:
                self.noise += len(self.buffer)
                self.buffer.clear()
                break
            if pos:
                self.noise += pos
                del self.buffer[:pos]
            if len(self.buffer) < HEADER_SIZE:
                break
            length = int.from_bytes(self.buffer[1:3], 'little')
            if length > self.maximum or xor(self.buffer[:HEADER_SIZE]) != 0:
                self.rejected += 1
                del self.buffer[0]
                continue
            # ADTPro pullPayloadWide() only reads a check byte when length > 0.
            # A zero-length AX home frame is therefore 5 bytes, not 6.
            end = HEADER_SIZE + length + (TRAILER_SIZE if length else 0)
            if len(self.buffer) < end:
                break
            if length and xor(self.buffer[HEADER_SIZE:end]) != 0:
                self.rejected += 1
                del self.buffer[0]
                continue
            result.append(Frame(self.buffer[3], bytes(self.buffer[HEADER_SIZE:end-1]) if length else b''))
            del self.buffer[:end]
        assert len(self.buffer) <= MAX_BUFFER
        return result

    def abandon_partial(self):
        """Called after a timeout between packets or at end of capture."""
        incomplete = bytes(self.buffer)
        self.buffer.clear()
        return incomplete


def describe(frame):
    """Label only observed bytes and public command names, not success."""
    cmd = frame.command
    labels = {'C': 'change directory', 'D': 'nominal directory', 'Z': 'size',
              'G': 'get', 'K': 'acknowledgement', 'S': 'image data',
              'Y': 'summary', 'X': 'home'}
    label = labels.get(cmd, 'unknown')
    info = f'opcode=0x{frame.opcode:02x} A{cmd or "?"} ({label}); payload={len(frame.payload)} bytes'
    if cmd == 'D' and frame.payload:
        info += '; unexpected nonempty payload for published directory flow'
    if cmd == 'K' and len(frame.payload) == 3:
        status, lo, hi = frame.payload
        meaning = {0x06: 'ACK', 0x15: 'NAK', 0x18: 'CAN'}.get(status, 'unknown')
        info += f'; status=0x{status:02x} ({meaning}), starting block={lo | hi << 8}'
    # A name is an observation: not proof that the command succeeded.
    high = bytes(b & 0x7f for b in frame.payload.split(b'\0', 1)[0])
    if len(high) <= 255 and high and all(32 <= b <= 126 for b in high) and b'.' in high:
        info += '; candidate name=' + high.decode('ascii')
    return info
