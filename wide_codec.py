"""ADTPro 2.1.0 Wide AS serializer, ported from CommsThread.sendPacketWide().

Reference: supplied ADTPro-Protocol-Source.txt, CommsThread.java, lines
2180-2241, receivePacketWide() lines 3428-3524, doCrc() 3745-3769.
AS is *not* an ordinary framed packet: its envelope length denotes decoded
bytes; its variable-length data has no XOR trailer; its trailer is CRC16 LE.
"""
from __future__ import annotations

BLOCK_BYTES = 512
PAGE_BYTES = 256
MAX_GROUP_BLOCKS = 40  # SendDiskWide never crosses a 40-block boundary.


def crc16(data: bytes) -> int:
    """ADTPro/XMODEM CRC: polynomial 0x1021, init 0, no reflection/xorout."""
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x1021 if crc & 0x8000 else 0)) & 0xffff
    return crc


def delta_rle(data: bytes) -> bytes:
    """Port of 2.1.0's sendPacketWide page loop, using unsigned deltas.

    Previous sample persists across the 256-byte page boundary; byteCount
    restarts at zero for each page. Zero deltas are followed by the
    page-relative *ending index*, modulo 256 (0 means end of page).
    """
    if not data or len(data) % PAGE_BYTES:
        raise ValueError('RLE data must contain complete 256-byte pages')
    out = bytearray()
    prev = 0
    for offset in range(0, len(data), PAGE_BYTES):
        page = data[offset:offset + PAGE_BYTES]
        pos = 0
        while pos < PAGE_BYTES:
            newprev = page[pos]
            delta = (newprev - prev) & 0xff
            prev = newprev
            out.append(delta)
            if delta != 0:
                # Java UnsignedByte.intValue(data) > 0 means nonzero unsigned.
                pos += 1
            else:
                while pos < PAGE_BYTES and page[pos] == newprev:
                    pos += 1
                out.append(pos & 0xff)
    return bytes(out)


def encode_as_packet(start_block: int, data: bytes) -> bytes:
    """C1 | decoded length LE | D3 | XOR(header) | block LE | RLE | CRC LE.

    The compressed stream has no length field and no payload XOR byte.
    """
    if not 0 <= start_block <= 65535:
        raise ValueError('out-of-range block number')
    if not data or len(data) % BLOCK_BYTES or len(data) > MAX_GROUP_BLOCKS * BLOCK_BYTES:
        raise ValueError('AS requires 1..40 complete 512-byte blocks')
    count = len(data) // BLOCK_BYTES
    if start_block + count > 65535:
        raise ValueError('AS blocks exceed 16-bit boundary')
    header = bytes((0xc1,)) + len(data).to_bytes(2, 'little') + bytes((0xd3,))
    check = header[0] ^ header[1] ^ header[2] ^ header[3]
    return (header + bytes((check,)) + start_block.to_bytes(2, 'little')
            + delta_rle(data) + crc16(data).to_bytes(2, 'little'))


def decode_as_packet(packet: bytes, expected_block: int | None = None) -> tuple[int, bytes]:
    """Test/reference receiver following 2.1.0 receivePacketWide semantics.

    Byte-count termination comes from each 256-byte page, not a compressed
    payload length. Rejects trailing bytes, invalid page runs, and CRC errors.
    """
    if len(packet) < 9 or packet[0] != 0xc1 or packet[3] != 0xd3:
        raise ValueError('not an AS packet')
    if packet[0] ^ packet[1] ^ packet[2] ^ packet[3] ^ packet[4]:
        raise ValueError('bad AS envelope XOR')
    length = int.from_bytes(packet[1:3], 'little')
    if length == 0 or length % BLOCK_BYTES or length > MAX_GROUP_BLOCKS * BLOCK_BYTES:
        raise ValueError('invalid AS decoded length')
    block = int.from_bytes(packet[5:7], 'little')
    if block + length // BLOCK_BYTES > 65535:
        raise ValueError('AS block number overflows')
    if expected_block is not None and block != expected_block:
        raise ValueError('unexpected AS starting block')
    pos = 7
    out = bytearray()
    prev = 0
    for _ in range(length // PAGE_BYTES):
        count = 0
        while count < PAGE_BYTES:
            if pos >= len(packet) - 2:
                raise ValueError('truncated AS RLE')
            data = packet[pos]
            pos += 1
            if data != 0:
                prev = (prev + data) & 0xff
                out.append(prev)
                count += 1
            else:
                if pos >= len(packet) - 2:
                    raise ValueError('truncated AS run')
                end = packet[pos]
                pos += 1
                # Java's do..while: at least one byte; run-until byteCount
                # matches the unsigned end index or the page boundary.
                while True:
                    if count >= PAGE_BYTES:
                        raise ValueError('RLE page overrun')
                    out.append(prev)
                    count += 1
                    if count == PAGE_BYTES or count == end:
                        break
        if count != PAGE_BYTES:
            raise ValueError('short AS page')
    if pos + 2 != len(packet):
        raise ValueError('unexpected AS trailing data')
    if crc16(out) != int.from_bytes(packet[pos:pos+2], 'little'):
        raise ValueError('bad AS CRC')
    return block, bytes(out)
