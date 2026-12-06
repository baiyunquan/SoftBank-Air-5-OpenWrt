# Air 5 Serial Boot Entry Utility

Program: project tools directory [`tools/ckb01_enter_boot.py`](../../tools/ckb01_enter_boot.py). The host has `pyserial` 3.5 installed, and the current Prolific serial port is `/dev/ttyUSB0`.

## Execution

Close `picocom`, `minicom`, or any other program currently holding the serial port, then run:

```sh
cd /home/liaic/Documents/softbank_air5
python3 tools/ckb01_enter_boot.py --port /dev/ttyUSB0
```

**Start the program first, then power-cycle the Air 5.** Default settings are 115200, 8N1, with a maximum wait of 180 seconds. If only one USB serial port is attached, `--port` can be omitted. The current local user has serial port permissions and does not require `sudo`.

You may use a persistent serial path that does not change across replugs:

```sh
python3 tools/ckb01_enter_boot.py --port /dev/serial/by-id/usb-Prolific_Technology_Inc._USB-Serial_Controller_D-if00-port0
```

## Detailed Behavior

1. The initial payload sent is strictly `@@@@` without a trailing carriage return, retried at 100 ms intervals.
2. After receiving the first valid output, it continues attempting for up to 15 seconds; if Linux boot is detected, it stops sending `@@@@` early.
3. When the `Press the [f] key...` prompt appears, it sends `f\r` (`f` plus Enter), retrying briefly for up to 2 seconds. Once the failsafe entry marker is received, it immediately stops sending keys and waits for the root prompt.
4. Once an interactive U-Boot prompt such as `IPQ807x#`, or the root shell prompt after the failsafe marker, is confirmed, it closes the serial port and exits. Seeing only the U-Boot version banner or the failsafe prompt text does not count as success.
5. The utility only sends `@@@@` and `f\r`; it does not run boot commands or modify the environment, and it does not automatically reboot the device. After it exits, you can take over with a serial terminal.

If launched when the system has already finished booting, the key-press window has usually passed and a power cycle is required. `Ctrl+C` exits immediately. Add `--timeout 300` for a longer wait timeout, or `--uboot-wait 30` for a longer U-Boot attempt window.

Example of taking over the console (when `picocom` is installed):

```sh
picocom -b 115200 /dev/ttyUSB0
```

By default, logs are saved to `serial_logs/ckb01-<timestamp>.jsonl` in this project, recording the UTC timestamp, raw hex, and text of every send/receive event. You can specify a new file with `--log <filename>.jsonl`. Exit codes: `0` entered target mode successfully; `1` serial or file error; `2` wait timeout; `130` cancelled by user.
