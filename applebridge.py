#!/usr/bin/env python3
import os
import pty
import select
import serial
import subprocess
import time
import fcntl
import termios
import struct

PORT = "/dev/ttyUSB0"
BAUD = 1200
DELAY = 0.005

def main():
    ser = serial.Serial(
        PORT,
        BAUD,
        bytesize=8,
        parity="N",
        stopbits=1,
        timeout=0,
        rtscts=False,
        xonxoff=False
    )

    master, slave = pty.openpty()

    # Configure the virtual terminal
    winsize = struct.pack("HHHH", 24, 80, 0, 0)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, winsize)

    env = os.environ.copy()
    env["TERM"] = "dumb"
    env["COLUMNS"] = "40"
    env["LINES"] = "24"
    env["PS1"] = "APPLE-IIE> "
    shell = subprocess.Popen(
        ["/bin/bash", "--noprofile", "--norc", "-i"],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        start_new_session=True
    )

    os.close(slave)

    try:
        while shell.poll() is None:
            ready, _, _ = select.select([ser.fileno(), master], [], [], 0.1)

            if ser.fileno() in ready:
                data = ser.read(256)

                # Normalize Apple II high-bit ASCII
                cleaned = bytes(b & 0x7F for b in data)

                # Convert CR to newline
                cleaned = cleaned.replace(b"\r", b"\n")

                if cleaned:
                    os.write(master, cleaned)

            if master in ready:
                try:
                    data = os.read(master, 4096)
                except OSError:
                    break
                if data:
                    time.sleep(0.05)

                # Slowly transmit output to Apple IIe
                for byte in data:
                    ser.write(bytes([byte]))
                    ser.flush()
                    time.sleep(DELAY)
                # Slowly transmit output to Apple IIe
    finally:
        ser.close()
        os.close(master)
        if shell.poll() is None:
            shell.terminate()

if __name__ == "__main__":
    main()
