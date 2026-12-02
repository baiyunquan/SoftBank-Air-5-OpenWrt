#!/usr/bin/env python3
"""CKB01 串口入口：先尝试 @@@@，否则在提示窗口发送 f + Enter。"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time


ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")
# Match an interactive prompt, never just the U-Boot version banner.
UBOOT_PROMPT = re.compile(
    r"(?:^|\n)[ \t]*(?:IPQ[\w.-]+[ \t]*#|U-?Boot[ \t]*[>#]|=>)[ \t@]*$",
    re.IGNORECASE,
)
FAILSAFE_OFFER = re.compile(
    r"Press\s+the\s+\[f\]\s+key|to\s+enter\s+failsafe\s+mode",
    re.IGNORECASE,
)
FAILSAFE_ENTERED = re.compile(r"-\s*failsafe\s*-|FAILSAFE MODE active", re.IGNORECASE)
ROOT_PROMPT = re.compile(r"(?:^|\n)[ \t]*root@[^\s:]+:[^\n]*#[ \t]*$")
LINUX_STARTED = re.compile(
    r"Starting kernel|Booting Linux|Linux version\s|Uncompressing Linux|"
    r"Press\s+the\s+\[f\]\s+key|BusyBox v|Mode Switch:|Welcome To Cli",
    re.IGNORECASE,
)


def positive_number(value):
    number = float(value)
    if not 0 < number < float("inf"):
        raise argparse.ArgumentTypeError("必须是大于 0 的有限数字")
    return number


def arguments():
    parser = argparse.ArgumentParser(
        description="先发送 @@@@ 尝试 U-Boot；失败时在 failsafe 窗口发送 f+Enter，进入后退出。",
        epilog="先启动本程序，再给 Air 5 断电上电。退出后可用 picocom/minicom 接管串口。",
    )
    parser.add_argument("--port", help="串口路径，例如 /dev/ttyUSB0；默认寻找唯一 USB 串口")
    parser.add_argument("--baud", type=int, default=115200, help="波特率，默认 115200，8N1")
    parser.add_argument("--timeout", type=positive_number, default=180.0, help="总等待秒数，默认 180")
    parser.add_argument(
        "--uboot-wait", type=positive_number, default=15.0,
        help="收到首批启动输出后尝试 @@@@ 的秒数，默认 15；检测到 Linux 则提前结束尝试",
    )
    parser.add_argument("--log", type=Path, help="日志路径，默认项目 serial_logs/ 下按时间创建")
    args = parser.parse_args()
    if args.baud <= 0:
        parser.error("--baud 必须大于 0")
    return args


def select_port(requested, list_ports):
    if requested:
        return requested
    ports = [port for port in list_ports.comports() if port.vid is not None]
    if len(ports) != 1:
        available = ", ".join(f"{p.device} ({p.description})" for p in ports) or "无"
        raise RuntimeError(f"无法确定唯一 USB 串口：{available}；请通过 --port 指定")
    return ports[0].device


def notice(message):
    print(f"\n[CKB01] {message}", file=sys.stderr, flush=True)


def run(args, serial, list_ports):
    port = select_port(args.port, list_ports)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_path = args.log or Path(__file__).resolve().parent.parent / "serial_logs" / f"ckb01-{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    # Set line states before open; no flow control or deliberate reset pulse.
    uart = serial.Serial(
        port=None, baudrate=args.baud, bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_ONE,
        timeout=0.02, write_timeout=1, xonxoff=False, rtscts=False,
        dsrdtr=False, exclusive=True,
    )
    uart.dtr = False
    uart.rts = False
    uart.port = port

    # Refuse to overwrite an existing log. RX hex preserves every received byte.
    with log_path.open("x", encoding="utf-8", buffering=1) as log:
        def event(kind, **fields):
            record = {"utc": datetime.now(timezone.utc).isoformat(), "event": kind, **fields}
            log.write(json.dumps(record, ensure_ascii=False) + "\n")

        def transmit(payload):
            count = uart.write(payload)
            if count != len(payload):
                raise RuntimeError(f"串口短写：{count}/{len(payload)}")
            uart.flush()
            event("tx", hex=payload.hex(), text=payload.decode("ascii"))

        try:
            uart.open()
            uart.reset_input_buffer()
            event("open", port=port, baud=args.baud)
            notice(f"串口 {port}，{args.baud} 8N1；日志：{log_path}")
            notice("即将发送 @@@@；现在给设备断电再上电。Ctrl+C 可随时退出。")

            started = time.monotonic()
            deadline = started + args.timeout
            first_output = None
            state = "uboot"
            transcript = ""
            failsafe_ready = False
            failsafe_key_seen = False
            failsafe_key_deadline = None
            last_tx = started
            transmit(b"@@@@")  # The first transmitted bytes must be exactly these four bytes.

            while time.monotonic() < deadline:
                data = uart.read(min(8192, max(1, uart.in_waiting)))
                now = time.monotonic()
                if data:
                    event("rx", hex=data.hex(), text=data.decode("utf-8", errors="replace"))
                    sys.stdout.buffer.write(data)
                    sys.stdout.buffer.flush()
                    clean = ANSI.sub("", data.decode("utf-8", errors="replace"))
                    transcript = (transcript + clean).replace("\x00", "").replace("\r", "\n")[-65536:]
                    # Ignore echoed @@@@ while waiting for the user to power on.
                    if first_output is None and clean.strip("@\x00\r\n \t"):
                        first_output = now

                    # Process reception before scheduling any further transmission.
                    if UBOOT_PROMPT.search(transcript):
                        event("success", mode="uboot")
                        notice("已进入 U-Boot 提示符；停止发送并关闭串口。")
                        return 0

                    if FAILSAFE_ENTERED.search(transcript) and not failsafe_ready:
                        failsafe_ready = True
                        state = "failsafe-shell"
                        event("mode", mode=state)
                        notice("已检测到 failsafe，等待 root shell 提示符；不再发送按键。")

                    if failsafe_ready and ROOT_PROMPT.search(transcript):
                        event("success", mode="failsafe")
                        notice("已进入 failsafe root shell；关闭串口，程序结束。")
                        return 0

                    if not failsafe_ready:
                        if FAILSAFE_OFFER.search(transcript) and not failsafe_key_seen:
                            failsafe_key_seen = True
                            failsafe_key_deadline = now + 2.0
                            state = "failsafe-key"
                            event("mode", mode=state)
                            notice("未进入 U-Boot；收到 failsafe 提示，发送 f + Enter。")
                            transmit(b"f\r")
                            last_tx = now
                        elif state == "uboot" and LINUX_STARTED.search(transcript):
                            state = "wait-failsafe"
                            event("mode", mode=state)
                            notice("已进入 Linux；停止 @@@@，等待 failsafe 按键窗口。")

                if state == "uboot":
                    if first_output is not None and now - first_output >= args.uboot_wait:
                        state = "wait-failsafe"
                        event("mode", mode=state)
                        notice("U-Boot 等待时间已到；等待 failsafe 按键窗口。")
                    elif now - last_tx >= 0.10:
                        transmit(b"@@@@")
                        last_tx = now
                elif state == "failsafe-key":
                    if now >= failsafe_key_deadline:
                        state = "wait-failsafe-shell"
                        event("mode", mode=state)
                        notice("failsafe 按键发送结束，等待进入标志及 root 提示符。")
                    elif now - last_tx >= 0.15:
                        # Bound retries to the short key window, never a whole boot.
                        transmit(b"f\r")
                        last_tx = now

            event("timeout", mode=state)
            if failsafe_ready:
                notice("已看到 failsafe 标志，但未等到 root 提示符；超时退出，请查看日志。")
            else:
                notice("未确认进入 U-Boot 或 failsafe；超时退出。请先启动程序再重新给设备上电。")
            return 2
        except KeyboardInterrupt:
            event("interrupted")
            notice("已取消并释放串口。")
            return 130
        except Exception as error:
            event("error", message=str(error))
            raise
        finally:
            if uart.is_open:
                uart.close()


def main():
    args = arguments()
    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        notice("缺少 pyserial，请安装后重试：python3 -m pip install pyserial")
        return 1
    try:
        return run(args, serial, list_ports)
    except (OSError, RuntimeError, serial.SerialException) as error:
        notice(f"错误：{error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
