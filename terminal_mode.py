"""Preserved behavior from Eric's uploaded applebridge.py.
This is intentionally independent of ADTPro; no mode switching inside a live PTY.
"""
import os
import pty
import select
import subprocess
import time
import fcntl
import termios
import struct
from display_filter import SmartDisplayFilter
DELAY = 0.018
def run_terminal(port='/dev/ttyUSB0', baud=1200, smart_display=False):
    import serial
    display = SmartDisplayFilter() if smart_display else None
    ser = serial.Serial(port, baud, bytesize=8, parity='N', stopbits=1,
                        timeout=0, rtscts=False, xonxoff=False)
    master = slave = None
    shell = None
    try:
        master, slave = pty.openpty()
        # Use matching 24x80 PTY and shell environment.
        winsize = struct.pack('HHHH', 24, 80, 0, 0)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, winsize)
        env = os.environ.copy()
        env['TERM'] = 'dumb'
        env['COLUMNS'] = '80'
        env['LINES'] = '24'
        env['PS1'] = 'APPLE-IIE> '
        shell = subprocess.Popen(['/bin/bash', '--noprofile', '--norc', '-i'],
                                 stdin=slave, stdout=slave, stderr=slave,
                                 env=env, start_new_session=True)
        os.close(slave)
        slave = None
        while shell.poll() is None:
            ready, _, _ = select.select([ser.fileno(), master], [], [], 0.1)
            if ser.fileno() in ready:
                data = ser.read(256)
                cleaned = bytes(b & 0x7F for b in data).replace(b'\r', b'\n')
                if cleaned:
                    os.write(master, cleaned)
            if master in ready:
                try:
                    data = os.read(master, 4096)
                except OSError:
                    break
                if display is not None:
                    data = display.feed(data)
                if data:
                    time.sleep(0.05)
                for byte in data:
                    ser.write(bytes([byte]))
                    ser.flush()
                    time.sleep(DELAY)
    finally:
        ser.close()
        if slave is not None:
            os.close(slave)
        if master is not None:
            os.close(master)
        if shell is not None and shell.poll() is None:
            shell.terminate()
