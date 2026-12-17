import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from wide_inspect import inspect_bytes, observed_frames, run_inspector
from applebridge import parse_args, main

FIXTURE = Path(__file__).resolve().parent.parent / 'fixtures' / 'apple2e-request-2026-12-16.hex'


def captured_bytes():
    return bytes.fromhex(' '.join(x for x in FIXTURE.read_text().splitlines() if not x.startswith('#')))


class PassiveWireTests(TestCase):
    def test_actual_capture_two_candidates_without_guessing_command(self):
        raw = captured_bytes()
        self.assertEqual(len(raw), 34)
        frames = observed_frames(raw)
        self.assertEqual([(f[0], f[1]) for f in frames], [(4, 15), (25, 3)])
        self.assertEqual(frames[0][2], b'\xc4\x0a')
        self.assertEqual(frames[1][2], b'\xcb\x09')
        self.assertEqual(frames[1][3], b'\x15\0\0')
        self.assertIn('APPLETERM.DSK', ' '.join(inspect_bytes(raw)))
        self.assertTrue(all('candidate' in x or 'hypothesis' in x or 'checksum-matched observed frame' in x for x in inspect_bytes(raw)))

    def test_bad_length_and_bad_xor_not_treated_as_valid(self):
        raw = captured_bytes()
        tampered = bytearray(raw)
        tampered[24] ^= 1
        self.assertEqual([x[0] for x in observed_frames(tampered)], [25])
        tampered = bytearray(raw)
        tampered[5:7] = b'\xff\xff'
        self.assertEqual([x[0] for x in observed_frames(tampered)], [25])

    def test_passive_capture_does_not_write_serial_or_clobber_file(self):
        raw = captured_bytes()
        devices = []
        class FakeSerial:
            def __init__(self, *args, **kwargs):
                devices.append(self)
                self.once = False
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, n):
                if not self.once:
                    self.once = True
                    return raw
                return b''
            def write(self, data):
                raise AssertionError('receive-only mode must never transmit')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'capture.bin'
            # Short deterministic fake clock: duration=1 ends after 3 checks.
            timer = iter([0.0, 0.1, 0.2, 1.2, 1.3])
            with patch('wide_inspect.time.monotonic', side_effect=lambda: next(timer, 1.4)):
                count = run_inspector('FAKE', 19200, output, 1, serial_factory=FakeSerial)
            self.assertEqual(count, len(raw))
            self.assertEqual(output.read_bytes(), raw)
            with self.assertRaises(FileExistsError):
                run_inspector('FAKE', 19200, output, 1, serial_factory=FakeSerial)
            self.assertEqual(len(devices), 1)

    def test_flags_preserve_terminal_default_and_disallow_conflicting_get(self):
        self.assertEqual(parse_args([]).mode, 'terminal')
        self.assertTrue(parse_args(['--mode', 'adtpro', '--wide-inspect']).wide_inspect)
        with self.assertRaisesRegex(SystemExit, 'requires --mode adtpro'):
            main(['--mode', 'adtpro', '--experimental-wide-get', '--wide-inspect'])
        with self.assertRaisesRegex(SystemExit, 'requires --mode adtpro'):
            main(['--wide-inspect'])
        with self.assertRaisesRegex(SystemExit, 'requires --wide-inspect'):
            main(['--capture-file', 'foo.bin'])
