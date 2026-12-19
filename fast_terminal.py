#!/usr/bin/env python3
"""Standalone AppleBridge experimental paced serial <-> Linux PTY terminal.

This does NOT replace the ADTPro server or the production service.
Requires pyserial on the Raspberry Pi.
"""
from __future__ import annotations

import argparse
import collections
import errno
import fcntl
import os
import pty
import select
import signal
import struct
import sys
import termios
import time
from dataclasses import dataclass

PROFILES = {
    # byte gap is time AFTER the 10-bit UART frame, preserving historical flush+sleep.
    'safe': (1200, .018, .0),
    'adaptive': (1200, .012, .060),
    'fast2400': (2400, .004, .060),
    'fast4800': (4800, .004, .060),
}

@dataclass(frozen=True)
class Settings:
    baud: int = 1200
    char_delay: float = .018
    line_gap: float = .0
    display: str = 'plain'
    max_queue: int = 4096
    flow_log: bool = False
    # Should the bridge interpret incoming XON/XOFF (only useful if Apple sends them)?
    xonxoff: bool = True

class DisplayFilter:
    """Drop terminal control sequences without dumping escape garbage onto Apple.

    'mono' emits experimental ASCII Express SO/SI control bytes for inverse video.
    This is NOT confirmed on physical IIe hardware. Use 'plain' by default.
    """
    def __init__(self, mode='plain'):
        self.mode = mode
        self.state = 'text'
        self.csi = bytearray()
        self.inverse = False
        self.bold = False
        self.reverse = False
        self.fg = None

    def _sgr(self, param):
        if self.mode != 'mono':
            return b''
        for n in (param.split(';') if param else ['0']):
            try: code = int(n or '0')
            except ValueError: continue
            if code == 0:
                self.bold = self.reverse = False
                self.fg = None
            elif code == 1: self.bold = True
            elif code == 22: self.bold = False
            elif code == 7: self.reverse = True
            elif code == 27: self.reverse = False
            elif 30 <= code <= 37: self.fg = code
            elif 90 <= code <= 97: self.fg = code
            elif code == 39: self.fg = None
        active = self.bold or self.reverse or self.fg in {31, 33, 35, 91, 93, 95}
        if active != self.inverse:
            self.inverse = active
            return b'\x0f' if active else b'\x0e'
        return b''

    def feed(self, data: bytes) -> bytes:
        out = bytearray()
        for c in data:
            if self.state == 'text':
                if c == 0x1b: self.state = 'esc'
                elif c in (0x08, 0x09, 0x0a, 0x0d) or 0x20 <= c <= 0x7e:
                    out.append(c)
                elif c >= 0x80:  # passthrough high-bit ASCII as 7-bit
                    v = c & 0x7f
                    if 0x20 <= v <= 0x7e: out.append(v)
            elif self.state == 'esc':
                if c == ord('['):
                    self.state = 'csi'
                    self.csi.clear()
                elif c == ord(']'): self.state = 'osc'
                elif c in (ord('P'), ord('^'), ord('_')): self.state = 'osc'
                else: self.state = 'text'
            elif self.state == 'csi':
                if 0x40 <= c <= 0x7e:
                    if c == ord('m'): out.extend(self._sgr(self.csi.decode('ascii', 'ignore')))
                    self.state = 'text'
                elif len(self.csi) < 128: self.csi.append(c)
                else: self.state = 'text'
            elif self.state == 'osc':
                if c == 0x07: self.state = 'text'
                elif c == 0x1b: self.state = 'osc_esc'
            elif self.state == 'osc_esc':
                self.state = 'text' if c == ord('\\') else 'osc'
        return bytes(out)


def _write_pending(fd, pending):
    if not pending: return
    try:
        n = os.write(fd, pending)
        if n: del pending[:n]
    except (BlockingIOError, InterruptedError): pass


def bridge_loop(serial_fd, master, settings: Settings, *, stop=lambda: False, on_flow=None):
    """Single event loop; limits output queue, receives keys amid long outputs.

    Rate is one byte per (10 UART bit-times + char_delay), plus newline gap.
    Uses nonblocking file descriptors; no serial.flush() in the paced loop.
    """
    os.set_blocking(serial_fd, False)
    os.set_blocking(master, False)
    outgoing = collections.deque()
    key_buf = bytearray()
    parser = DisplayFilter(settings.display)
    paused = False
    pty_open = True
    next_tx = 0.0
    interval = 10.0 / settings.baud + settings.char_delay
    while not stop() and (pty_open or outgoing):
        now = time.monotonic()
        can_read_shell = pty_open and len(outgoing) <= settings.max_queue - 1024
        readers = [serial_fd] if len(key_buf) < 4096 else []
        if can_read_shell: readers.append(master)
        writers = [master] if key_buf and pty_open else []
        due = bool(outgoing) and not paused and now >= next_tx
        if due: writers.append(serial_fd)
        timeout = .05
        if outgoing and not paused and not due:
            timeout = max(0.0, min(.05, next_tx - now))
        ready, writable, _ = select.select(readers, writers, [], timeout)
        # Handle keyboard before output so Ctrl-C and XOFF are timely.
        if serial_fd in ready:
            try:
                data = os.read(serial_fd, 256)
                if not data: raise ConnectionError('serial connection closed')
            except BlockingIOError:
                data = b''
            for c in data:
                key = c & 0x7f
                if settings.xonxoff and key in (0x11, 0x13):
                    new_pause = key == 0x13
                    if paused != new_pause:
                        paused = new_pause
                        if on_flow: on_flow('XOFF' if paused else 'XON')
                    continue
                if key == 0x03:  # Ctrl-C: throw away unsent stale display text
                    outgoing.clear()
                    parser = DisplayFilter(settings.display)
                    # Drain already-generated stale shell output, then signal shell.
                    if pty_open:
                        while True:
                            try:
                                if not os.read(master, 4096): break
                            except (BlockingIOError, OSError): break
                    next_tx = time.monotonic()
                key_buf.append(0x0a if key == 0x0d else key)
        if master in writable:
            try: _write_pending(master, key_buf)
            except OSError: pty_open = False
        if master in ready:
            try:
                raw = os.read(master, min(1024, settings.max_queue - len(outgoing)))
                if not raw: pty_open = False
                else: outgoing.extend(parser.feed(raw))
            except BlockingIOError: pass
            except OSError as e:
                if e.errno == errno.EIO: pty_open = False
                else: raise
        if serial_fd in writable and outgoing and not paused:
            try:
                written = os.write(serial_fd, bytes((outgoing[0],)))
                if written:
                    c = outgoing.popleft()
                    now = time.monotonic()
                    next_tx = max(next_tx, now) + interval + (settings.line_gap if c == 0x0a else 0.)
            except (BlockingIOError, InterruptedError): pass
    return len(outgoing)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', default=os.getenv('APPLEBRIDGE_PORT', '/dev/ttyUSB0'), help='Pi serial device, preferably /dev/serial/by-id/...')
    p.add_argument('--profile', choices=PROFILES, default='safe')
    p.add_argument('--baud', type=int, help='override baud; set Apple terminal to SAME rate')
    p.add_argument('--char-delay', type=float, help='seconds after each UART frame')
    p.add_argument('--line-gap', type=float, help='additional seconds after LF')
    p.add_argument('--display', choices=('plain', 'mono'), default='plain', help='mono is hardware-unverified')
    p.add_argument('--no-xonxoff', action='store_true')
    p.add_argument('--flow-log', action='store_true', help='show detected XON/XOFF on SSH console')
    p.add_argument('--shell', default='/bin/bash', help='shell to start on Pi')
    args = p.parse_args(argv)
    baud, char_delay, line_gap = PROFILES[args.profile]
    if args.baud is not None: baud = args.baud
    if args.char_delay is not None: char_delay = args.char_delay
    if args.line_gap is not None: line_gap = args.line_gap
    if baud not in (300, 600, 1200, 2400, 4800, 9600, 19200): p.error('unsupported baud')
    if not 0 <= char_delay <= 2 or not 0 <= line_gap <= 2: p.error('delays must be 0..2 seconds')
    return args, Settings(baud, char_delay, line_gap, args.display, flow_log=args.flow_log, xonxoff=not args.no_xonxoff)


def main(argv=None):
    args, settings = parse_args(argv)
    try: import serial
    except ImportError:
        print('Missing pyserial: sudo apt install python3-serial', file=sys.stderr)
        return 2
    print(f'FastTerminal {args.profile}: {args.port} @ {settings.baud}, '
          f'post-character {settings.char_delay*1000:g}ms, line gap {settings.line_gap*1000:g}ms. '
          'Press Ctrl-C on SSH console to stop.', flush=True)
    if settings.display == 'mono': print('WARNING: inverse-video control bytes NOT hardware verified.', flush=True)
    try:
        ser = serial.Serial(args.port, settings.baud, timeout=0, write_timeout=0,
                            rtscts=False, xonxoff=False, exclusive=True)
    except (OSError, serial.SerialException) as e:
        print(f'Cannot open {args.port}: {e}', file=sys.stderr)
        return 1
    pid = None
    master = None
    try:
        pid, master = pty.fork()
        if pid == 0:
            env = os.environ.copy()
            env.update(TERM='dumb', COLUMNS='80', LINES='24', PS1='APPLE-IIE> ')
            os.execve(args.shell, [args.shell, '--noprofile', '--norc', '-i'], env)
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
        running = True
        def shutdown(sig, frame):
            nonlocal running
            running = False
        prev_int = signal.signal(signal.SIGINT, shutdown)
        prev_term = signal.signal(signal.SIGTERM, shutdown)
        try:
            bridge_loop(ser.fileno(), master, settings, stop=lambda: not running,
                        on_flow=(lambda v: print(f'Apple sent {v}', file=sys.stderr, flush=True)) if args.flow_log else None)
        finally:
            signal.signal(signal.SIGINT, prev_int)
            signal.signal(signal.SIGTERM, prev_term)
    except (OSError, ConnectionError) as e:
        print(f'Bridge stopped: {e}', file=sys.stderr)
        return 1
    finally:
        ser.close()
        if master is not None: os.close(master)
        if pid and pid > 0:
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError: pass
            try: os.waitpid(pid, 0)
            except ChildProcessError: pass
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
