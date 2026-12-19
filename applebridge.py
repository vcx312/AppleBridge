#!/usr/bin/env python3
"""AppleBridge -- terminal is the unchanged default; ADTPro is an opt-in mode."""
import argparse
import logging
from pathlib import Path
from terminal_mode import run_terminal
from adtpro_mode import run_adtpro
from serial_relay import run_relay
from wide_inspect import run_inspector, decode_file
from wide_mode import run_wide
def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Apple IIe serial bridge / experimental ADTPro server')
    p.add_argument('--mode', choices=('terminal', 'adtpro', 'relay'), default='terminal',
                   help='terminal: original default; adtpro: v1 prototype; relay: raw port to official server')
    p.add_argument('--smart-display', action='store_true',
                   help='optional ANSI/UTF-8 to ASCII filtering in terminal mode only')
    p.add_argument('--port', default='/dev/ttyUSB0')
    p.add_argument('--baud', type=int, default=None,
                   help='defaults: 1200 terminal / 19200 ADTPro; must match Apple IIe')
    p.add_argument('--disks', type=Path, default=Path.home() / 'adtpro-disks')
    p.add_argument('--experimental-v1-get', action='store_true',
                   help='ENABLE UNVERIFIED v1 disk data transfer (not validated against 2.1.0)')
    p.add_argument('--experimental-wide-get', action='store_true',
                   help='Opt in to development ADTPro 2.1.0 Wide AS disk transfer (scratch floppy only)')
    p.add_argument('--wide-inspect', action='store_true',
                   help='receive-only ADTPro capture; never sends serial data')
    p.add_argument('--capture-file', type=Path, default=None,
                   help='new raw binary capture file (will not overwrite)')
    p.add_argument('--decode-capture', type=Path, default=None,
                   help='offline inspect a saved binary capture; no serial port opened')
    p.add_argument('--capture-seconds', type=int, default=60,
                   help='passive capture duration, 1 to 3600 seconds (default 60)')
    p.add_argument('--listen', default='127.0.0.1',
                   help='relay TCP bind address; default loopback (for SSH forwarding)')
    p.add_argument('--tcp-port', type=int, default=5000,
                   help='relay TCP port, default 5000')
    p.add_argument('--allow-host',
                   help='relay: only accept this desktop IP (127.0.0.1 when SSH forwarded)')
    p.add_argument('--log-level', choices=('DEBUG', 'INFO', 'WARNING', 'ERROR'), default='INFO')
    return p.parse_args(argv)
def main(argv=None):
    a = parse_args(argv)
    if a.smart_display and a.mode != 'terminal':
        raise SystemExit('--smart-display requires --mode terminal')
    if a.baud is not None and not (300 <= a.baud <= 115200):
        raise SystemExit('baud must be between 300 and 115200')
    if not 1 <= a.tcp_port <= 65535:
        raise SystemExit('TCP port must be between 1 and 65535')
    logging.basicConfig(level=getattr(logging, a.log_level), format='%(asctime)s %(levelname)s %(message)s')
    if a.decode_capture is not None:
        if a.wide_inspect or a.experimental_wide_get or a.experimental_v1_get or a.mode != 'adtpro' or a.capture_file:
            raise SystemExit('--decode-capture requires --mode adtpro without capture/transfer flags')
        decode_file(a.decode_capture)
        return
    if a.wide_inspect and (a.mode != 'adtpro' or a.experimental_v1_get or a.experimental_wide_get):
        raise SystemExit('--wide-inspect requires --mode adtpro and no other experimental option')
    if a.capture_file is not None and not a.wide_inspect:
        raise SystemExit('--capture-file requires --wide-inspect')
    if not 1 <= a.capture_seconds <= 3600:
        raise SystemExit('--capture-seconds must be 1..3600')
    if a.experimental_wide_get and (a.mode != 'adtpro' or a.wide_inspect or a.experimental_v1_get):
        raise SystemExit('--experimental-wide-get requires --mode adtpro without other transfer options')
    if a.experimental_wide_get:
        run_wide(a.port, a.baud or 19200, a.disks)
        return
    if a.mode == 'terminal':
        run_terminal(a.port, a.baud or 1200, smart_display=a.smart_display)
    elif a.mode == 'adtpro':
        if a.wide_inspect:
            run_inspector(a.port, a.baud or 19200, a.capture_file, a.capture_seconds)
        else:
            run_adtpro(a.port, a.baud or 19200, a.disks, a.experimental_v1_get)
    else:
        if not a.allow_host:
            raise SystemExit('relay mode requires --allow-host (use 127.0.0.1 for SSH forwarding)')
        run_relay(a.port, a.baud or 19200, a.listen, a.tcp_port, a.allow_host)
if __name__ == '__main__':
    main()
