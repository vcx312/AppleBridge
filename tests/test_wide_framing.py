"""Observed-traffic regression tests; do NOT establish live ADTPro compatibility."""
import io
import os
import random
import tempfile
from pathlib import Path
from contextlib import redirect_stderr
import unittest
from unittest.mock import patch
from wide_framing import (Frame, FrameDecoder, describe, encode_observed_for_test,
                          MAX_BUFFER, MAX_PAYLOAD, xor)
from wide_inspect import inspect_bytes, decode_file, MAX_CAPTURE_BYTES
from applebridge import main

FIXTURE = Path(__file__).resolve().parent.parent / 'fixtures' / 'apple2e-request-2026-12-16.hex'
RAW = bytes.fromhex(' '.join(x for x in FIXTURE.read_text().splitlines() if not x.startswith('#')))


class DecoderTests(unittest.TestCase):
    def test_capture_commands_are_put_and_acknowledgement(self):
        d = FrameDecoder()
        frames = d.feed(RAW)
        self.assertEqual(d.noise, 4)
        self.assertEqual(d.rejected, 0)
        self.assertEqual(len(frames), 2)
        self.assertEqual([x.opcode for x in frames], [0xc4, 0xcb])
        self.assertEqual([x.command for x in frames], ['D', 'K'])
        self.assertEqual(frames[0].payload,
                         bytes.fromhex('c1 d0 d0 cc c5 d4 c5 d2 cd ae c4 d3 cb 00 00'))
        self.assertEqual(frames[1].payload, b'\x15\0\0')
        self.assertIn('APPLETERM.DSK', describe(frames[0]))
        self.assertIn('NAK', describe(frames[1]))
        self.assertIn('starting block=0', describe(frames[1]))
        self.assertFalse(d.buffer)

    def test_both_header_and_payload_xor_are_zero(self):
        a = RAW[4:25]
        b = RAW[25:34]
        for frame in (a, b):
            self.assertEqual(xor(frame[:5]), 0)
            self.assertEqual(xor(frame[5:]), 0)

    def test_fragmentation_every_boundary(self):
        expected = FrameDecoder().feed(RAW)
        for cut in range(len(RAW) + 1):
            d = FrameDecoder()
            self.assertEqual(d.feed(RAW[:cut]) + d.feed(RAW[cut:]), expected)
        for stride in (1, 2, 3, 7):
            d = FrameDecoder()
            frames = []
            for j in range(0, len(RAW), stride):
                frames.extend(d.feed(RAW[j:j+stride]))
            self.assertEqual(frames, expected)

    def test_noise_checksum_and_length_resync(self):
        valid = RAW[25:34]
        for tamper in (lambda b: b.__setitem__(4, b[4] ^ 1),
                       lambda b: b.__setitem__(20, b[20] ^ 1),
                       lambda b: b.__setitem__(1, 0xff)):
            candidate = bytearray(RAW[4:25])
            tamper(candidate)
            d = FrameDecoder()
            self.assertEqual(d.feed(bytes(candidate) + valid), [Frame(0xcb, b'\x15\0\0')])
            self.assertGreater(d.rejected, 0)

    def test_partial_abandon_and_recovery(self):
        d = FrameDecoder()
        self.assertEqual(d.feed(RAW[4:13]), [])
        self.assertEqual(d.abandon_partial(), RAW[4:13])
        self.assertEqual(d.feed(RAW[25:]), [Frame(0xcb, b'\x15\0\0')])

    def test_size_limit_and_buffer_bound(self):
        with self.assertRaises(ValueError): FrameDecoder(MAX_PAYLOAD + 1)
        with self.assertRaises(ValueError): encode_observed_for_test(0xc4, b'a' * (MAX_PAYLOAD + 1))
        d = FrameDecoder()
        self.assertEqual(d.feed(b'\xc1\xff\xff\xc4\x00' + b'x'*200000), [])
        self.assertLessEqual(len(d.buffer), MAX_BUFFER)
        self.assertEqual(d.feed(RAW[25:]), [Frame(0xcb, b'\x15\0\0')])

    def test_synthetic_roundtrip_sizes_and_random_stream(self):
        rng = random.Random(5329)
        for n in (0,1,2,10,255,256,4096):
            payload = bytes(rng.randrange(256) for _ in range(n))
            frame = encode_observed_for_test(0xc4, payload)
            self.assertEqual(FrameDecoder().feed(frame), [Frame(0xc4, payload)])
        d = FrameDecoder()
        garbage = bytes([0x01, 0x02, 0x03]) * 1000
        self.assertEqual(d.feed(garbage + RAW[25:]), [Frame(0xcb, b'\x15\0\0')])

    def test_offline_inspection_no_serial(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'capture.bin'
            p.write_bytes(RAW)
            with patch('applebridge.run_inspector', side_effect=AssertionError('serial should not open')):
                self.assertEqual(decode_file(p), len(RAW))
                main(['--mode', 'adtpro', '--decode-capture', str(p)])
            self.assertEqual(p.read_bytes(), RAW)
            p.write_bytes(b'z' * (MAX_CAPTURE_BYTES + 1))
            with self.assertRaisesRegex(ValueError, 'safety cap'):decode_file(p)

    def test_unsafe_flags_rejected(self):
        with self.assertRaisesRegex(SystemExit, 'requires --mode adtpro'):
            main(['--mode', 'adtpro', '--experimental-wide-get', '--experimental-v1-get'])
        with self.assertRaisesRegex(SystemExit, 'requires --mode adtpro'):
            main(['--decode-capture', 'x'])
        with self.assertRaisesRegex(SystemExit, 'without capture/transfer flags'):
            main(['--mode', 'adtpro', '--decode-capture', 'x', '--wide-inspect'])


if __name__ == '__main__': unittest.main()
