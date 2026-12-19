"""Optional streaming ANSI/UTF-8 -> plain ASCII for Apple IIe ASCII Express.

This is deliberately *not* a VT100 emulator. ANSI formatting and cursor
commands are discarded, not translated into unverified Apple IIe controls.
Use only on the terminal PTY output; never on ADTPro binary data.
"""

from __future__ import annotations

import codecs
import sys
import unicodedata

# Prefer ASCII equivalents that fit the display; avoid multi-byte UTF-8 on wire.
ASCII_MAP = {
    '\u2190': '<-', '\u2192': '->', '\u2191': '^', '\u2193': 'v',
    '\u21d0': '<=', '\u21d2': '=>', '\u2713': 'OK', '\u2714': 'OK',
    '\u2717': 'X', '\u2718': 'X', '\u2022': '*', '\u00b7': '.',
    '\u2026': '...', '\u2014': '--', '\u2013': '-', '\u2212': '-',
    '\u2018': "'", '\u2019': "'", '\u201c': '"', '\u201d': '"',
    '\u00a0': ' ', '\u00d7': 'x', '\u00f7': '/', '\u2264': '<=',
    '\u2265': '>=', '\u2260': '!=', '\u00b0': ' deg', '\u00b1': '+/-',
    '\u2500': '-', '\u2501': '-', '\u2502': '|', '\u2503': '|',
    '\u250c': '+', '\u2510': '+', '\u2514': '+', '\u2518': '+',
    '\u251c': '+', '\u2524': '+', '\u252c': '+', '\u2534': '+',
    '\u253c': '+', '\u2550': '=', '\u2551': '|', '\u2554': '+',
    '\u2557': '+', '\u255a': '+', '\u255d': '+', '\u256c': '+',
    '\u2588': '#', '\u2580': '#', '\u2584': '#', '\u2591': '.',
    '\u2592': ':', '\u2593': '#', '\u25cf': '*', '\u25cb': 'o',
    '\u25a0': '#', '\u25a1': '[]', '\ufffd': '?',
}


def apple_ascii(char: str) -> str:
    """Return printable ASCII for one Unicode character, or allowed control."""
    if char in ('\r', '\n', '\t', '\b', '\f'):
        return char
    if ' ' <= char <= '~':
        return char
    if char in ASCII_MAP:
        return ASCII_MAP[char]
    if ord(char) < 32 or 0x7f <= ord(char) < 0xa0:
        return ''  # Keep arbitrary control bytes off the Apple display.
    normalized = unicodedata.normalize('NFKD', char)
    translated = ''.join(c for c in normalized if ' ' <= c <= '~')
    return translated or '?'


class SmartDisplayFilter:
    """State persists across arbitrary os.read() chunk boundaries.

    The parser removes CSI (including SGR), OSC, DCS/PM/APC/SOS, and
    single-character ESC controls. It never tries to move an ASCII Express
    cursor. Terminal width is controlled by the PTY settings, not truncation.
    """

    def __init__(self):
        self._decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
        self._state = 'text'

    def feed(self, chunk: bytes) -> bytes:
        if not isinstance(chunk, bytes):
            raise TypeError('feed expects bytes')
        return self._process(self._decoder.decode(chunk))

    def finish(self) -> bytes:
        """Flush incomplete UTF-8 at end-of-stream; discard incomplete ANSI."""
        result = self._process(self._decoder.decode(b'', final=True))
        self._state = 'text'
        return result

    def _process(self, text: str) -> bytes:
        result = []
        for char in text:
            state = self._state
            if state == 'text':
                if char == '\x1b':
                    self._state = 'escape'
                elif char == '\x9b':
                    self._state = 'csi'
                elif char == '\x9d':
                    self._state = 'osc'
                elif char in ('\x90', '\x98', '\x9e', '\x9f'):
                    self._state = 'string'
                else:
                    result.append(apple_ascii(char))
            elif state == 'escape':
                if char == '[':
                    self._state = 'csi'
                elif char == ']':
                    self._state = 'osc'
                elif char in 'PX^_':
                    self._state = 'string'
                elif char == '\x1b':
                    self._state = 'escape'
                elif char in '()*+-./':
                    # Designate character set: ESC ( B etc.
                    self._state = 'charset'
                else:
                    # Includes ESC D, ESC E, ESC M, ESC 7, ESC 8.
                    self._state = 'text'
            elif state == 'charset':
                self._state = 'text'
            elif state == 'csi':
                # CSI parameter/intermediate bytes 0x20-0x3f, final 0x40-0x7e.
                if '@' <= char <= '~':
                    self._state = 'text'
                elif not (' ' <= char <= '?'):
                    # Malformed CSI: suppress, then resync at next normal text.
                    self._state = 'escape' if char == '\x1b' else 'text'
            elif state in ('osc', 'string'):
                if char == '\x1b':
                    self._state = 'osc_esc' if state == 'osc' else 'string_esc'
                elif (state == 'osc' and char == '\x07') or char == '\x9c':
                    self._state = 'text'
            elif state in ('osc_esc', 'string_esc'):
                if char == '\\':
                    self._state = 'text'  # ESC backslash (ST)
                elif char != '\x1b':
                    self._state = 'osc' if state == 'osc_esc' else 'string'
        return ''.join(result).encode('ascii')


def _cli(argv):
    if argv == ['--demo']:
        sample = (b'\x1b[1;31mAPPLEBRIDGE\x1b[0m  \xe2\x9c\x93  \xe2\x94\x82 CPU \xe2\x86\x92 ARM\r\n'
                  b'\x1b]0;Fastfetch\x07\x1b[32mMemory\x1b[0m: 256 MiB\r\n')
        print(SmartDisplayFilter().feed(sample).decode('ascii'), end='')
    elif argv == ['--stdin']:
        obj = SmartDisplayFilter()
        while True:
            data = sys.stdin.buffer.read(4096)
            if not data:
                break
            sys.stdout.buffer.write(obj.feed(data))
        sys.stdout.buffer.write(obj.finish())
        sys.stdout.buffer.flush()
    else:
        raise SystemExit('Usage: python3 display_filter.py --demo | --stdin')


if __name__ == '__main__':
    _cli(sys.argv[1:])
