"""Wide command envelope and transfer state-machine regressions."""
import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from adtpro_mode import ACK, NAK, ImageLibrary, ProtocolError
from wide_framing import Frame, FrameDecoder, xor
from wide_codec import decode_as_packet
from wide_mode import (FramedTransport, WideServer, frame_bytes, high_ascii_name,
                       COMMANDS, MAX_RETRIES)
from applebridge import main


class FakeSerial:
    def __init__(self, data=b''):
        self.input = bytearray(data)
        self.out = bytearray()
        self.flushes = 0

    def read(self, n):
        result = bytes(self.input[:min(n, 7)])
        del self.input[:len(result)]
        return result

    def write(self, data):
        self.out += data
        return len(data)

    def flush(self):
        self.flushes += 1


def request(cmd, payload=b''):
    return frame_bytes(cmd, payload)


def named(name):
    return bytes(c | 0x80 for c in name.encode()) + b'\0'


class WideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        # Nonrepeating bytes: no invented compression guarantees.
        self.contents = bytes((x * 107 + (x // 11) * 17) % 256 for x in range(143360))
        (self.root / 'APPLETERM.DSK').write_bytes(self.contents)
        self.lib = ImageLibrary(self.root)

    def server(self, incoming=b'', timeout=0.001):
        wire = FakeSerial(incoming)
        srv = WideServer(wire, self.lib, FramedTransport(wire, timeout=timeout))
        return wire, srv

    def output_frames(self, wire, skip=0):
        decoder = FrameDecoder()
        frames = decoder.feed(bytes(wire.out)[skip:])
        self.assertFalse(decoder.buffer)
        self.assertEqual(decoder.rejected, 0)
        return frames

    def test_framing_checksum_and_roundtrip(self):
        for cmd in 'CDGZSKYX':
            for length in (0, 1, 3, 128, 2048):
                payload = bytes((i * 67) % 256 for i in range(length))
                raw = request(cmd, payload)
                self.assertEqual(xor(raw[:5]), 0)
                self.assertEqual(xor(raw[5:]), 0)
                self.assertEqual(FrameDecoder().feed(raw), [Frame(COMMANDS[cmd], payload)])

    def test_size_present_and_missing(self):
        wire, srv = self.server(request('Z', named('APPLETERM.DSK')) + request('Z', named('NOT.DSK')))
        srv.step()
        srv.step()
        self.assertEqual(wire.out, (280).to_bytes(2, 'little') + b'\0' + b'\0\0\2')

    def test_path_and_file_validation(self):
        for name in ('../APPLETERM.DSK', '/etc/passwd', 'BAD.TXT'):
            wire, srv = self.server(request('G', named(name) + b'\x02'))
            srv.step()
            self.assertEqual(wire.out, b'\2')
        for bad in (b'', b'FILE', b'FIL\0E\0', b'\x01\0'):
            with self.assertRaises(ProtocolError): high_ascii_name(bad)

    def test_captured_directory_form_gets_source_based_as(self):
        raw = Path(__file__).resolve().parent.parent / 'fixtures' / 'apple2e-request-2026-12-16.bin'
        incoming = raw.read_bytes()[4:25] + request('K', b'\x06\2\0')
        wire, srv = self.server(incoming)
        srv.step()
        start, screen = decode_as_packet(bytes(wire.out))
        self.assertEqual(start, 0)
        self.assertEqual(len(screen), 1024)
        self.assertIn(b'APPLETERM.DSK', screen)

    def test_simple_directory(self):
        wire, srv = self.server(request('D', b'\0\0') + request('K', b'\x06\2\0'))
        srv.step()
        start, screen = decode_as_packet(bytes(wire.out))
        self.assertEqual(start, 0)
        self.assertEqual(len(screen), 1024)
        self.assertIn(b'APPLETERM.DSK', screen)

    def test_idle_wait_and_partial_deadline(self):
        class Delayed(FakeSerial):
            def __init__(self, data):
                super().__init__(data)
                self.waits = 5
            def read(self, n):
                if self.waits:
                    self.waits -= 1
                    return b''
                return super().read(n)
        wire = Delayed(request('Z', named('APPLETERM.DSK')))
        srv = WideServer(wire, self.lib, FramedTransport(wire, timeout=0.01))
        srv.step()
        self.assertEqual(wire.out, (280).to_bytes(2, 'little') + b'\0')
        broken = FakeSerial(request('Z')[:4])
        with self.assertRaisesRegex(ProtocolError, 'timed out'):
            FramedTransport(broken, timeout=0.001).receive(idle=True)

    def test_corrupt_frame_does_not_get_response(self):
        frame = bytearray(request('Z', named('APPLETERM.DSK')))
        frame[-1] ^= 1
        wire, srv = self.server(bytes(frame) + request('Z', named('APPLETERM.DSK')))
        srv.step()
        self.assertEqual(wire.out, (280).to_bytes(2,'little')+b'\0')

    def test_full_140k_ack_and_summary(self):
        acks = b''.join(request('K', bytes((ACK, i & 255, i >> 8))) for i in range(0, 281, 2))
        incoming = request('Z', named('APPLETERM.DSK')) + request('G', named('APPLETERM.DSK') + b'\x02') + acks + request('Y', b'\0')
        wire, srv = self.server(incoming)
        srv.step()
        srv.step()
        self.assertEqual(wire.out[:4], (280).to_bytes(2,'little') + b'\0\0')
        # AS data has no compressed payload-length or XOR check byte; scan
        # by decoding 256-byte pages to locate the CRC-delimited packet.
        # The byte-exact loop is independently covered in test_wide_source.
        offset = 4
        from wide_codec import encode_as_packet
        for i in range(140):
            packet = encode_as_packet(i*2, self.contents[i*1024:(i+1)*1024])
            self.assertEqual(wire.out[offset:offset+len(packet)], packet)
            self.assertEqual(decode_as_packet(packet), (i*2, self.contents[i*1024:(i+1)*1024]))
            offset += len(packet)
        self.assertEqual(offset, len(wire.out))
        srv.step()  # summary is handled by the top-level command loop

    def test_nak_resends_identical_frame(self):
        small = self.root / 'SHORT.DSK'
        small.write_bytes(b'Q' * 1024)
        seq = (request('G', named('SHORT.DSK') + b'\x02') + request('K', b'\x06\0\0') +
               request('K', b'\x15\0\0') + request('K', b'\x06\2\0') + request('Y'))
        wire, srv = self.server(seq)
        srv.step()
        frame = bytes(wire.out[1:])
        self.assertEqual(frame[:len(frame)//2], frame[len(frame)//2:])

    def test_cancel_malformed_ack_and_retries(self):
        (self.root / 'SHORT.DSK').write_bytes(b'Q'*1024)
        for extra, msg in ((request('K', b'\x18\0\0'), 'cancelled'),
                           (request('K', b'\x06\2\0'), 'initial ready'),
                           (request('K', b'\x06\0'), 'expected 3-byte'),
                           (request('X'), 'home')):
            wire, srv = self.server(request('G', named('SHORT.DSK') + b'\x02') + extra)
            with self.assertRaisesRegex(ProtocolError, msg): srv.step()
        seq = (request('G', named('SHORT.DSK') + b'\x02') + request('K', b'\x06\0\0') +
               request('K', b'\x15\0\0') * (MAX_RETRIES + 1))
        wire, srv = self.server(seq)
        with self.assertRaisesRegex(ProtocolError, 'too many retries'): srv.step()

    def test_wide_cli_opt_in(self):
        with patch('applebridge.run_wide') as start:
            main(['--mode','adtpro','--experimental-wide-get','--disks',str(self.root)])
            start.assert_called_once_with('/dev/ttyUSB0', 19200, self.root)
        with self.assertRaisesRegex(SystemExit, 'requires --mode adtpro'):
            main(['--experimental-wide-get'])
        with self.assertRaisesRegex(SystemExit, 'requires --mode adtpro'):
            main(['--mode', 'adtpro','--wide-inspect','--experimental-wide-get'])
    def test_live_encoder_requires_serial_module(self):
        from wide_mode import run_wide
        with patch.dict('sys.modules', {'serial': None}):
            with self.assertRaises(ModuleNotFoundError):
                run_wide('/dev/ttyUSB0', 19200, self.root)


if __name__ == '__main__': unittest.main()
