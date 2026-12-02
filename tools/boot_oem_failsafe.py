#!/usr/bin/env python3
import sys
import time
import serial
import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PORT = "/dev/ttyUSB0"
BAUD = 115200

ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")
UBOOT_PROMPT = re.compile(r"IPQ807x#", re.IGNORECASE)
FAILSAFE_OFFER = re.compile(r"Press the \[f\] key and hit \[enter\] to enter failsafe mode", re.IGNORECASE)
FAILSAFE_ENTERED = re.compile(r"-\s*failsafe\s*-", re.IGNORECASE)
ROOT_PROMPT = re.compile(r"root@[^:]+:[^#]*#", re.IGNORECASE)

def log_print(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def main():
    log_print(f"Opening {PORT} at {BAUD}...")
    uart = serial.Serial(
        port=PORT,
        baudrate=BAUD,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        timeout=0.1,
        write_timeout=1,
    )

    log_path = ROOT_DIR / "serial_logs" / "oem_failsafe_session.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "w", encoding="utf-8")

    def read_chunk():
        data = uart.read(uart.in_waiting or 1)
        if data:
            text = data.decode("utf-8", errors="replace")
            sys.stdout.write(text)
            sys.stdout.flush()
            log_file.write(text)
            log_file.flush()
            return ANSI.sub("", text)
        return ""

    buffer = ""
    state = "CATCH_UBOOT"
    last_tx = 0
    start_time = time.monotonic()

    log_print("State: CATCH_UBOOT. Sending @@@@ until U-Boot prompt appears...")

    while time.monotonic() - start_time < 300:
        chunk = read_chunk()
        if chunk:
            buffer += chunk
            if len(buffer) > 32768:
                buffer = buffer[-32768:]

        now = time.monotonic()

        if state == "CATCH_UBOOT":
            if UBOOT_PROMPT.search(buffer):
                log_print("U-Boot prompt detected! Sending boot commands for air5-oem-unit.itb...")
                time.sleep(0.5)
                uart.write(b"\r")
                time.sleep(0.2)
                uart.write(b"setenv bootargs 'console=ttyMSM0,115200n8 loglevel=7'\r")
                time.sleep(0.2)
                uart.write(b"setenv hook_image air5-oem-unit.itb\r")
                time.sleep(0.2)
                uart.write(b"bootipq_usb\r")
                state = "WAIT_FAILSAFE"
                buffer = ""
                log_print("State: WAIT_FAILSAFE. Waiting for failsafe prompt...")
            elif now - last_tx >= 0.1:
                uart.write(b"@@@@")
                last_tx = now

        elif state == "WAIT_FAILSAFE":
            if FAILSAFE_OFFER.search(buffer):
                log_print("Failsafe prompt detected! Sending f + Enter...")
                time.sleep(0.1)
                for _ in range(3):
                    uart.write(b"f\r")
                    time.sleep(0.2)
                state = "WAIT_SHELL"
                buffer = ""
                log_print("State: WAIT_SHELL. Waiting for root prompt...")

        elif state == "WAIT_SHELL":
            if ROOT_PROMPT.search(buffer) or "#" in buffer[-10:]:
                log_print("OEM failsafe root shell reached!")
                time.sleep(1)
                uart.write(b"\r\n")
                time.sleep(0.5)
                state = "INTERACT"
                break

    if state != "INTERACT":
        log_print(f"Failed to reach target state, current state={state}")
        return 1

    # Run investigation commands in OEM failsafe root
    commands = [
        "uname -a",
        "uptime",
        "dmesg | tail -n 40",
        "ifconfig -a",
        "ip route",
        "ls -la /dev/mhi*",
        "ls -la /sys/bus/mhi/devices/ 2>/dev/null",
        "ls -la /sys/bus/pci/devices/ 2>/dev/null",
        "ls -la /data/",
        "cat /data/lastboot 2>/dev/null",
        "cat /data/daemonlog 2>/dev/null",
        "ping -c 3 169.254.10.2",
    ]

    log_print("Executing diagnostic commands in OEM failsafe...")
    for cmd in commands:
        log_print(f">>> Running: {cmd}")
        uart.write(f"{cmd}\r\n".encode("utf-8"))
        cmd_start = time.monotonic()
        while time.monotonic() - cmd_start < 5:
            read_chunk()
            time.sleep(0.05)

    log_print("Diagnostics complete. Closing port.")
    uart.close()
    log_file.close()
    return 0

if __name__ == "__main__":
    sys.exit(main())
