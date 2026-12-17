"""Development ADTPro 2.1.0 Wide host server, isolated from terminal mode.

Input command and AK/AY envelopes use XOR framing. Outbound AS image packets
instead use a decoded-length envelope and page-based delta/RLE with CRC-16,
ported from the supplied ADTPro 2.1.0 CommsThread.java. Only an explicit
--experimental-wide-get enables live GET. No host disk image is ever written.
"""
from __future__ import annotations

import logging
import time

from adtpro_mode import ACK, NAK, ImageLibrary, ProtocolError
from wide_codec import BLOCK_BYTES, MAX_GROUP_BLOCKS, encode_as_packet
from wide_framing import Frame, FrameDecoder, PREFIX, xor

LOG = logging.getLogger(__name__)
CAN = 0x18
MAX_RETRIES = 10
MAX_SILENCE = 15.0
COMMANDS = {x: ord(x) | 0x80 for x in 'CDGZSKYX'}


def frame_bytes(letter: str, payload: bytes = b'') -> bytes:
    """Encode the envelope independently verified by the two Apple captures.

    C1 | payload length (u16 LE) | opcode (high bit set) | XOR(header) |
    payload | XOR(payload).  The XORs include the check byte (net zero).
    """
    if letter not in COMMANDS or len(payload) > 0xffff:
        raise ValueError('unsupported command or payload too large')
    header = bytes([PREFIX]) + len(payload).to_bytes(2, 'little') + bytes([COMMANDS[letter]])
    # No payload/check byte follows a zero-length AX envelope (sendHome()).
    return header + bytes([xor(header)]) + (payload + bytes([xor(payload)]) if payload else b'')


def high_ascii_name(payload: bytes) -> str:
    """Decode a null-terminated high-bit Apple filename, never a path."""
    if not payload or payload[-1] != 0 or b'\0' in payload[:-1]:
        raise ProtocolError('invalid terminated filename payload')
    decoded = bytes(x & 0x7f for x in payload[:-1])
    if not decoded or len(decoded) > 80 or any(not 32 <= x < 127 for x in decoded):
        raise ProtocolError('invalid filename characters')
    return decoded.decode('ascii')


def get_request(payload: bytes) -> tuple[str, int]:
    """AG payload: high-ASCII filename, NUL, preferred BAOCNT byte."""
    terminator = payload.find(b'\x00')
    if terminator < 0 or terminator != len(payload) - 2:
        raise ProtocolError('GET requires filename NUL and one blocks-per-packet byte')
    name = high_ascii_name(payload[:terminator + 1])
    preferred = payload[-1]
    if preferred == 0:
        raise ProtocolError('GET blocks-per-packet must be nonzero')
    return name, preferred


class FramedTransport:
    """Read complete checked frames; idle waits do not expire.

    After ANY first input byte, the rest of that frame has a bounded deadline.
    On checksum errors a partly received frame never triggers an answer.
    """
    def __init__(self, serial_port, timeout=MAX_SILENCE, max_payload=4096):
        self.ser = serial_port
        self.timeout = timeout
        self.decoder = FrameDecoder(max_payload=max_payload)
        self.queue = []

    def receive(self, idle=False) -> Frame:
        deadline = None if idle else time.monotonic() + self.timeout
        while True:
            if self.queue:
                return self.queue.pop(0)
            incoming = self.ser.read(1)
            if incoming:
                if deadline is None and (incoming[0] == PREFIX or self.decoder.buffer):
                    deadline = time.monotonic() + self.timeout
                old_rejected = self.decoder.rejected
                frames = self.decoder.feed(incoming)
                if self.decoder.rejected != old_rejected:
                    LOG.warning('Discarded frame with invalid header/payload checksum')
                if frames:
                    self.queue.extend(frames)
                    continue
                # Keep a *total* deadline, not a freshly reset interbyte timer.
                if not self.decoder.buffer:
                    deadline = None  # Discarded noise isn't a partial command.
            elif deadline is not None and time.monotonic() >= deadline:
                remaining = self.decoder.abandon_partial()
                raise ProtocolError('timed out waiting for frame (%d partial bytes)' % len(remaining))

    def send_wire(self, wire: bytes) -> bytes:
        """Send the complete packet even if a serial driver writes partially."""
        view = memoryview(wire)
        while view:
            sent = self.ser.write(view)
            if sent is None or sent <= 0:
                raise ProtocolError('serial write made no progress')
            view = view[sent:]
        self.ser.flush()
        return wire

    def send_frame(self, letter, payload=b'') -> bytes:
        return self.send_wire(frame_bytes(letter, payload))

    def send_status(self, status: bytes) -> None:
        self.send_wire(status)


class WideServer:
    """Single-client, read-only local image server.

    Exactly one GET may be active. GET expects framed AK replies; AY summary
    is dispatched after the final AK. Unexpected commands abort transfers.
    """
    def __init__(self, serial_port, library: ImageLibrary, transport=None):
        self.library = library
        self.transport = transport or FramedTransport(serial_port)
        self.last_query = None
        self.awaiting_summary = False

    def _image(self, payload):
        name = high_ascii_name(payload)
        return name, self.library.image(name)

    def size(self, payload):
        name, image = self._image(payload)
        if image is None:
            self.transport.send_status(b'\0\0\x02')
            LOG.info('SIZE missing/invalid %s', name)
            self.last_query = None
            return
        blocks = image.stat().st_size // BLOCK_BYTES
        self.transport.send_status(blocks.to_bytes(2, 'little') + b'\x00')
        self.last_query = (image, image.stat().st_size)
        LOG.info('SIZE %s = %d blocks', image.name, blocks)

    def directory(self, payload):
        """ADTPro Wide AD: filespec NUL, one-byte page; returns AS 2-block page.

        CommsThread.sendDirectoryWide() calls sendPacketWide(buffer, page, 2, 1).
        A corresponding AK 06 with next block page+2 completes the response.
        """
        nul = payload.find(b'\0')
        if nul < 0 or nul != len(payload) - 2 or nul > 80:
            raise ProtocolError('AD requires filespec NUL and one page byte')
        mask = bytes(x & 0x7f for x in payload[:nul])
        if any(not 32 <= x < 127 for x in mask):
            raise ProtocolError('invalid AD filespec')
        page = payload[-1]
        filespec = mask.decode('ascii')
        # Directory masks in the Java server are a display/filter request, not
        # permission to traverse a filesystem. Apply only a safe glob to names.
        from fnmatch import fnmatchcase
        names = self.library.names()
        if filespec:
            names = [n for n in names if fnmatchcase(n.upper(), filespec.upper())]
        page_names = names[18 * page:18 * (page + 1)]
        more = int(18 * (page + 1) < len(names))
        text = ('DIRECTORY OF: ' + str(self.library.cwd.name) + '\r'
                + '-' * 40 + ''.join(n[:40] + '\r' for n in page_names))
        if not names:
            text += 'NO FILES'
        raw = text.encode('ascii', 'replace')
        if len(raw) > 1022:
            raise ProtocolError('directory page text exceeds 1KiB')
        # ByteStream.writeByte(0) then writeByte(continuation): the flag
        # follows the NUL directly, not at the end of a 1KiB screen.
        screen = (raw + bytes((0, more))).ljust(1024, b'\0')
        wire = encode_as_packet(page, screen)
        for retry in range(MAX_RETRIES):
            self.transport.send_wire(wire)
            reply = self.transport.receive()
            if reply.opcode == COMMANDS['X']:
                raise ProtocolError('directory client returned home')
            if reply.opcode != COMMANDS['K'] or len(reply.payload) != 3:
                raise ProtocolError('expected directory AK')
            status, lo, hi = reply.payload
            wanted = lo | hi << 8
            if status == ACK and wanted == page + 2:
                return
            if status == CAN:
                raise ProtocolError('directory transfer cancelled')
            if status != NAK or wanted != page:
                raise ProtocolError('unexpected directory AK block/status')
            LOG.warning('Retrying directory AS page %d (retry %d)', page, retry + 1)
        raise ProtocolError('too many directory retries')

    def get(self, payload):
        name, preferred = get_request(payload)
        self.awaiting_summary = False
        image = self.library.image(name)
        if image is None:
            self.transport.send_status(b'\x02')
            LOG.warning('GET missing/invalid %s', name)
            return
        size = image.stat().st_size
        if self.last_query and self.last_query[0] == image and self.last_query[1] != size:
            raise ProtocolError('image changed since SIZE')
        total = size // BLOCK_BYTES
        self.transport.send_status(b'\x00')
        LOG.info('GET %s: %d blocks, requested BAOCNT=%d', image.name, total, preferred)
        last_start = last_end = None
        last_wire = None
        retries = 0
        # The client sends a ready AK 06/0 first, then AK 06/(end of packet).
        # NAK 15/(start of packet) asks for exactly the previous AS wire again.
        with image.open('rb') as stream:
            while True:
                command = self.transport.receive()
                if command.opcode == COMMANDS['X']:
                    raise ProtocolError('client returned home during GET')
                if command.opcode != COMMANDS['K'] or len(command.payload) != 3:
                    raise ProtocolError('expected 3-byte AK acknowledgement')
                status, lo, hi = command.payload
                wanted = lo | (hi << 8)
                if status == CAN:
                    raise ProtocolError('client cancelled transfer')
                if status not in (ACK, NAK) or wanted > total:
                    raise ProtocolError('bad ACK/NAK status or block')
                if last_start is None:
                    if wanted != 0 or status != ACK:
                        raise ProtocolError('expected initial ready ACK block 0')
                    send_at = 0
                elif status == NAK or wanted != last_end:
                    # The Java source treats NAK and wrong-position ACK as a
                    # failed transfer and resends the identical AS packet.
                    retries += 1
                    if retries >= MAX_RETRIES:
                        raise ProtocolError('too many retries')
                    self.transport.send_wire(last_wire)
                    LOG.warning('Resent AS at block %d after AK status=%02x block=%d '
                                '(retry %d)', last_start, status, wanted, retries)
                    continue
                elif wanted == last_end:
                    retries = 0
                    if wanted == total:
                        # Java sendDiskWide() returns after the final AK;
                        # its outer dispatcher handles the subsequent AY.
                        self.awaiting_summary = True
                        LOG.info('GET final ACK block %d for %s; awaiting AY', total, name)
                        return
                    send_at = wanted
                else:
                    raise ProtocolError('ACK block %d not at expected %d' % (wanted, last_end))
                if image.stat().st_size != size:
                    raise ProtocolError('image changed during GET')
                # ADTPro 2.1.0 sendDiskWide(): do not cross each 40-block
                # destination-buffer boundary even if BAOCNT is larger.
                count = min(preferred, total - send_at,
                            MAX_GROUP_BLOCKS - (send_at % MAX_GROUP_BLOCKS))
                stream.seek(send_at * BLOCK_BYTES)
                chunk = stream.read(count * BLOCK_BYTES)
                if len(chunk) != count * BLOCK_BYTES:
                    raise ProtocolError('short disk read')
                last_wire = encode_as_packet(send_at, chunk)
                self.transport.send_wire(last_wire)
                last_start = send_at
                last_end = send_at + count
                LOG.debug('Sent AS blocks %d..%d (%d bytes wire)',
                          last_start, last_end - 1, len(last_wire))

    def step(self):
        frame = self.transport.receive(idle=True)
        opcode = frame.opcode
        if opcode == COMMANDS['Z']:
            self.size(frame.payload)
        elif opcode == COMMANDS['G']:
            self.get(frame.payload)
        elif opcode == COMMANDS['D']:
            self.directory(frame.payload)
        elif opcode == COMMANDS['C']:
            name = high_ascii_name(frame.payload)
            result = 0 if self.library.change_directory(name) else 6
            self.transport.send_status(bytes([result]))
        elif opcode == COMMANDS['X']:
            self.last_query = None
            self.awaiting_summary = False
            LOG.info('Client home state')
        elif opcode == COMMANDS['Y']:
            if not self.awaiting_summary:
                raise ProtocolError('unexpected AY summary without completed GET')
            if len(frame.payload) != 1:
                raise ProtocolError('AY summary must carry one error-count byte')
            self.awaiting_summary = False
            LOG.info('Wide AY summary: client reports %d errors', frame.payload[0])
        elif opcode == COMMANDS['K']:
            LOG.warning('Ignoring orphan ACK/NAK outside transfer')
        else:
            LOG.warning('Ignoring unexpected command 0x%02x', opcode)


def run_wide(port, baud, disks):
    """Explicit development opt-in only; production uses terminal mode."""
    import serial
    library = ImageLibrary(disks)
    LOG.warning('EXPERIMENTAL ADTPro 2.1.0 Wide; no hardware validation yet; '
                'test only with a disposable scratch disk')
    with serial.Serial(port, baud, bytesize=8, parity='N', stopbits=1,
                       timeout=0.2, write_timeout=10, rtscts=False, xonxoff=False) as ser:
        server = WideServer(ser, library)
        while True:
            try:
                server.step()  # Unlimited pre-command idle, bounded partial frames.
            except ProtocolError as exc:
                LOG.error('Wide protocol error: %s; stopping to prevent desync', exc)
                return
            except KeyboardInterrupt:
                LOG.info('Stopping experimental Wide mode')
                return
