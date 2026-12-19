#!/usr/bin/env python3
"""AppleBridge unified control menu. Does not change service configuration."""
import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "applebridge.py"
FAST = ROOT / "fast_terminal.py"
SERVICE = os.environ.get("APPLEBRIDGE_SERVICE", "applebridge.service")
PORT = os.environ.get("APPLEBRIDGE_PORT", "/dev/ttyUSB0")
DISKS = Path(os.environ.get("APPLEBRIDGE_DISKS", str(Path.home() / "adtpro-disks"))).expanduser()

def active():
    return subprocess.run(["systemctl", "is-active", "--quiet", SERVICE], check=False).returncode == 0

def service(action):
    try:
        rc = subprocess.run(["sudo", "systemctl", action, SERVICE], check=False).returncode
    except OSError as exc:
        print(f"Service command unavailable: {exc}")
        return False
    if rc:
        print(f"Could not {action} {SERVICE} (exit {rc})")
        return False
    return True

def launch(label, script, args):
    if not script.is_file():
        print(f"Missing: {script}")
        return
    if not Path(PORT).exists():
        print(f"Serial port not found: {PORT}")
        return
    print(f"\n{label} on {PORT}. Ctrl+C to return to menu.")
    if input("Launch? [y/N] ").strip().lower() != "y":
        return
    was_active = active()
    if was_active and not service("stop"):
        return
    proc = None
    try:
        proc = subprocess.Popen([sys.executable, str(script), *args], cwd=str(ROOT), start_new_session=True)
        proc.wait()
    except KeyboardInterrupt:
        print("\nStopping mode...")
    except OSError as exc:
        print(f"Launch failed: {exc}")
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGINT)
                proc.wait(timeout=5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGTERM)
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
        if was_active:
            print("Restoring previously active terminal service...")
            service("start")
        else:
            print("Service was previously inactive; leaving it inactive.")

def smart_display():
    profiles = {
        '1': ('Safe | 1200 baud, 18 ms', ['--profile', 'safe', '--display', 'plain']),
        '2': ('Adaptive | 1200 baud, 12 ms + 60 ms LF', ['--profile', 'adaptive', '--display', 'plain']),
        '3': ('Fast 2400 | experimental', ['--profile', 'fast2400', '--display', 'plain']),
        '4': ('Fast 4800 | experimental', ['--profile', 'fast4800', '--display', 'plain']),
        '5': ('Adaptive native mono | unverified', ['--profile', 'adaptive', '--display', 'mono']),
    }
    while True:
        print("\nSmart Display Terminal")
        for key, (label, _) in profiles.items():
            print(f"  {key}) {label}")
        print("  b) Back")
        try:
            choice = input("Profile: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if choice == 'b':
            return
        if choice not in profiles:
            print('Invalid choice.')
            continue
        label, args = profiles[choice]
        print('Set ASCII Express to the matching baud rate, 8N1, 80 columns.')
        launch(label, FAST, ['--port', PORT, *args])

def status():
    print(f"Service: {'ACTIVE' if active() else 'INACTIVE'} ({SERVICE})")
    print(f"Port: {PORT} ({'found' if Path(PORT).exists() else 'missing'})")
    print(f"Repository: {ROOT}")
    print(f"Disk directory: {DISKS} ({'found' if DISKS.is_dir() else 'missing'})")
    if DISKS.is_dir():
        for disk in sorted(DISKS.iterdir()):
            if disk.is_file() and disk.suffix.lower() == '.dsk':
                print(f"  {disk.name}: {disk.stat().st_size} bytes")

def main():
    if not sys.stdin.isatty():
        sys.exit("Run interactively from a terminal or SSH session.")
    while True:
        print("\nAppleBridge | Unified Menu")
        print("  1) Bridge Mode (1200 baud, 80 columns)")
        print("  2) ADTPro-Wide (19200 baud)")
        print("  3) Smart Display (five profiles)")
        print("  4) Status and disk images")
        print("  5) Start original terminal service")
        print("  6) Stop original terminal service")
        print("  7) Recent service logs")
        print("  q) Quit")
        try:
            choice = input("Select: ").strip().lower()
            if choice == '1':
                launch("Bridge Mode", APP, ["--mode", "terminal", "--port", PORT, "--baud", "1200"])
            elif choice == '2':
                if not DISKS.is_dir():
                    print(f"Disk directory missing: {DISKS}")
                else:
                    launch("ADTPro-Wide", APP, ["--mode", "adtpro", "--experimental-wide-get", "--port", PORT, "--baud", "19200", "--disks", str(DISKS), "--log-level", "INFO"])
            elif choice == '3':
                smart_display()
            elif choice == '4':
                status()
            elif choice == '5':
                service("start")
            elif choice == '6':
                if input("Stop terminal service? [y/N] ").strip().lower() == 'y':
                    service("stop")
            elif choice == '7':
                subprocess.run(["journalctl", "-u", SERVICE, "-n", "25", "--no-pager"], check=False)
            elif choice in ('q', 'quit', 'exit'):
                return
            else:
                print("Invalid choice.")
        except (EOFError, KeyboardInterrupt):
            print()
            return

if __name__ == '__main__':
    main()
