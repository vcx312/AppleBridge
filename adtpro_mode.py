"""Opt-in, deliberately bounded ADTPro serial v1 prototype.
Protocol specification: https://adtpro.com/protocolv1.html
The published functional flow does not define an actual RLE byte grammar or CRC
parameters. The experimental encoder below is NOT established as ADTPro-compatible.
Only non-destructive control commands (ping, size, cd, dir) are usable by default.
"""
import logging
import os
from pathlib import Path
import time
LOG = logging.getLogger(__name__)
HIGH = lambda s: ord(s) | 0x80
ACK = 0x06
NAK = 0x15
MAX_NAME = 255
MAX_IMAGE = 65535 * 512  # documented 16-bit block count
ALLOWED_EXT = {'.dsk', '.do', '.po'}
class ProtocolError(Exception):
    pass
class ImageLibrary:
    """Read-only directory view, no absolute paths, traversal or symlink escape."""
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError('disk path must be a directory')
        self.cwd = self.root
    def _contained(self, path):
        p = path.resolve(strict=True)
        if not p.is_relative_to(self.root):
            raise ValueError('path escapes disk root')
        return p
    def change_directory(self, name):
        if name in ('', '/'):
            self.cwd = self.root
            return True
        if name == '..':
            new = self.cwd.parent
        else:
            if '/' in name or '\\' in name or name.startswith('.'):
                return False
            new = self.cwd / name
        try:
            target = self._contained(new)
        except (ValueError, OSError):
            return False
        if not target.is_dir():
            return False
        self.cwd = target
        return True
    def image(self, name):
        if not name or name in ('.', '..') or '/' in name or '\\' in name:
            return None
        if name[0] == '.':
            return None
        try:
            target = self._contained(self.cwd / name)
            if not target.is_file() or target.suffix.lower() not in ALLOWED_EXT:
                return None
            if target.stat().st_size % 512 or target.stat().st_size == 0:
                return None
            if target.stat().st_size > MAX_IMAGE:
                return None
            return target
        except (OSError, ValueError):
            return None
    def names(self):
        results = []
        for entry in self.cwd.iterdir():
            if entry.is_dir() and not entry.is_symlink():
                results.append(entry.name + '/')
            elif self.image(entry.name):
                results.append(entry.name)
        return sorted(results, key=str.lower)
def read_exact(ser, n, timeout=10.0):
    """Byte-exact serial reads with monotonic deadline, no half-block assumptions."""
    deadline = time.monotonic() + timeout
    out = bytearray()
    while len(out) < n:
        chunk = ser.read(n - len(out))
        if chunk:
            out.extend(chunk)
        elif time.monotonic() >= deadline:
            raise ProtocolError(f'timed out waiting for {n} bytes (got {len(out)})')
    return bytes(out)
def read_cstring(ser):
    data = bytearray()
    for _ in range(MAX_NAME):
        b = read_exact(ser, 1)[0]
        if b == 0:
            try:
                return bytes(data).decode('ascii')
            except UnicodeDecodeError:
                raise ProtocolError('non-ASCII filename')
        # Apple sends either normal or high-bit-set ASCII.
        ascii_byte = b & 0x7f
        if not 32 <= ascii_byte <= 126:
            raise ProtocolError('invalid filename byte')
        data.append(ascii_byte)
    raise ProtocolError('filename too long')
def crc_ccitt_candidate(data):
    """UNVERIFIED candidate: CCITT/XMODEM CRC of uncompressed 256B payload."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x1021 if crc & 0x8000 else 0)) & 0xffff
    return crc
def rle_candidate(data):
    """UNVERIFIED candidate: 0x90 DLE and (value,count) run marker.
    Requires hardware and official-code comparison before being represented as
    ADTPro-compatible; kept isolated to make that correction straightforward.
    """
    out = bytearray()
    i = 0
    while i < len(data):
        j = i + 1
        while j < len(data) and data[j] == data[i] and j - i < 255:
            j += 1
        run = j - i
        value = data[i]
        if run >= 4 or value == 0x90:
            out.extend((0x90, value, run))
        else:
            out.extend(data[i:j])
        i = j
    return bytes(out)
class LegacyV1Server:
    """Wire dispatch only; deliberately no unsolicited bytes to client."""
    def __init__(self, ser, library, experimental_get=False):
        self.ser = ser
        self.library = library
        self.experimental_get = experimental_get
    def size(self, name):
        target = self.library.image(name)
        if target is None:
            self.ser.write(b'\x00\x00\x02')
            return
        blocks = target.stat().st_size // 512
        self.ser.write(blocks.to_bytes(2, 'little') + b'\x00')
        LOG.info('Size %s: %d blocks', target.name, blocks)
    def directory(self):
        # v1 specifies screen-formatted, NUL-terminated pages, followed by
        # one byte indicating whether another page follows. Use <= 22 rows.
        names = self.library.names()
        pages = [names[i:i+22] for i in range(0, len(names), 22)] or [[]]
        for i, names_page in enumerate(pages):
            text = '\r'.join(names_page).encode('ascii', errors='replace')
            self.ser.write(text + b'\x00' + bytes([int(i < len(pages)-1)]))
            if i < len(pages) - 1:
                continuation = read_exact(self.ser, 1)[0]
                if continuation != HIGH('D'):
                    break
    def send_half(self, block, half, contents):
        if len(contents) != 256:
            raise ValueError('half-block is not 256 bytes')
        # Documented v1: block number, half-block number, RLE bytes, CRC LSB/MSB.
        checksum = crc_ccitt_candidate(contents)
        packet = (block.to_bytes(2, 'little') + bytes([half]) +
                  rle_candidate(contents) + checksum.to_bytes(2, 'little'))
        self.ser.write(packet)
        self.ser.flush()
    def get(self, name):
        path = self.library.image(name)
        if path is None or not self.experimental_get:
            self.ser.write(b'\x02')
            LOG.warning('GET rejected: %s (experimental transfer disabled or invalid file)', name)
            return
        with path.open('rb') as f:
            # v1 get begins with OK, followed by a single ACK byte from client
            self.ser.write(b'\x00')
            if read_exact(self.ser, 1)[0] != ACK:
                raise ProtocolError('GET: missing initial ACK')
            total = path.stat().st_size // 256
            index = 0
            retries = 0
            while index < total:
                block = index // 2
                half = 2 if index % 2 == 0 else 1
                f.seek(index * 256)
                self.send_half(block, half, f.read(256))
                reply = read_exact(self.ser, 4)
                cmd, received_block, received_half = reply[0], int.from_bytes(reply[1:3], 'little'), reply[3]
                if cmd not in (ACK, NAK):
                    raise ProtocolError('GET: bad ACK/NAK')
                # Recovery behavior per spec: clients identify desired half-block.
                wanted = received_block * 2 + (0 if received_half == 2 else 1)
                if received_half not in (1, 2) or wanted > total:
                    raise ProtocolError('GET: invalid ACK position')
                if cmd == ACK:
                    index += 1
                    retries = 0
                else:
                    if wanted not in (index, index + 1):
                        raise ProtocolError('GET: unexpected retransmit position')
                    index = wanted
                    retries += 1
                    if retries > 10:
                        raise ProtocolError('GET: retry limit exceeded')
            # Client sends one-byte error count after transfer.
            errors = read_exact(self.ser, 1)[0]
            LOG.info('GET %s complete; client error count %d', name, errors)
    def step(self):
        cmd = read_exact(self.ser, 1, timeout=3600)[0]
        if cmd == HIGH('Y'):
            LOG.info('ADTPro v1 ping')
        elif cmd == HIGH('Z'):
            self.size(read_cstring(self.ser))
        elif cmd == HIGH('C'):
            self.ser.write(bytes([0 if self.library.change_directory(read_cstring(self.ser)) else 6]))
        elif cmd == HIGH('D'):
            self.directory()
        elif cmd == HIGH('G'):
            self.get(read_cstring(self.ser))
        elif cmd == HIGH('A'):
            # Wide packets need exact wire framing not described in public flow doc.
            LOG.warning('ADTPro-Wide request detected; this prototype only understands v1')
            raise ProtocolError('Wide ADTPro protocol unsupported')
        elif cmd in (HIGH('P'), HIGH('B'), HIGH('M'), HIGH('N'), HIGH('S'), HIGH('R')):
            # Uploads are NOT silently accepted; would risk partial/corrupt images.
            LOG.warning('Upload/DOS-ADT command 0x%02X unsupported', cmd)
            raise ProtocolError('Upload / DOS-ADT commands unsupported')
        else:
            LOG.warning('Unexpected byte 0x%02X: ignoring', cmd)
def run_adtpro(port, baud, disks, experimental_get=False):
    import serial
    library = ImageLibrary(disks)
    LOG.info('ADTPro v1 prototype (not ADTPro-Wide): %s at %d; disks=%s; GET=%s',
             port, baud, library.root, 'EXPERIMENTAL' if experimental_get else 'disabled')
    with serial.Serial(port, baud, bytesize=8, parity='N', stopbits=1,
                       timeout=0.2, write_timeout=10, rtscts=False, xonxoff=False) as ser:
        server = LegacyV1Server(ser, library, experimental_get)
        while True:
            try:
                server.step()
            except ProtocolError as e:
                # Fail closed rather than interpret the remainder of a packet
                # as independent commands and respond out of synchronization.
                LOG.error('Protocol error: %s; stopping mode to avoid desync', e)
                return
            except KeyboardInterrupt:
                LOG.info('Stopping ADTPro mode')
                return
