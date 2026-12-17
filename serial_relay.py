"""Transparent raw serial <-> single TCP peer gateway for the *official* ADTPro server.
This mode uses no Java on Raspberry Pi, and delegates all disk-protocol framing
and file operations to a real ADTPro server on a desktop machine. It is not
an independent ADTPro protocol implementation.
"""
import ipaddress
import logging
import select
import socket
LOG = logging.getLogger(__name__)
def relay_connection(client, ser, stop=None):
    """Move bytes without high-bit stripping, newline conversion or pacing.
    The serial port is *always* the one already owned exclusively by this mode.
    On EOF/disconnect the function returns; a caller may accept another client.
    """
    while stop is None or not stop():
        ready, _, _ = select.select([client, ser.fileno()], [], [], 0.2)
        if client in ready:
            chunk = client.recv(4096)
            if not chunk:
                break
            # Serial.write() is allowed to return a short count. Dropping a
            # suffix corrupts a binary transfer even when TCP was lossless.
            written = 0
            while written < len(chunk):
                count = ser.write(chunk[written:])
                if count is None or count <= 0:
                    raise OSError('serial relay write made no progress')
                written += count
        if ser.fileno() in ready:
            data = ser.read(4096)
            if data:
                client.sendall(data)
def run_relay(port, baud, listen, tcp_port, allow_host):
    import serial
    if not allow_host:
        raise ValueError('relay mode requires an explicitly allowed desktop IP address')
    allowed = ipaddress.ip_address(allow_host)
    with serial.Serial(port, baud, bytesize=8, parity='N', stopbits=1,
                       timeout=0, write_timeout=10, rtscts=False, xonxoff=False) as ser:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((listen, tcp_port))
            listener.listen(1)
            LOG.info('ADTPro relay %s:%d <-> %s @ %d; only %s accepted',
                     listen, tcp_port, port, baud, allowed)
            while True:
                with listener.accept()[0] as client:
                    peer = ipaddress.ip_address(client.getpeername()[0])
                    if peer != allowed:
                        LOG.warning('Rejecting unapproved desktop %s', peer)
                        continue
                    LOG.info('Official ADTPro peer connected: %s', peer)
                    try:
                        relay_connection(client, ser)
                    except (ConnectionError, OSError) as error:
                        LOG.warning('ADTPro relay disconnected: %s', error)
                    LOG.info('ADTPro relay peer disconnected')
