import io
import os
import pty
from pathlib import Path
import select
import socket
import sys
import tempfile
import termios
import threading
import tty
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from applebridge import parse_args
from adtpro_mode import (ACK, HIGH, ImageLibrary, LegacyV1Server,
                         ProtocolError, crc_ccitt_candidate, rle_candidate,
                         read_cstring, read_exact)
from serial_relay import relay_connection
from terminal_mode import run_terminal, DELAY
class FakeSerial:
    def __init__(self, read=b''):
        self.buf = io.BytesIO(read)
        self.out = bytearray()
    def read(self, n):
        return self.buf.read(n)
    def write(self, data):
        self.out.extend(data)
        return len(data)
    def flush(self):
        pass
class TestBridge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.img = self.root / 'TEST.DSK'
        self.img.write_bytes(bytes(range(256)) * 2)
        self.lib = ImageLibrary(self.root)
    def test_defaults_and_modes(self):
        self.assertEqual(parse_args([]).mode, 'terminal')
        self.assertEqual(parse_args([]).port, '/dev/ttyUSB0')
        self.assertEqual(parse_args(['--mode', 'adtpro']).mode, 'adtpro')
        self.assertFalse(parse_args([]).experimental_v1_get)
        self.assertEqual(parse_args(['--mode', 'relay']).listen, '127.0.0.1')
        self.assertEqual(DELAY, 0.018)
        self.assertTrue(callable(run_terminal))
    def test_size(self):
        ser = FakeSerial(bytes([HIGH('Z')]) + b'TEST.DSK\x00')
        LegacyV1Server(ser, self.lib).step()
        self.assertEqual(ser.out, b'\x01\x00\x00')
        ser = FakeSerial(bytes([HIGH('Z')]) + b'MISSING.DSK\x00')
        LegacyV1Server(ser, self.lib).step()
        self.assertEqual(ser.out, b'\x00\x00\x02')
    def test_ping_and_directory(self):
        ser = FakeSerial(bytes([HIGH('Y'), HIGH('D')]))
        obj = LegacyV1Server(ser, self.lib)
        obj.step()
        self.assertEqual(ser.out, b'')
        obj.step()
        self.assertEqual(ser.out, b'TEST.DSK\x00\x00')
    def test_cd(self):
        (self.root / 'other').mkdir()
        ser = FakeSerial(bytes([HIGH('C')])+b'other\x00'+bytes([HIGH('C')])+b'..\x00')
        obj = LegacyV1Server(ser, self.lib)
        obj.step()
        self.assertEqual(self.lib.cwd, self.root / 'other')
        obj.step()
        self.assertEqual(self.lib.cwd, self.root)
        self.assertEqual(ser.out, b'\x00\x00')
    def test_get_reject(self):
        ser = FakeSerial(bytes([HIGH('G')]) + b'TEST.DSK\x00')
        LegacyV1Server(ser, self.lib).step()
        self.assertEqual(ser.out, b'\x02')
    def test_path_and_symlink_security(self):
        self.assertIsNone(self.lib.image('../TEST.DSK'))
        self.assertIsNone(self.lib.image('/etc/passwd'))
        self.assertIsNone(self.lib.image('TEST.DSK/../TEST.DSK'))
        self.assertFalse(self.lib.change_directory('../'))
        (self.root / 'escape.dsk').symlink_to('/etc/passwd')
        self.assertIsNone(self.lib.image('escape.dsk'))
        (self.root / 'sub').mkdir()
        self.assertTrue(self.lib.change_directory('sub'))
        self.assertTrue(self.lib.change_directory('..'))
        self.assertFalse(self.lib.change_directory('..'))
        self.assertEqual(self.lib.cwd, self.root)
    def test_cstring_high_bit(self):
        ser = FakeSerial(bytes([ord(x) | 0x80 for x in 'TEST.DSK']) + b'\x00')
        self.assertEqual(read_cstring(ser), 'TEST.DSK')
    def test_synthetic_v1_get(self):
        # Simulates v1 ACK sequence; it cannot test compatibility with client.
        ack = b'\x06'
        ser = FakeSerial(ack + b'\x06\x00\x00\x02' + b'\x06\x00\x00\x01' + b'\x00')
        LegacyV1Server(ser, self.lib, experimental_get=True).get('TEST.DSK')
        self.assertTrue(ser.out.startswith(b'\x00\x00\x00\x02'))
        self.assertGreater(len(ser.out), 512)
    def test_byte_exact_and_timeout(self):
        ser = FakeSerial(b'xy')
        self.assertEqual(read_exact(ser, 2), b'xy')
        with self.assertRaises(ProtocolError):
            read_exact(ser, 1, timeout=0.001)
    def test_crc_candidate(self):
        self.assertEqual(crc_ccitt_candidate(b'123456789'), 0x31C3)
        self.assertEqual(rle_candidate(b'AAAA'), bytes((0x90, 0x41, 4)))
    def test_binary_transparency_of_relay(self):
        master, slave = pty.openpty()
        a, b = socket.socketpair()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        tty.setraw(slave)
        class FakePort:
            def fileno(self):
                return master
            def read(self, n):
                return os.read(master, n)
            def write(self, data):
                return os.write(master, data)
        worker = threading.Thread(target=relay_connection, args=(a, FakePort()), daemon=True)
        worker.start()
        pattern = b'\x00\r\n\x80\x90\xffABCDEFGHIJKLMNOPQRSTUVWXYZ'
        b.sendall(pattern)
        self.assertIn(slave, select.select([slave], [], [], 1)[0])
        self.assertEqual(os.read(slave, len(pattern)), pattern)
        os.write(slave, pattern)
        self.assertIn(b, select.select([b], [], [], 1)[0])
        self.assertEqual(b.recv(4096), pattern)
        b.shutdown(socket.SHUT_WR)
        worker.join(1)
        self.assertFalse(worker.is_alive())
    def test_relay_short_serial_writes_keep_all_binary_bytes(self):
        master, slave = pty.openpty()
        a, b = socket.socketpair()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        tty.setraw(slave)
        class PartialSerial:
            def fileno(self): return master
            def read(self, n): return os.read(master, n)
            def write(self, data): return os.write(master, data[:3])
        worker = threading.Thread(target=relay_connection, args=(a, PartialSerial()), daemon=True)
        worker.start()
        payload = bytes(range(256)) * 3
        b.sendall(payload)
        got = bytearray()
        until = __import__('time').monotonic() + 2
        while len(got) < len(payload) and __import__('time').monotonic() < until:
            if slave in select.select([slave], [], [], 0.1)[0]:
                got += os.read(slave, 4096)
        self.assertEqual(bytes(got), payload)
        b.shutdown(socket.SHUT_WR)
        worker.join(1)
        self.assertFalse(worker.is_alive())
if __name__ == '__main__':
    unittest.main()
