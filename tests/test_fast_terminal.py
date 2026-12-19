import os
import pathlib
import socket
import sys
import threading
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from fast_terminal import DisplayFilter, Settings, bridge_loop, parse_args

class DisplayTests(unittest.TestCase):
    def test_strips_ansi_across_chunks(self):
        f = DisplayFilter('plain')
        self.assertEqual(f.feed(b'hi\x1b[31'), b'hi')
        self.assertEqual(f.feed(b'mred\x1b[0m\r\n'), b'red\r\n')

    def test_strips_osc(self):
        f = DisplayFilter('plain')
        self.assertEqual(f.feed(b'x\x1b]0;title\x1b\\y'), b'xy')

    def test_monochrome_toggle(self):
        f = DisplayFilter('mono')
        self.assertEqual(f.feed(b'\x1b[1mB\x1b[0mN'), b'\x0fB\x0eN')

    def test_sgr_reset_across_chunks(self):
        f = DisplayFilter('mono')
        self.assertEqual(f.feed(b'\x1b[31mred'), b'\x0fred')
        self.assertEqual(f.feed(b'\x1b[39mnormal'), b'\x0enormal')

    def test_unknown_controls_not_sent(self):
        f = DisplayFilter('plain')
        self.assertEqual(f.feed(b'a\x00\x07\x1b[2Jb'), b'ab')

    def test_parse_profiles(self):
        _, s = parse_args(['--profile', 'safe'])
        self.assertEqual((s.baud, s.char_delay), (1200, .018))
        _, s = parse_args(['--profile', 'adaptive', '--line-gap', '0.09'])
        self.assertEqual((s.baud, s.char_delay, s.line_gap), (1200, .012, .09))

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.client, self.bridge_serial = socket.socketpair()
        self.master, self.slave = os.openpty()
        # Use raw slave output so PTY ONLCR cannot turn LF into CRLF in pacing tests.
        import tty
        tty.setraw(self.slave)
        self.stop = threading.Event()
        self.events = []

    def tearDown(self):
        self.stop.set()
        if hasattr(self, 'thread'):
            self.thread.join(timeout=3)
            self.assertFalse(self.thread.is_alive(), 'bridge failed to terminate')
        self.client.close()
        self.bridge_serial.close()
        os.close(self.master)
        os.close(self.slave)

    def start(self, settings):
        self.thread = threading.Thread(target=bridge_loop,
            args=(self.bridge_serial.fileno(), self.master, settings),
            kwargs={'stop': self.stop.is_set, 'on_flow': self.events.append}, daemon=True)
        self.thread.start()

    def recv(self, n, timeout=2):
        self.client.settimeout(timeout)
        buf = bytearray()
        while len(buf) < n:
            buf.extend(self.client.recv(n-len(buf)))
        return bytes(buf)

    def test_terminal_output_and_input(self):
        self.start(Settings(baud=9600, char_delay=0))
        os.write(self.slave, b'HELLO')
        self.assertEqual(self.recv(5), b'HELLO')
        self.client.send(b'abc\r')
        # PTY raw mode receives the normalized LF directly.
        import select
        r,_,_ = select.select([self.slave],[],[],2)
        self.assertTrue(r)
        self.assertEqual(os.read(self.slave, 10), b'abc\n')

    def test_paced_transmission(self):
        self.start(Settings(baud=1200, char_delay=.018))
        start = time.monotonic()
        os.write(self.slave, b'ABC')
        self.assertEqual(self.recv(3), b'ABC')
        self.assertGreaterEqual(time.monotonic() - start, .04)

    def test_xoff_xon_high_bit(self):
        self.start(Settings(baud=9600, char_delay=.02))
        self.client.send(b'\x93')
        time.sleep(.05)
        os.write(self.slave, b'ABC')
        self.client.settimeout(.10)
        with self.assertRaises(socket.timeout): self.client.recv(1)
        self.client.send(b'\x91')
        self.assertEqual(self.recv(3), b'ABC')
        self.assertEqual(self.events, ['XOFF', 'XON'])

    def test_line_gap(self):
        self.start(Settings(baud=9600, char_delay=0, line_gap=.1))
        os.write(self.slave, b'A\nB')
        t0 = time.monotonic()
        self.assertEqual(self.recv(3), b'A\nB')
        self.assertGreaterEqual(time.monotonic() - t0, .085)

    def test_keyboard_midstream(self):
        self.start(Settings(baud=1200, char_delay=.03))
        os.write(self.slave, b'X'*120)
        self.assertEqual(self.recv(1), b'X')
        self.client.send(b'abc\r')
        import select
        r,_,_ = select.select([self.slave],[],[],.5)
        self.assertTrue(r, 'keyboard blocked behind a slow transmit queue')
        self.assertEqual(os.read(self.slave, 10), b'abc\n')

    def test_control_c_discards_queued_text(self):
        self.start(Settings(baud=1200, char_delay=.05))
        os.write(self.slave, b'X'*70)
        self.assertEqual(self.recv(1), b'X')
        self.client.send(b'\x03')
        time.sleep(.15)
        self.client.settimeout(.15)
        # Race permits at most one already-scheduled byte, but not a long stale queue.
        try: leftover = self.client.recv(100)
        except socket.timeout: leftover = b''
        self.assertLessEqual(len(leftover), 1, leftover)

if __name__ == '__main__': unittest.main()
