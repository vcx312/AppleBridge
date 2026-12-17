     _______________________________________
    |                                       |
    |  APPLEBRIDGE v0.1                     |
    |  -----------------------------------  |
    |                                       |
    |  APPLE IIe  <------->  LINUX          |
    |                                       |
    |  6502 MEETS THE 21ST CENTURY         |
    |                                       |
    |  ] RUN THE FUTURE                     |
    |                                       |
    |_______________________________________|

       1980s HARDWARE. MODERN SOFTWARE.
            ONE VERY STUBBORN CABLE.

Turning a 40-year-old computer into a modern Linux terminal.

AppleBridge is an experimental Python-based serial-to-Linux terminal gateway that allows vintage computers, including the Apple IIe, to interact with modern Linux systems.

It uses an RS-232 connection, a Raspberry Pi, and a little Python magic to bridge two very different generations of computing.

And yes, you can play Zork on it.
🚀 The Project

What happens when you connect an Apple IIe to a Raspberry Pi Zero W and try to use it as a modern Linux terminal?

Apparently, you spend several hours troubleshooting serial communication, learning about character encoding, and accidentally developing your own application.

AppleBridge started as a simple experiment:

Could an Apple IIe become a usable terminal for a modern Ubuntu Linux server?

The answer turned out to be yes.

The solution involved writing a Python application that translates serial input, creates a Linux pseudo-terminal, launches Bash, and sends output back to the Apple IIe.

The result is a functioning interactive Linux terminal running through vintage Apple hardware.

No modifications to the Apple IIe itself are required.
🖥️ The Hardware

The original AppleBridge prototype uses:

    Apple IIe
    Apple Super Serial Card in slot 2
    Sabrent PL2303 USB-to-RS232 adapter
    Raspberry Pi Zero W
    Raspberry Pi OS Lite
    Apple ColorSync display
    ASCII Express Professional 4.20
    A modern Ubuntu Linux server


Connection Architecture
```text

+-------------------------+
|        APPLE IIe        |
|                         |
|   ASCII Express 4.20    |
+------------+------------+
             |
             | Super Serial Card
             | RS-232
             |
+------------v------------+
|   USB-to-RS232 Adapter  |
|      PL2303 Chipset     |
+------------+------------+
             |
             | USB
             |
+------------v------------+
|   RASPBERRY PI ZERO W   |
|                         |
|     applebridge.py      |
|           |             |
|       Linux PTY         |
|           |             |
|          Bash           |
+------------+------------+
             |
             | Wi-Fi / SSH
             |
+------------v------------+
|      UBUNTU LINUX       |
|                         |
|   Modern Applications   |
|   Terminal Games        |
|   System Administration |
+-------------------------+

```
The Apple IIe acts as the keyboard and display.

The Raspberry Pi executes Linux commands and handles serial communication.

The Ubuntu server can be accessed through SSH from the Pi's shell.
⚙️ How AppleBridge Works

AppleBridge is not technically a terminal emulator.

It is a serial-to-POSIX pseudo-terminal gateway.

The terminal emulation itself is handled by software running on the vintage computer, such as ASCII Express.

AppleBridge provides the missing connection between that software and a modern Linux environment.
1. Serial Communication

AppleBridge uses PySerial to communicate with a USB-to-RS232 adapter.

The prototype was developed using:

    Serial device: /dev/ttyUSB0
    Baud rate: 1200
    Data bits: 8
    Parity: None
    Stop bits: 1

Higher baud rates are planned for testing.
2. The Apple IIe Character Encoding Surprise

One of the most interesting discoveries during development involved how the Apple IIe represented characters.

During debugging, we captured serial data from the Apple IIe and noticed something unusual.

Instead of receiving ordinary ASCII characters, Linux was receiving bytes with the eighth bit set.

For example:
Character	Observed Apple byte	Standard ASCII
A	0xC1	0x41
a	0xE1	0x61
Return	0x8D	0x0D
?	0xBF	0x3F

This is related to the Apple II's historical character representation.

Classic Apple II software commonly uses the high bit as part of its character and display conventions.

Modern Linux terminal software generally expects ordinary ASCII-compatible input instead.

The important distinction is that this behavior was observed in our particular Apple IIe serial configuration. It should not be assumed that every Apple II terminal program always transmits high-bit-set characters.
3. Translating Apple II Characters

AppleBridge normalizes incoming characters using:

cleaned = bytes(b & 0x7F for b in data)

The operation:

b & 0x7F

clears the eighth bit.

For example:

Apple sends:  0xC1
Linux gets:   0x41
Character:    A

Carriage returns are also translated into newlines for the Linux pseudo-terminal.

This was a critical part of getting keyboard input working reliably.
4. Creating a Linux Terminal

AppleBridge uses Python's pty module to create a pseudo-terminal.

master, slave = pty.openpty()

A pseudo-terminal provides the interface that interactive Unix programs expect.

AppleBridge launches Bash with its input and output connected to the PTY.

When a command is entered on the Apple IIe:

    The Super Serial Card transmits the characters.
    AppleBridge receives them through PySerial.
    The input is normalized.
    The characters are forwarded to the PTY.
    Bash executes the command.
    Output is returned through the PTY.
    AppleBridge transmits the output over RS-232.
    ASCII Express displays it on the Apple IIe.

The Apple IIe is not executing Linux programs locally.

It is functioning as a terminal connected to a modern Linux environment.

5. Output Pacing

Another discovery was that the Apple IIe could occasionally lose characters during serial output.

This was particularly noticeable at the beginnings of lines.

AppleBridge includes configurable output pacing to help accommodate vintage terminal hardware and software.

The current implementation supports a delay between transmitted characters.

We have also experimented with pauses before output batches.

The exact cause of all observed character loss has not yet been conclusively established.

Possible contributors include:

    Serial receive buffering
    Terminal software processing speed
    Carriage-return and line-feed handling
    Flow control
    Screen rendering behavior

Improving this is one of the project's main development goals.
🎮 What Can It Run?

Anything suitable for the terminal's capabilities and available Linux resources.

Successfully demonstrated functionality includes:

    Interactive Bash commands
    Linux system information
    SSH connections
    Classic text adventures
    Zork I using Frotz

For example:

whoami
hostname
uname -a

And, with a compatible Zork story file:

dfrotz zork1.dat

Text adventures are particularly well suited to this setup.

More advanced full-screen applications require compatible terminal emulation and control-sequence handling.
🛠️ Installation
Requirements

    Linux system
    Python 3
    PySerial
    RS-232 interface
    Compatible vintage terminal or computer
    Terminal software on the vintage computer

On Debian or Raspberry Pi OS:

sudo apt update
sudo apt install python3-serial

Run AppleBridge

Clone the repository:

git clone https://github.com/vcx312/AppleBridge.git
cd AppleBridge

Review the serial port, baud rate, and terminal settings in applebridge.py.

Then run:

python3 applebridge.py

The Linux user running AppleBridge must have permission to access the serial device.

On many Debian-based systems, serial devices are accessible to members of the dialout group.

The repository also includes a systemd service example for automatic startup.

Note: The example service must be adjusted for the installation username and paths before use.
🔐 Security

AppleBridge currently launches an interactive Bash shell directly.

It does not provide a separate username/password login prompt.

The shell runs with the privileges of the Linux account executing AppleBridge.

Anyone with access to the connected serial terminal may therefore be able to execute commands as that account.

This prototype is intended for trusted, physically controlled environments.

Do not expose an unauthenticated AppleBridge session to untrusted users.

Authentication and privilege separation are planned improvements.
🧪 Development Roadmap

AppleBridge works, but there's plenty left to improve.

The goal is to evolve it from a hardware-specific experiment into a configurable serial terminal gateway that other retrocomputing enthusiasts can use.
Phase 1: Preserve the Working Prototype

Status: Functional

    Preserve the original working Python implementation.
    Publish the source code.
    Document the tested hardware configuration.
    Record known limitations.
    Establish Git version control before further experimentation.

The first release prioritizes preserving a working system over adding features.
Phase 2: Fix Display Formatting

Priority: High

    Investigate missing characters at the beginnings of lines.
    Test carriage-return and line-feed translation.
    Make newline behavior configurable.
    Improve line wrapping.
    Test both 40-column and 80-column operation.
    Compare output using different Apple II terminal programs.

The goal is reliable, readable output without unnecessary delays.
Phase 3: Improve Serial Performance

Priority: High

    Establish reliable performance at 1200 baud.
    Test 2400 baud.
    Test 4800 baud.
    Experiment with 9600 baud where supported.
    Benchmark effective character throughput.
    Implement configurable character and batch delays.
    Investigate XON/XOFF flow control.
    Investigate hardware handshaking where wiring supports it.

Higher baud rates are only useful if the receiving terminal can keep up.

Reliability comes first.
Phase 4: Better Terminal Emulation

Priority: High

    Evaluate VT52 support.
    Evaluate VT100 compatibility.
    Test VT220 terminal emulation.
    Investigate Modem.MGR on the Apple IIe.
    Test full-screen Linux applications.
    Improve cursor positioning and screen redraw behavior.
    Explore terminal capability profiles.

The long-term goal is to support more sophisticated terminal applications without corrupting the display.
Phase 5: Configuration Profiles

Priority: Medium

Move hardcoded settings into a configuration file.

Planned settings include:

[serial]
port = /dev/ttyUSB0
baudrate = 1200
character_delay = 0.005

[terminal]
columns = 80
rows = 24
term = dumb
strip_high_bit = true
newline_mode = native

Potential profiles:

    Apple IIe with Super Serial Card
    Apple IIe with ASCII Express
    Apple IIe with Modem.MGR
    Generic VT100 terminal
    Other vintage computers with RS-232 interfaces

These are planned capabilities, not currently implemented features.
Phase 6: Reliability and Security

Priority: Medium

    Handle serial disconnections gracefully.
    Automatically reconnect supported adapters.
    Improve PTY subprocess cleanup.
    Add structured logging.
    Add optional authentication.
    Support a restricted shell account.
    Improve systemd integration.
    Add automated tests.

Phase 7: Make It Easier to Install

Priority: Medium

    Provide a setup script.
    Detect available serial devices.
    Add configuration validation.
    Provide example systemd and udev files.
    Document common wiring configurations.
    Publish troubleshooting instructions.
    Add screenshots and demonstration videos.

The ultimate goal:

Plug in a vintage computer, select a terminal profile, and get a Linux prompt.
📚 Inspiration and Historical References

AppleBridge was developed independently as a modern Python-based solution, but the project draws inspiration from earlier work connecting Apple II computers to Unix and Linux systems.
The Dataswamp Apple IIe Serial Terminal Project

One particularly useful historical reference is:

Using an Apple IIe as a Serial Terminal with Gentoo Linux

Written by Quag7 on July 4, 2007.

The original guide was published on Dataswamp and later preserved by the Internet Archive.

A potentially unsafe link has been removed

The guide documents:

    Apple IIe hardware
    Super Serial Card configuration
    Null-modem serial connections
    ADTPro disk transfers
    Modem.MGR terminal software
    Linux serial login configuration
    VT220 terminal emulation
    Operation at 9600 baud

The author specifically recommended Modem.MGR because of its VT220 support.

That historical project demonstrated that an Apple IIe could function as a practical Linux serial terminal.

AppleBridge explores a different approach using a Raspberry Pi, USB serial hardware, Python, and a Linux pseudo-terminal.
Other Useful Projects
ADTPro

ADTPro

A utility for transferring Apple II disk images and software over serial and other connections.
Apple II Disk Server

Apple II Disk Server

Used during development to create Apple II floppy disks through audio-based transfers.
Frotz

A Z-machine interpreter used to run classic interactive fiction such as Zork.
🐛 Known Limitations

AppleBridge is currently experimental.

Known limitations include:

    Some characters may be lost during serial transmission.
    Line wrapping and newline behavior need improvement.
    Terminal control-sequence compatibility varies.
    The serial device path is hardcoded.
    No separate login authentication is provided.
    Serial reconnection is not automatic.
    Performance depends on baud rate and output pacing.
    Configuration is tailored to the original test hardware.

Contributions, testing, and suggestions are welcome.
❤️ Why Build This?

Because old computers are still computers.

The Apple IIe might not be able to run modern Linux itself, but there's no reason it can't communicate with one.

With a serial cable, a Raspberry Pi, and a little Python, hardware from the early 1980s can become a useful interface to modern computing.

Sometimes the best way to appreciate new technology is to make it work with something very old.

And sometimes that means debugging hexadecimal dumps of a 40-year-old computer at an unreasonable hour.

Long live the blinking cursor.

APPLE-IIE> whoami
vcx312

APPLE-IIE> hostname
piserial

APPLE-IIE> echo "THE FUTURE IS RETRO"
THE FUTURE IS RETRO

APPLE-IIE> _

AppleBridge Created by https://github.com/vcx312
Built for the love of retrocomputing.

<!-- APPLEBRIDGE-ADTPRO-START -->
## ADTPro-Wide disk-image transfers (hardware verified)

AppleBridge now has a native Python ADTPro-Wide server mode alongside its original Apple IIe-to-Linux serial terminal mode. It runs on a Raspberry Pi Zero W without requiring Java or the official ADTPro server.

**Verified on physical hardware:** An Apple IIe running the ADTPro 2.1.0 serial client successfully received and wrote both the ProTERM boot and program disk images to 5.25-inch floppies. Both resulting floppies were tested and worked. This verifies **host-to-Apple disk-image downloads and floppy writing**; reading disks back to the Pi, other image formats, and broader hardware compatibility have not been established.

### Hardware used for verification

- Apple IIe with Super Serial Card in slot 2
- Raspberry Pi Zero W running Python 3 and PySerial
- PL2303 USB-to-RS-232 adapter at `/dev/ttyUSB0`
- ADTPro 2.1.0 client on the Apple IIe
- 19200 baud for ADTPro transfers
- 140 KB `.DSK` images (143,360 bytes, 280 blocks)

### Modes

| Mode | Purpose |
| --- | --- |
| `terminal` | Original Linux PTY/Bash terminal bridge; retain your known-working serial settings. |
| `adtpro` | Python ADTPro-compatible disk-image server, including hardware-tested ADTPro-Wide download support. |
| `relay` | Optional raw serial-over-TCP forwarding to another host. |

`applebridge.py` remains the main entry point. The terminal, ADTPro, and Wide protocol code live in separate Python modules. Only one process may own `/dev/ttyUSB0` at a time.

### Write a floppy with ADTPro-Wide

1. Put a supported 140 KB `.DSK` image in `~/adtpro-disks/` on the Pi. Use a short filename, for example `PROTERM.DSK`.
2. Connect to the Pi over SSH **from another computer**, not through the Apple IIe serial terminal.
3. Temporarily stop the production terminal service:

   ```bash
   sudo systemctl stop applebridge.service
   ```

4. In the AppleBridge development/application directory, launch:

   ```bash
   python3 applebridge.py \
     --mode adtpro \
     --experimental-wide-get \
     --port /dev/ttyUSB0 \
     --baud 19200 \
     --disks ~/adtpro-disks \
     --log-level INFO
   ```

   The `--experimental-wide-get` flag is the option used in the hardware-tested build. Keep it until the launcher and safeguards are deliberately revised.

5. On the Apple IIe, boot the **ADTPro 2.1.0 serial client**, select **R (Receive)**, and enter the image filename exactly.
6. Choose the correct destination slot/drive (typically **slot 6, drive 1**) and insert a **blank or expendable floppy**. ADTPro writes the image to the selected disk; existing contents will be overwritten. Use **F (Format)** in ADTPro first if the floppy needs formatting. Formatting alone does not make it bootable.
7. Wait for the client to report completion. A server-side final block ACK is encouraging but not, by itself, proof of a bootable disk. Verify the resulting floppy on the Apple IIe.
8. Stop the ADTPro server with Ctrl+C, then restore terminal mode:

   ```bash
   sudo systemctl start applebridge.service
   systemctl is-active applebridge.service
   ```

### Protocol and limitations

The ADTPro-Wide implementation handles framed requests, file-size lookup, disk-data transfer, delta/RLE compression, CRC-16 validation, block numbering, and ACK/NAK retries. The transfer implementation was developed against ADTPro 2.1.0 source and validated with actual Apple IIe floppy-writing tests.

- **Verified:** `.DSK` download from Pi to Apple IIe and writing tested 5.25-inch floppies.
- **Not yet verified:** uploading physical floppies from the Apple IIe to the Pi, all ADTPro operations, all image formats, or other serial cards.
- **Safety:** Preserve a known-working terminal build and avoid using valuable floppies for experimental transfers.

ADTPro is a separate open-source project. See the [ADTPro project](https://github.com/ADTPro/adtpro) for its client software and protocol documentation.
<!-- APPLEBRIDGE-ADTPRO-END -->
