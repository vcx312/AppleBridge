"""Offline, hardware-free regression tests for the optional terminal display mode."""
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from display_filter import SmartDisplayFilter


class SmartDisplayTests(unittest.TestCase):
    @staticmethod
    def filter(data):
        obj = SmartDisplayFilter()
        return obj.feed(data) + obj.finish()

    def test_ansi_colors_bold_and_reset(self):
        self.assertEqual(self.filter(b'One \x1b[31mred\x1b[0m, \x1b[1;38;5;196mbold\x1b[0m!'),
                         b'One red, bold!')

    def test_split_every_byte_boundary(self):
        payload = (b'A\x1b[1;38;2;128;0;255m' + 'caf\u00e9 \u2192 \u2713'.encode('utf-8')
                   + b'\x1b[0m\r\nB')
        expected = b'Acafe -> OK\r\nB'
        self.assertEqual(self.filter(payload), expected)
        for split in range(len(payload) + 1):
            obj = SmartDisplayFilter()
            self.assertEqual(obj.feed(payload[:split]) + obj.feed(payload[split:]) + obj.finish(),
                             expected, msg=f'split at {split}')
        obj = SmartDisplayFilter()
        self.assertEqual(b''.join(obj.feed(bytes([b])) for b in payload) + obj.finish(), expected)

    def test_cursor_clear_osc_and_dcs_not_leaked(self):
        self.assertEqual(self.filter(b'1\x1b[2J\x1b[H2\x1b]0;Title\x07'
                                     b'3\x1b]8;;https://example.org\x1b\\link\x1b]8;;\x1b\\'
                                     b'\x1bPsecret\x1b\\4'), b'123link4')

    def test_eight_bit_utf8_ansi_controls(self):
        self.assertEqual(self.filter('A\u009b31mB\u009dtitle\u009cC'.encode('utf-8')), b'ABC')

    def test_split_escape_and_osc(self):
        obj = SmartDisplayFilter()
        self.assertEqual(obj.feed(b'ABC\x1b[3'), b'ABC')
        self.assertEqual(obj.feed(b'1mRED\x1b]0;secret'), b'RED')
        self.assertEqual(obj.feed(b'\x1b'), b'')
        self.assertEqual(obj.feed(b'\\DONE'), b'DONE')

    def test_border_unicode_and_smart_symbols(self):
        self.assertEqual(self.filter('┌──┐\n│✓ │\n└──┘ → … ✗'.encode()),
                         b'+--+\n|OK |\n+--+ -> ... X')

    def test_accents_and_invalid_utf8(self):
        self.assertEqual(self.filter('piñata naïve'.encode()), b'pinata naive')
        self.assertEqual(self.filter(b'A\xffB'), b'A?B')
        obj = SmartDisplayFilter()
        self.assertEqual(obj.feed(b'X\xe2'), b'X')
        self.assertEqual(obj.finish(), b'?')

    def test_pure_ascii_shell_controls_preserved(self):
        data = b'APPLE-IIE> ls\r\nfile\tname\b \b\fNext\r\n'
        self.assertEqual(self.filter(data), data)

    def test_malformed_and_truncated_sequences(self):
        self.assertEqual(self.filter(b'a\x1b[31'), b'a')
        self.assertEqual(self.filter(b'a\x1b]0;unfinished'), b'a')
        self.assertEqual(self.filter(b'a\x1b(0b'), b'ab')
        self.assertEqual(self.filter(b'a\x00\x07\x7fb'), b'ab')

    def test_large_serial_chunk_and_same_output(self):
        plain = (b'1234567890\r\n' * 400)
        self.assertEqual(self.filter(plain), plain)
        self.assertEqual(len(self.filter(plain)), len(plain))

    def test_feed_requires_bytes(self):
        with self.assertRaises(TypeError):
            SmartDisplayFilter().feed('hello')


if __name__ == '__main__':
    unittest.main()
