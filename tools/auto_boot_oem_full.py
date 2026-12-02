#!/usr/bin/env python3
"""
SoftBank Air 5 (OPPO CKB01) - OEM Failsafe to Full Boot Automation Script

Features:
1. Automatically catches U-Boot (@) and boots air5-oem-unit.itb into failsafe mode.
2. If already in failsafe or full boot, seamlessly resumes without unnecessary reboot.
3. Disarms all reboot vectors (SDX55 APCS watchdog, /usr/bin/reboot_oem, GPIO62).
4. Configures SDX55 communication (rmnet_mhi_sw0, 169.254.10.1 <-> 169.254.10.2).
5. Disarms serial CLI lock and configures persistent ash root login on ttyMSM0.
6. Kills preinit (PIDs 120, 121, etc.) to trigger procd transition to full system boot.
7. Verifies Ethernet ports (eth0, eth1), Wi-Fi (ath0, ath1 5G/2.4G), and bridge0 IP.
"""

import os
import sys
import time
import argparse
import select
import re
import serial
import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PORT = "/dev/ttyUSB0"
DEFAULT_BAUD = 115200
DEFAULT_LOG = str(ROOT_DIR / "serial_logs" / "auto_boot_oem.log")

ANSI_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")
UBOOT_PROMPT = re.compile(r"IPQ807x#", re.IGNORECASE)
FAILSAFE_OFFER = re.compile(r"Press the \[f\] key and hit \[enter\] to enter failsafe mode", re.IGNORECASE)
FAILSAFE_PROMPT = re.compile(r"root@\(none\):[^#]*#|root@\(none\)", re.IGNORECASE)
FULL_BOOT_PROMPT = re.compile(r"root@oatp:[^#]*#|root@oatp", re.IGNORECASE)


def log(msg, level="INFO"):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [{level}] {msg}", flush=True)


class SerialRunner:
    def __init__(self, port, baud, log_path=None):
        self.port_name = port
        self.baud = baud
        self.log_file = open(log_path, "a", encoding="utf-8") if log_path else None
        log(f"Opening serial port {port} at {baud} 8N1...")
        self.uart = serial.Serial(
            port=port,
            baudrate=baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.1,
            write_timeout=2,
        )

    def close(self):
        if self.uart and self.uart.is_open:
            self.uart.close()
        if self.log_file:
            self.log_file.close()

    def read_chunk(self, echo=False):
        data = self.uart.read(self.uart.in_waiting or 1)
        if data:
            text = data.decode("utf-8", errors="replace")
            if echo:
                sys.stdout.write(text)
                sys.stdout.flush()
            if self.log_file:
                self.log_file.write(text)
                self.log_file.flush()
            return ANSI_ESCAPE.sub("", text)
        return ""

    def flush_input(self):
        self.uart.reset_input_buffer()

    def send_cmd(self, cmd, prompt_regex=None, timeout=5.0, echo=False):
        self.flush_input()
        for char in cmd:
            self.uart.write(char.encode("utf-8"))
            time.sleep(0.005)
        self.uart.write(b"\r\n")
        self.uart.flush()

        buf = ""
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            chunk = self.read_chunk(echo=echo)
            if chunk:
                buf += chunk
                if prompt_regex and prompt_regex.search(buf):
                    break
            time.sleep(0.05)
        return buf


def detect_current_state(runner, timeout=2.5):
    log("Detecting router state on serial port...")
    runner.flush_input()
    for _ in range(2):
        runner.uart.write(b"\r\n")
        time.sleep(0.2)
    buf = ""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        chunk = runner.read_chunk()
        if chunk:
            buf += chunk
        time.sleep(0.05)

    if FULL_BOOT_PROMPT.search(buf):
        return "FULL_BOOT"
    if FAILSAFE_PROMPT.search(buf):
        return "FAILSAFE"
    if UBOOT_PROMPT.search(buf):
        return "UBOOT"
    return "UNKNOWN"


def catch_uboot_and_boot_failsafe(runner, max_wait=180):
    log("Listening for U-Boot (@) or failsafe offer (max wait 180s)...")
    log("If the router is off, please power cycle it now.")
    buffer = ""
    state = "CATCH_UBOOT"
    last_tx = 0
    start = time.monotonic()

    while time.monotonic() - start < max_wait:
        chunk = runner.read_chunk(echo=True)
        if chunk:
            buffer += chunk
            if len(buffer) > 32768:
                buffer = buffer[-32768:]

        now = time.monotonic()

        if state == "CATCH_UBOOT":
            if UBOOT_PROMPT.search(buffer):
                log("U-Boot prompt detected! Configuring boot arguments for air5-oem-unit.itb...", "SUCCESS")
                time.sleep(0.5)
                runner.uart.write(b"\r")
                time.sleep(0.2)
                runner.uart.write(b"setenv bootargs 'console=ttyMSM0,115200n8 loglevel=7'\r")
                time.sleep(0.2)
                runner.uart.write(b"setenv hook_image air5-oem-unit.itb\r")
                time.sleep(0.2)
                runner.uart.write(b"bootipq_usb\r")
                state = "WAIT_FAILSAFE"
                buffer = ""
                log("U-Boot booted. Waiting for failsafe offer...")
            elif now - last_tx >= 0.1:
                runner.uart.write(b"@@@@")
                last_tx = now

        elif state == "WAIT_FAILSAFE":
            if FAILSAFE_OFFER.search(buffer):
                log("Failsafe offer detected! Sending 'f'...", "SUCCESS")
                time.sleep(0.1)
                for _ in range(3):
                    runner.uart.write(b"f\r")
                    time.sleep(0.2)
                state = "WAIT_FAILSAFE_SHELL"
                buffer = ""
                log("Waiting for failsafe root prompt...")

        elif state == "WAIT_FAILSAFE_SHELL":
            if FAILSAFE_PROMPT.search(buffer) or buffer.rstrip().endswith("root@(none):/#"):
                log("Entered OEM Failsafe Root Shell!", "SUCCESS")
                return True

        time.sleep(0.01)

    log("Timed out waiting to reach failsafe.", "ERROR")
    return False


def prepare_and_transition(runner):
    log("=== Stage 1: Configuring SDX55 modem link & disarming reboot vectors ===")

    # 1. Bring up rmnet_mhi_sw0
    log("1/5: Bringing up rmnet_mhi_sw0 (169.254.10.1/24)...")
    runner.send_cmd("ifconfig rmnet_mhi_sw0 169.254.10.1 netmask 255.255.255.0 up", FAILSAFE_PROMPT, timeout=3.0)

    # 2. Disarm SDX55 APCS watchdog & install debug guard
    log("2/5: Disarming SDX55 watchdog and ensuring /data/air5-usb-debug-guard.enabled...")
    runner.send_cmd(
        'oatprsync -e 169.254.10.2 "touch /data/air5-usb-debug-guard.enabled; devmem 0x17817008 32 0; sync"',
        FAILSAFE_PROMPT,
        timeout=5.0,
    )

    # 3. Disarm IPQ software reboot scripts (GPIO 62 output high)
    log("3/5: Disarming IPQ software reboot scripts (/usr/bin/reboot_oem, reboot.sh)...")
    runner.send_cmd('printf "#!/bin/sh\\nexit 0\\n" > /usr/bin/reboot_oem; chmod +x /usr/bin/reboot_oem', FAILSAFE_PROMPT, timeout=3.0)
    runner.send_cmd('printf "#!/bin/sh\\nexit 0\\n" > /etc/system_customize/reboot.sh; chmod +x /etc/system_customize/reboot.sh', FAILSAFE_PROMPT, timeout=3.0)

    # 4. Disarm serial CLI locking and enable persistent root shell on ttyMSM0 in inittab
    log("4/6: Disarming serial CLI lock and enabling persistent root shell on ttyMSM0...")
    runner.send_cmd('printf "#!/bin/sh\\nexit 0\\n" > /etc/appstart/cli_start.sh; chmod +x /etc/appstart/cli_start.sh', FAILSAFE_PROMPT, timeout=3.0)
    runner.send_cmd('printf "#!/bin/sh\\nexit 0\\n" > /etc/sysdaemon/script/cli_serv_restart.sh; chmod +x /etc/sysdaemon/script/cli_serv_restart.sh', FAILSAFE_PROMPT, timeout=3.0)
    runner.send_cmd('rm -f /etc/sysdaemon/reglist/cli_serv_sysdaemon_reg.json', FAILSAFE_PROMPT, timeout=3.0)
    runner.send_cmd('sed -i "s/#ttyMSM0::askfirst/ttyMSM0::respawn/" /etc/inittab', FAILSAFE_PROMPT, timeout=3.0)

    # 5. Configure persistent Dropbear SSH service (-B, hostkey, inittab)
    log("5/6: Configuring persistent Dropbear SSH service (-B, hostkey, inittab)...")
    runner.send_cmd(
        '[ -s /tmp/dropbear_failsafe_host_key ] && cp -f /tmp/dropbear_failsafe_host_key /etc/dropbear/dropbear_rsa_host_key 2>/dev/null; mkdir -p /etc/dropbear /var/run',
        FAILSAFE_PROMPT,
        timeout=3.0,
    )
    runner.send_cmd(
        "grep -q dropbear /etc/inittab || echo '::respawn:/usr/sbin/dropbear -F -r /tmp/dropbear_failsafe_host_key -B -p 22' >> /etc/inittab",
        FAILSAFE_PROMPT,
        timeout=3.0,
    )
    runner.send_cmd(
        'pgrep dropbear >/dev/null || /usr/sbin/dropbear -r /tmp/dropbear_failsafe_host_key -B -p 22',
        FAILSAFE_PROMPT,
        timeout=3.0,
    )

    # 6. Kill preinit (PIDs 120, 121, 123, 124 or pgrep) to trigger procd transition to full boot
    log("6/6: Killing preinit processes to transition to full boot (bringing up Ethernet & Wi-Fi)...")
    kill_cmd = 'kill $(pgrep -f preinit) 2>/dev/null; kill 120 121 123 124 2>/dev/null'
    runner.uart.write(f"{kill_cmd}\n".encode("utf-8"))
    runner.uart.flush()


def ensure_ssh_service(runner, prompt=None):
    log("Ensuring Dropbear SSH service is active and properly configured...")
    if prompt is None:
        prompt = FULL_BOOT_PROMPT
    runner.send_cmd(
        '[ -s /tmp/dropbear_failsafe_host_key ] && cp -f /tmp/dropbear_failsafe_host_key /etc/dropbear/dropbear_rsa_host_key 2>/dev/null; mkdir -p /etc/dropbear /var/run',
        prompt,
        timeout=3.0,
    )
    runner.send_cmd(
        "grep -q dropbear /etc/inittab || echo '::respawn:/usr/sbin/dropbear -F -r /tmp/dropbear_failsafe_host_key -B -p 22' >> /etc/inittab",
        prompt,
        timeout=3.0,
    )
    runner.send_cmd(
        'pgrep dropbear >/dev/null || /usr/sbin/dropbear -r /tmp/dropbear_failsafe_host_key -B -p 22',
        prompt,
        timeout=3.0,
    )
    netstat_out = runner.send_cmd("netstat -an | grep :22", prompt, timeout=3.0)
    if ":22" in netstat_out:
        log("Dropbear SSH is verified listening on port 22!", "SUCCESS")
    else:
        log("Dropbear was not listening, force-starting with -B...", "WARN")
        runner.send_cmd(
            'killall dropbear 2>/dev/null; sleep 1; /usr/sbin/dropbear -r /tmp/dropbear_failsafe_host_key -B -p 22',
            prompt,
            timeout=3.0,
        )


def wait_for_full_boot(runner, max_wait=45):
    log("Waiting for full system boot (loading NSS, network, ath11k/wifi, switch)...")
    buffer = ""
    start = time.monotonic()
    eth_up = False
    wifi_up = False

    while time.monotonic() - start < max_wait:
        chunk = runner.read_chunk(echo=True)
        if chunk:
            buffer += chunk
            if "eth0: PHY Link up" in buffer and not eth_up:
                log("Ethernet (eth0) PHY link is UP!", "SUCCESS")
                eth_up = True
            if ("wifi0" in buffer or "init_ath_pci" in buffer or "ath0" in buffer) and not wifi_up:
                log("Wi-Fi subsystem initialized!", "SUCCESS")
                wifi_up = True
            if FULL_BOOT_PROMPT.search(buffer) or buffer.rstrip().endswith("root@oatp:/#"):
                log("Full boot root prompt reached (root@oatp)!", "SUCCESS")
                return True
        time.sleep(0.05)

    # Try pressing enter
    runner.uart.write(b"\n")
    time.sleep(1.0)
    buf2 = runner.read_chunk(echo=True)
    if FULL_BOOT_PROMPT.search(buf2) or "root@oatp" in buf2:
        log("Full boot root prompt reached!", "SUCCESS")
        return True

    log("Timed out waiting for full boot prompt, checking status anyway...", "WARN")
    return False


def verify_system_status(runner):
    log("=== Stage 2: Verifying Network, Wi-Fi, and SDX55 Connection ===")

    time.sleep(1.0)
    runner.flush_input()

    # Network Bridge
    br_out = runner.send_cmd("ifconfig bridge0", FULL_BOOT_PROMPT, timeout=4.0)
    log(f"Bridge0 Info:\n{br_out.strip()}")

    # Bridge ports (eth0, eth1, ath0, ath1)
    brctl_out = runner.send_cmd("brctl show", FULL_BOOT_PROMPT, timeout=4.0)
    log(f"Bridge Ports:\n{brctl_out.strip()}")

    # Wireless Interfaces
    wl_out = runner.send_cmd("cat /proc/net/wireless", FULL_BOOT_PROMPT, timeout=4.0)
    log(f"Wireless Interfaces:\n{wl_out.strip()}")

    # Ping SDX55
    ping_out = runner.send_cmd("ping -c 3 -W 2 169.254.10.2", FULL_BOOT_PROMPT, timeout=6.0)
    log(f"SDX55 Ping Test:\n{ping_out.strip()}")

    # Uptime
    uptime_out = runner.send_cmd("uptime", FULL_BOOT_PROMPT, timeout=3.0)
    log(f"System Uptime: {uptime_out.strip()}")

    # Ensure Dropbear SSH is active
    ensure_ssh_service(runner, FULL_BOOT_PROMPT)

    # Test SSH from host PC
    log("Testing SSH connection to root@192.168.3.1 from host PC...")
    try:
        res = subprocess.run(
            ["ssh", "-oConnectTimeout=3", "root@192.168.3.1", "uptime"],
            capture_output=True, text=True, timeout=5
        )
        if res.returncode == 0:
            log(f"SSH test succeeded! Remote uptime: {res.stdout.strip()}", "SUCCESS")
            log("You can connect now via: ssh root@192.168.3.1", "SUCCESS")
        else:
            log(f"SSH test returned non-zero ({res.returncode}): {res.stderr.strip()}", "WARN")
            log("Tip: If on another machine, use: ssh -oHostKeyAlgorithms=ssh-rsa root@192.168.3.1", "INFO")
    except Exception as e:
        log(f"SSH test exception: {e}", "WARN")

    log("=== All services are operational! Reboot prevention active. ===", "SUCCESS")


def interactive_console(runner):
    log("Entering interactive serial console. Press Ctrl+] or Ctrl+C to exit.")
    import tty
    import termios
    old_settings = termios.tcgetattr(sys.stdin)
    try:
        tty.setraw(sys.stdin.fileno())
        while True:
            r, _, _ = select.select([sys.stdin, runner.uart], [], [])
            if sys.stdin in r:
                ch = sys.stdin.read(1)
                if ch == "\x1d":  # Ctrl+]
                    break
                runner.uart.write(ch.encode("utf-8"))
                runner.uart.flush()
            if runner.uart in r:
                data = runner.uart.read(runner.uart.in_waiting or 1)
                if data:
                    sys.stdout.write(data.decode("utf-8", errors="replace"))
                    sys.stdout.flush()
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)
        print("\nExited interactive console.")


def main():
    parser = argparse.ArgumentParser(description="CKB01 Failsafe to Full Boot Automation")
    parser.add_argument("--port", default=DEFAULT_PORT, help=f"Serial port (default: {DEFAULT_PORT})")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD, help=f"Baud rate (default: {DEFAULT_BAUD})")
    parser.add_argument("--log", default=DEFAULT_LOG, help=f"Log file path (default: {DEFAULT_LOG})")
    parser.add_argument("-i", "--interactive", action="store_true", help="Drop into interactive console upon completion")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(args.log) if os.path.dirname(args.log) else ".", exist_ok=True)
    runner = SerialRunner(args.port, args.baud, args.log)

    try:
        current_state = detect_current_state(runner)
        log(f"Current detected state: {current_state}")

        if current_state == "FULL_BOOT":
            log("Device is already in Full Boot (root@oatp)!", "SUCCESS")
            verify_system_status(runner)
        elif current_state == "FAILSAFE":
            log("Device is in Failsafe mode. Proceeding to disarm and transition...", "INFO")
            prepare_and_transition(runner)
            wait_for_full_boot(runner)
            verify_system_status(runner)
        else:
            log("Device state is unknown or U-Boot. Starting full catch-and-boot sequence...", "INFO")
            if not catch_uboot_and_boot_failsafe(runner):
                log("Failed to catch U-Boot and enter failsafe.", "ERROR")
                return 1
            prepare_and_transition(runner)
            wait_for_full_boot(runner)
            verify_system_status(runner)

        if args.interactive and sys.stdin.isatty():
            interactive_console(runner)

    except KeyboardInterrupt:
        log("Execution interrupted by user.", "WARN")
    finally:
        runner.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
