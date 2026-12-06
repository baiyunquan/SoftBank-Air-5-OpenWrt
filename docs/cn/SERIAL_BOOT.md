# Air 5 串口入口程序

程序：项目工具目录 [`tools/ckb01_enter_boot.py`](../../tools/ckb01_enter_boot.py)。本机已有 pyserial 3.5，当前 Prolific 串口为 `/dev/ttyUSB0`。

## 执行

先关闭 picocom、minicom 等正在占用串口的程序，然后运行：

```sh
cd /home/liaic/Documents/softbank_air5
python3 tools/ckb01_enter_boot.py --port /dev/ttyUSB0
```

**先启动程序，再给 Air 5 断电上电。** 默认 115200、8N1，最长等待 180 秒。只有一个 USB 串口时也可以省略 `--port`。本机当前用户有串口权限，不需要 sudo。

可以使用不会随插拔改变的串口路径：

```sh
python3 tools/ckb01_enter_boot.py --port /dev/serial/by-id/usb-Prolific_Technology_Inc._USB-Serial_Controller_D-if00-port0
```

## 具体行为

1. 第一次发送的内容严格为 `@@@@`，不带回车；以 100 ms 间隔重试。
2. 收到首批有效输出后，最多继续尝试 15 秒；检测到 Linux 启动则提前停止 `@@@@`。
3. 出现 `Press the [f] key...` 提示时，发送 `f\r`，即 f 加 Enter，最多在 2 秒内短暂重试。收到 failsafe 进入标志后立即停止按键，等待 root 提示符。
4. 确认 `IPQ807x#` 等 U-Boot 交互提示符，或 failsafe 标志之后的 root shell 提示符，就关闭串口并退出。仅看到 U-Boot 版本、failsafe 提示文字不算成功。
5. 程序仅发送 `@@@@` 和 `f\r`，不执行引导命令或修改环境。不会自动重启设备。退出后可重新用串口终端接管。

如果从已经启动完成的系统中运行，通常已错过按键窗口，需要重新上电。Ctrl+C 立即退出。需要更长等待时间时加 `--timeout 300`；需要更长 U-Boot 尝试时间时加 `--uboot-wait 30`。

接管示例（安装有 picocom 时）：

```sh
picocom -b 115200 /dev/ttyUSB0
```

日志默认保存到本项目 `serial_logs/ckb01-时间.jsonl`，记录每次收发的 UTC 时间、原始十六进制和文字。也可以用 `--log 文件名.jsonl` 指定新文件。退出码：0 成功进入目标模式；1 串口或文件错误；2 等待超时；130 用户取消。

