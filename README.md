# AppleBridge

A Python-based serial-to-Linux terminal gateway for vintage computers.

## Overview

AppleBridge allows vintage computers such as the Apple IIe to interact with modern Linux systems over RS-232 serial connections.

Originally developed and tested using:

- Apple IIe
- Apple Super Serial Card (slot 2)
- Raspberry Pi Zero W
- Sabrent PL2303 USB-to-RS232 adapter
- ASCII Express Professional 4.20
- Raspberry Pi OS Lite

## Features

- Bidirectional serial communication
- Apple II high-bit ASCII translation
- Interactive Linux Bash shell using a pseudo-terminal
- Configurable baud rate and output pacing
- 40/80-column terminal support
- Optional automatic startup using systemd
- SSH access to remote Linux systems

## Requirements

- Linux
- Python 3
- PySerial
- Compatible RS-232 serial interface

Install PySerial on Debian or Raspberry Pi OS:

    sudo apt install python3-serial

## Running

    python3 applebridge.py

The serial port, baud rate, and terminal settings are currently configured inside the Python script.

## Security

AppleBridge launches a Bash shell under the Linux account running the application.

It does not provide a separate login prompt or password authentication.

Only use it in trusted environments with controlled physical access.

## Current Status

Experimental but functional.

Known limitations:
- Some characters may be lost during serial transmission.
- Terminal emulation compatibility varies.
- Serial device configuration is currently hardcoded.
- No automatic serial reconnection handling.
