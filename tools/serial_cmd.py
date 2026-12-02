#!/usr/bin/env python3
"""
Dedicated Serial Command Runner for SoftBank Air 5 (OPPO CKB01)

Usage:
  python3 serial_cmd.py run "uptime"
  python3 serial_cmd.py run "ifconfig bridge0" --timeout 3
  python3 serial_cmd.py check
  python3 serial_cmd.py -i (interactive mode)
"""

import sys
import time
import argparse
import select
import re
import serial

DEFAULT_PORT = "/dev/ttyUSB0"
DEFAULT_BAUD = 115200

ANSI_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")
PROMPT_PATTERN = re.compile(r"(?:root@[^:]+:[^#]*#|[a-zA-Z0-9_\-\.]+#[ \t]*|IPQ807x#[ \t]*)$")


class SerialClient:
    def __init__(self, port=DEFAULT_PORT, baud=DEFAULT_BAUD, timeout=0.1):
        self.port = port
        self.baud = baud
        self.uart = serial.Serial(
            port=port,
            baudrate=baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=timeout,
            write_timeout=2,
        )

    def close(self):
        if self.uart and self.uart.is_open:
            self.uart.close()

    def flush(self):
        self.uart.reset_input_buffer()
        self.uart.reset_output_buffer()

    def get_prompt(self, timeout=2.0):
        self.flush()
        self.uart.write(b"\r\n")
        self.uart.flush()
        buf = ""
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            chunk = self.uart.read(self.uart.in_waiting or 1)
            if chunk:
                buf += ANSI_ESCAPE.sub("", chunk.decode("utf-8", errors="replace"))
                lines = [l.strip() for l in buf.splitlines() if l.strip()]
                for l in reversed(lines):
                    if PROMPT_PATTERN.search(l):
                        return l
            time.sleep(0.05)
        return buf.strip() if buf.strip() else None

    def execute(self, cmd, timeout=5.0, raw=False):
        self.uart.reset_input_buffer()
        self.uart.write(b"\r\n")
        time.sleep(0.05)
        self.uart.reset_input_buffer()

        # Send command slowly to prevent FIFO overrun
        for ch in cmd:
            self.uart.write(ch.encode("utf-8"))
            time.sleep(0.002)
        self.uart.write(b"\r\n")
        self.uart.flush()

        buf = ""
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            chunk = self.uart.read(self.uart.in_waiting or 1)
            if chunk:
                text = ANSI_ESCAPE.sub("", chunk.decode("utf-8", errors="replace"))
                buf += text
                lines = buf.splitlines()
                if len(lines) >= 2:
                    last_line = lines[-1].strip()
                    if PROMPT_PATTERN.search(last_line):
                        break
            time.sleep(0.02)

        if raw:
            return buf

        # Clean output: strip echo and trailing prompt
        lines = buf.splitlines()
        clean_lines = []
        started = False
        for line in lines:
            stripped = line.strip()
            if not started:
                if cmd.strip() in stripped or (len(cmd) >= 5 and stripped.startswith(cmd[:5])):
                    started = True
                    continue
                continue
            clean_lines.append(line)

        # Fallback: if echo wasn't matched, return the whole buffer
        if not started and buf.strip():
            clean_lines = [l for l in lines]

        # If trailing prompt is at the end, drop it
        while clean_lines and (not clean_lines[-1].strip() or PROMPT_PATTERN.search(clean_lines[-1].strip())):
            clean_lines.pop()

        return "\n".join(clean_lines).strip()

    def interrupt(self, count=10):
        self.flush()
        for _ in range(count):
            self.uart.write(b"\x03")
            time.sleep(0.1)
        self.uart.write(b"\r\n")
        time.sleep(0.2)
        buf = ""
        while self.uart.in_waiting:
            buf += ANSI_ESCAPE.sub("", self.uart.read(self.uart.in_waiting).decode("utf-8", errors="replace"))
        return buf

    def boot_failsafe(self, timeout=90):
        print("[AUTO-FAILSAFE] Initiating reboot to OEM failsafe...")
        self.flush()
        self.uart.write(b"\r\nreboot\r\n")
        self.uart.flush()
        start = time.monotonic()
        f_sent = False
        buf = ""
        while time.monotonic() - start < timeout:
            chunk = self.uart.read(self.uart.in_waiting or 1)
            if chunk:
                text = ANSI_ESCAPE.sub("", chunk.decode("utf-8", errors="replace"))
                buf += text
                sys.stdout.write(text)
                sys.stdout.flush()

                # If crashdump loop appears, break it
                if "Saving: *" in buf[-200:] or "stop dump activity" in buf[-200:]:
                    print("\n[AUTO-FAILSAFE] Crashdump loop detected, sending Ctrl+C...")
                    for _ in range(3):
                        self.uart.write(b"\x03")
                        time.sleep(0.05)
                    self.uart.write(b"\r\n")
                    self.uart.flush()

                # If dropped to U-Boot prompt, boot internal fallback
                if "IPQ807x#" in buf[-50:]:
                    print("\n[AUTO-FAILSAFE] U-Boot prompt detected, triggering bootipq_usb...")
                    self.uart.write(b"bootipq_usb\r\n")
                    self.uart.flush()
                    time.sleep(0.5)

                # Catch preinit failsafe prompt
                if not f_sent and "Press the [f] key" in buf[-300:]:
                    print("\n[AUTO-FAILSAFE] Intercepted preinit prompt! Sending 'f' + Enter...")
                    time.sleep(0.05)
                    self.uart.write(b"f\r\n")
                    self.uart.flush()
                    f_sent = True

                # Check if we reached a root shell prompt
                lines = [l.strip() for l in buf.splitlines() if l.strip()]
                if len(lines) >= 1 and f_sent:
                    last = lines[-1]
                    if PROMPT_PATTERN.search(last):
                        print(f"\n[AUTO-FAILSAFE] Successfully reached OEM failsafe prompt: {last}")
                        return True
            time.sleep(0.02)
        return False

    def wait_powercycle(self, timeout=120):
        print("[WAIT-POWERCYCLE] Waiting for device to power cycle (unplug power & plug in)...")
        self.flush()
        start = time.monotonic()
        f_sent = False
        buf = ""
        while time.monotonic() - start < timeout:
            chunk = self.uart.read(self.uart.in_waiting or 1)
            if chunk:
                text = ANSI_ESCAPE.sub("", chunk.decode("utf-8", errors="replace"))
                buf += text
                sys.stdout.write(text)
                sys.stdout.flush()

                # If crashdump loop appears, break it
                if "Saving: *" in buf[-200:] or "stop dump activity" in buf[-200:]:
                    print("\n[WAIT-POWERCYCLE] Crashdump loop detected, sending Ctrl+C...")
                    for _ in range(3):
                        self.uart.write(b"\x03")
                        time.sleep(0.05)
                    self.uart.write(b"\r\n")
                    self.uart.flush()

                # If dropped to U-Boot prompt, boot internal fallback
                if "IPQ807x#" in buf[-50:]:
                    print("\n[WAIT-POWERCYCLE] U-Boot prompt detected, triggering bootipq_usb...")
                    self.uart.write(b"bootipq_usb\r\n")
                    self.uart.flush()
                    time.sleep(0.5)

                # Catch preinit failsafe prompt
                if not f_sent and "Press the [f] key" in buf[-300:]:
                    print("\n[WAIT-POWERCYCLE] Intercepted preinit prompt! Sending 'f' + Enter...")
                    time.sleep(0.05)
                    self.uart.write(b"f\r\n")
                    self.uart.flush()
                    f_sent = True

                # Check if we reached a root shell prompt
                lines = [l.strip() for l in buf.splitlines() if l.strip()]
                if len(lines) >= 1 and f_sent:
                    last = lines[-1]
                    if PROMPT_PATTERN.search(last):
                        print(f"\n[WAIT-POWERCYCLE] Successfully reached prompt: {last}")
                        time.sleep(1)
                        print("[WAIT-POWERCYCLE] Configuring rmnet_mhi_sw0...")
                        out = self.execute("ifconfig rmnet_mhi_sw0 169.254.10.1 netmask 255.255.255.0 up && ping -c 2 -W 2 169.254.10.2", timeout=6.0)
                        print(out)
                        return True
            time.sleep(0.02)
        return False

    def advance_preinit(self, timeout=60):
        print("[ADVANCE] Sending kill to preinit to trigger full boot...")
        kill_cmd = "kill $(pgrep -f preinit) 2>/dev/null; kill 120 121 123 124 2>/dev/null\r\n"
        self.uart.write(kill_cmd.encode("utf-8"))
        self.uart.flush()
        start = time.monotonic()
        buf = ""
        while time.monotonic() - start < timeout:
            chunk = self.uart.read(self.uart.in_waiting or 1)
            if chunk:
                text = ANSI_ESCAPE.sub("", chunk.decode("utf-8", errors="replace"))
                buf += text
                sys.stdout.write(text)
                sys.stdout.flush()
                lines = [l.strip() for l in buf.splitlines() if l.strip()]
                if len(lines) >= 1:
                    last = lines[-1]
                    if PROMPT_PATTERN.search(last) or "root@oatp" in last:
                        print(f"\n[ADVANCE] Reached root shell prompt: {last}")
                        return True
            time.sleep(0.05)
        return False

    def interactive(self):
        import tty
        import termios
        print(f"Connected to {self.port} at {self.baud}. Press Ctrl+] to exit.\n", flush=True)
        old = termios.tcgetattr(sys.stdin)
        try:
            tty.setraw(sys.stdin.fileno())
            while True:
                r, _, _ = select.select([sys.stdin, self.uart], [], [])
                if sys.stdin in r:
                    c = sys.stdin.read(1)
                    if c == "\x1d":  # Ctrl+]
                        break
                    self.uart.write(c.encode("utf-8"))
                    self.uart.flush()
                if self.uart in r:
                    data = self.uart.read(self.uart.in_waiting or 1)
                    if data:
                        sys.stdout.write(data.decode("utf-8", errors="replace"))
                        sys.stdout.flush()
        finally:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old)
            print("\nExited interactive console.")


def main():
    parser = argparse.ArgumentParser(description="Serial Command Runner")
    parser.add_argument("--port", default=DEFAULT_PORT, help="Serial port")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD, help="Baud rate")
    parser.add_argument("-t", "--timeout", type=float, default=5.0, help="Command timeout in seconds")
    parser.add_argument("--raw", action="store_true", help="Print raw unparsed output")

    sub = parser.add_subparsers(dest="action")

    p_run = sub.add_parser("run", help="Run a command")
    p_run.add_argument("cmd", help="Command string to run")
    p_run.add_argument("--raw", action="store_true", help="Print raw unparsed output")

    sub.add_parser("check", help="Check current serial prompt")
    sub.add_parser("interrupt", help="Send Ctrl+C interrupts to break loops")
    sub.add_parser("interactive", help="Start interactive terminal")
    p_bfs = sub.add_parser("boot_failsafe", help="Reboot and automatically enter OEM failsafe mode")
    p_bfs.add_argument("--timeout", type=float, default=90.0, help="Wait timeout in seconds")
    p_wpc = sub.add_parser("wait_powercycle", help="Wait for device power cycle and automatically enter OEM failsafe mode")
    p_wpc.add_argument("--timeout", type=float, default=120.0, help="Wait timeout in seconds")
    p_adv = sub.add_parser("advance", help="Kill preinit to advance to full boot")
    p_adv.add_argument("--timeout", type=float, default=60.0, help="Wait timeout in seconds")

    # Allow direct command if no subcommand provided
    parser.add_argument("-c", "--command", help="Quick command run")
    parser.add_argument("-i", "--interactive", action="store_true", help="Quick interactive")

    args = parser.parse_args()

    client = SerialClient(args.port, args.baud)
    try:
        if args.interactive or args.action == "interactive":
            client.interactive()
        elif args.action == "advance":
            ok = client.advance_preinit(args.timeout)
            if not ok:
                print("[ERROR] Failed to reach full boot root prompt within timeout.")
                sys.exit(1)
        elif args.action == "boot_failsafe":
            ok = client.boot_failsafe(args.timeout)
            if not ok:
                print("[ERROR] Failed to reach OEM failsafe prompt within timeout.")
                sys.exit(1)
        elif args.action == "wait_powercycle":
            ok = client.wait_powercycle(args.timeout)
            if not ok:
                print("[ERROR] Failed to reach OEM failsafe prompt within timeout.")
                sys.exit(1)
        elif args.action == "interrupt":
            out = client.interrupt()
            print(f"[INTERRUPT] Output:\n{out}")
            prompt = client.get_prompt(1.0)
            print(f"[PROMPT] {prompt}")
        elif args.action == "check":
            prompt = client.get_prompt(args.timeout)
            if prompt:
                print(f"[OK] Prompt: {prompt}")
            else:
                print("[TIMEOUT] No prompt detected on serial.")
                sys.exit(1)
        elif args.action == "run":
            out = client.execute(args.cmd, timeout=args.timeout, raw=args.raw)
            print(out)
        elif args.command:
            out = client.execute(args.command, timeout=args.timeout, raw=args.raw)
            print(out)
        else:
            # Default check
            prompt = client.get_prompt(args.timeout)
            if prompt:
                print(f"[OK] Prompt: {prompt}")
            else:
                print("[TIMEOUT] No prompt detected on serial.")
                sys.exit(1)
    finally:
        client.close()


if __name__ == "__main__":
    main()
