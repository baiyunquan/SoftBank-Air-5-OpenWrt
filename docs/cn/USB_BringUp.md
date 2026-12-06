# Air 5 新机：串口进入 U-Boot 并启用 U 盘启动

适用设备：**SoftBank Air 5 / OPPO CKB01（IPQ8072A + SDX55）**。本文按 `master` 当前的 USB IMG 打包方式编写，目标是让一台尚未设置 USB 引导的新机器，启动已经烧录好本项目镜像的外插 U 盘。

整条路径是：**串口拦截 U-Boot → 检查外插 U 盘 → 临时设置 `hook_image` 试启动 → 验证 OpenWrt → 保存 `hook_image` → 冷启动验证自动引导**。

## 1. 适用的 U-Boot 与镜像

已验证的本机引导程序为：

```text
U-Boot 2016.01 (Oct 26 2021 - 17:26:18 +0800)
```

这版 U-Boot 的 `bootipq_usb` 有两个阶段：

| 阶段 | 已从本机二进制确认的加载命令 | 作用 |
| --- | --- | --- |
| 外插盘优先 | `fatload usb 0 0x44000000 ${hook_image}` | 在本机分区解析规则下，读取 USB 设备 0 的第 1 分区 |
| 后备内部盘 | `fatload usb 0:0 0x44000000 uImage-initramfs.itb` | 经过模块初始化后，读取 SDX55 导出的整盘 FAT 启动镜像 |

两条路径加载后都执行 `bootm 0x44000000`。板级初始化还会设置 `bootcmd=bootipq_usb`，所以本方案使用它已有的 `hook_image` 入口。

公开备份中的 **2021-03-06 版 U-Boot** 只确认了固定 `usb 0:0` 路径，没有上述 hook 机制。新机器应先读取版本和环境；其他版本不能直接套用本文的持久化步骤。这里也没有已验证的 `uEnv.txt`、`boot.scr` 或 `extlinux.conf` 自动加载机制。

### 已烧录的 U 盘应是什么样

从 **Build Air 5 OpenWrt** 的成功运行下载完整产物，解压得到 `air5-ckb01-usb.img`，或先解压 `air5-ckb01-usb.img.gz`。IMG 应已作为**整盘镜像**写入 U 盘，写入后保留镜像自带的分区和文件系统。

| 位置 | 文件系统 / 标签 | 内容 |
| --- | --- | --- |
| MBR 分区表 | 第 1 分区从 LBA 2048 开始 | 给本机外插优先路径使用 |
| 第 1 分区 | FAT16，`AIR5BOOT`，256 MiB | 根目录 `/uimage-initramfs.itb` |
| 第 2 分区 | ext4，`AIR5ROOT`，初始 1024 MiB | 同一次构建的可写 OpenWrt 根文件系统 |

完整双分区 IMG 为 **1281 MiB**。若产物报告为 RAM-only / recovery，只有约 257 MiB 且没有第 2 分区，就不能预期配置持久化。以该次产物的 `usb-image-report.json`、`source-versions.txt`、`config.buildinfo` 和校验文件为准；正在编译的 Actions 尚不代表已有可用镜像。

在电脑文件管理器中确认第一分区根目录有 `uimage-initramfs.itb`。历史记录使用 `uImage-initramfs.itb`；**FAT 文件名不区分大小写**，二者可对应同一个文件。本文统一使用产物的小写名称。

新版 FIT 和 AIR5ROOT 必须来自同一次构建。更新已有持久根 U 盘时，仅替换 ITB 可能留下不兼容的根文件系统和内核模块；完整重新写盘的方法见 [CKB01_USB_BRINGUP.md](CKB01_USB_BRINGUP.md)。

## 2. 打开串口并拦截 U-Boot

前提是设备端串口已正确接好，电脑能识别 USB 转 TTL 适配器。本文不指定未经确认的板上针序或电平。

串口参数：**115200 baud、8 数据位、无校验、1 停止位（8N1），关闭软/硬件流控**。关闭其他占用同一串口的终端或后台采集程序。

Linux 电脑可先查看端口，再打开终端；将示例设备名替换为实际串口：

```sh
ls -l /dev/serial/by-id/
picocom -b 115200 --flow n --parity n --databits 8 --stopbits 1 /dev/ttyUSB0
```

Windows 串口终端设置相同参数，选择实际 COM 口。建议开启串口日志保存，以便保留原始环境和启动过程。

操作顺序：

1. Air 5 断电，插好已烧录的 U 盘，先打开电脑串口终端。
2. 给 Air 5 上电，同时反复发送 **`@@@@`**，即连续 4 个 ASCII `@`，不需要在四个字符后按回车。
3. 直到出现可交互提示符 **`IPQ807x#`**，立即停止发送 `@`。仅看到 U-Boot 版本横幅还不算进入命令行。
4. 如残留输入使第一行报未知命令，清空当前输入行，再从下一节的 `version` 开始逐条输入。

进入 U-Boot 后，本指南的命令均需按 Enter 执行；复制命令时不包含 `IPQ807x#` 提示符。

### 如果已经进入 Linux / failsafe

若已看到 `Starting kernel`、Linux 或原厂登录界面，当前启动已越过 U-Boot 拦截窗口。保持终端打开，完整断电约 10 秒后重新上电，再发送 `@@@@`。

看到下面提示时输入 `f` 再按 Enter，进入的是 **Linux failsafe**：

```text
Press the [f] key and hit [enter] to enter failsafe mode
```

`root@(none):/#` 这类 root shell 与 `IPQ807x#` 不同。`f` 不能从 Linux 返回 U-Boot，`setenv` / `saveenv` 也应在 U-Boot 命令行执行。进入 failsafe 后可保留日志，再按上述断电方式重新拦截。

## 3. 保存环境记录并核对外插盘

以下命令在 **U-Boot** 执行：

```text
version
printenv
usb start
usb storage
fatls usb 0:1 /
```

把 `version` 和完整 `printenv` 输出保存到电脑，尤其记录 `bootcmd`、`bootargs` 以及 `hook_image` 原先的值或“未定义”状态。这是环境文本记录，并非整片 SPI 备份。

本机新设置前曾读到：

```text
bootcmd=bootipq_usb
bootargs=console=ttyMSM0,115200n8 loglevel=0
## Error: "hook_image" not defined
```

检查 `usb storage`：已验证的实机中，设备 0 是外插大容量 U 盘；设备 1 是约 29 MiB 的 `Linux File-Stor Gadget`。品牌、容量和编号均应以本机输出为准。`fatls usb 0:1 /` 必须能列出新镜像的 `uimage-initramfs.itb`。

如果编号不同，可用 `fatls usb 1:1 /` 等只读命令确认其他盘，但本文的厂商 hook 路径固定使用 **设备 0**，不是自动遍历所有 USB 存储。先通过完整冷启动、检查外插盘连接和减少其他 USB 设备，确认设备 0 对应正确的盘，再继续保存引导设置。

`usb 0:1` 表示设备 0 的第 1 分区，`usb 0:0` 表示整盘文件系统访问；后者不是存放 U-Boot 的“USB 分区 0”。

## 4. 先做一次临时 USB 启动

确认上一节的盘和文件正确后，在 **U-Boot** 执行：

```text
setenv hook_image uimage-initramfs.itb
setenv bootargs 'console=ttyMSM0,115200n8 loglevel=7'
printenv bootcmd bootargs hook_image
bootipq_usb
```

本节只修改 RAM 中的环境，**尚未执行 `saveenv`**。提高日志级别是为了观察首次启动。

使用厂商 `bootipq_usb`，保留其在 `bootm` 前执行的板级初始化。历史上的 `fatload` + `bootm` 直接加载虽曾进入 Linux，不能据此认定它与厂商完整路径等价。

启动后至少等待网络服务完成初始化，再按 Enter 获取 root shell。首次 ART/无线初始化可能较慢；不要因暂时没有 Wi-Fi 就立即反复断电。

## 5. 确认启动了新系统和 USB 持久根

以下命令在 **OpenWrt root shell** 执行：

```sh
uname -r
cat /etc/openwrt_release
ubus call system board
tr '\000' '\n' < /sys/firmware/devicetree/base/compatible
cat /proc/mounts
cat /tmp/ckb01-usb-root
df -h / /boot
ip -br addr
```

应核对：

- model 为 `OPPO CKB01 (SoftBank Air 5)`，compatible 包含 `oppo,ckb01`。
- 内核及源码身份与这次构建产物一致。当前 `master` 源码目标为 Linux **6.18.64**；历史成功启动日志为 6.18.55，不要将旧版本号当作新产物的验收条件。原厂 IPQ 系统是 4.4.60。
- 完整 IMG 正常启动时，`/` 来自 U 盘第 2 分区、类型为 ext4，`/boot` 来自同盘第 1 分区、类型为 vfat 且只读。设备名可能为 `sda` 或其他 `sd*`，不能仅按名字认定启动来源。
- `/tmp/ckb01-usb-root` 记录实际 root 和 boot 设备。根分区首次启动会尝试扩容，是否完成以日志和 `df` 为准。

串口若出现 `ckb01-init: starting RAM recovery; changes will not persist`，或 `/` 是 tmpfs，则已经进入 RAM 回退。此时能够登录也不代表 AIR5ROOT 已生效；先检查分区标签、挂载错误及 FIT/rootfs 是否匹配。

接网线到机身 **LAN2**，电脑设 DHCP，通常获得 `192.168.5.100–249`，管理页面为 `http://192.168.5.1/`。机身 **LAN1** 是 DHCP WAN。双频 AP 为 `Air5-2G` / `Air5-5G`，初始密码 `Air5-OpenWrt`，在本机 ART 校准通过后初始化。

初次设置 root 密码可在串口执行 `passwd`。在确认的 ext4 持久根中修改配置才可跨重启保存。完整系统启动后观察至少 3 分钟，确认没有此前约两分钟的复位现象；启动成功与蜂窝注册、拨号成功分别验收。

## 6. 保存 hook_image，让以后自动从 U 盘启动

完成试启动及上一节检查后，保持 U 盘插着，完整断电约 10 秒，再打开串口、上电并发送 `@@@@` 进入 U-Boot。

`saveenv` 会保存整个当前环境，因此本节在冷启动后**只修改 `hook_image`**，让原厂 `bootargs` 保持原值：

```text
printenv bootcmd bootargs hook_image
setenv hook_image uimage-initramfs.itb
saveenv
printenv bootcmd bootargs hook_image
bootipq_usb
```

确认 `saveenv` 没有报告擦写、CRC 或保存错误，且读回为：

```text
bootcmd=bootipq_usb
hook_image=uimage-initramfs.itb
```

这一步保存的是 **IPQ 的 APPSBLENV 环境区**，不会替换 U-Boot 程序、ART 或 SDX55 内部 FIT。无需添加 `uEnv.txt`，也无需把 IMG 写入内部闪存。

最后再完整断电约 10 秒，保留 U 盘重新上电，**这次不发送 `@@@@`**，验证它自动启动同一个 OpenWrt，并重复检查内核身份和 `/` 的 ext4 挂载。新建的配置是否保留，也应在这次启动后确认。

## 7. 常见问题和回退

| 现象 | 检查方向 |
| --- | --- |
| 串口乱码 / 只有输出没有输入 | 核对实际串口、115200 8N1、关闭流控、TX/RX 和是否有其他程序占用 |
| `No boot file defined` | `hook_image` 未定义，文件名宏展开为空；核对 `printenv` |
| `Invalid partition 1` | 查询第 1 分区失败；核对是否误用了旧的整盘 FAT 镜像、MBR 是否存在、设备编号是否正确，不是还需要寻找“U-Boot 分区 0” |
| `fatls` 找不到 ITB | 核对外插盘编号、分区和文件是否在根目录；IMG 应按整盘写入，而非作为普通文件复制进去 |
| 临时启动成功，下一次又进原厂 | 核对 `saveenv` 是否成功，冷启动读回 `hook_image`；仅 `setenv` 不会跨断电保存 |
| 进入原厂 CLI / `Mode Switch` 不断重试 | 用 `uname -r` 确认运行位置，保存完整上电日志；这些业务消息不代表机器仍停在 U-Boot |
| 卡在早期初始化 / 进入 RAM recovery | 查 `ckb01-init:` 日志、AIR5ROOT 标签和根文件系统；使用同一次构建的完整双分区 IMG |
| 启动约两分钟后复位 | 保存完整串口日志，检查 SDX55 管理链路和 TCP 19888 心跳；用 `ckb01-diag` 采集，不能以“枚举到 PCIe”代替通信通过 |

**临时回原厂：** 断电后拔掉外插 U 盘，再完整重新上电，使用模块内原厂启动路径。它不要求重新刷写内部固件。

**撤销本次持久设置：** 若原来的 `hook_image` 未定义，进入 U-Boot 后执行：

```text
setenv hook_image
saveenv
```

若原来已经有其他值，按第 3 节保存的记录恢复该值再 `saveenv`。外插加载或 `bootm` 返回失败时存在后备路径，但 Linux 接管后崩溃不保证自动回到原厂，仍需通过拔盘、完整断电回退。

## 8. 依据与进一步阅读

- [USB 镜像与持久根说明](CKB01_USB_BRINGUP.md)、[USB 打包脚本](../../scripts/ckb01-usb-image.py)、[早期根切换补丁](../../patches/tree/ckb01/0005-generic-initramfs-pivot-sda2.patch)。
- [MHI 配置及限制](CKB01_MHI_MAINLINE.md)、[OEM / ADB 管理](CKB01_OEM_MANAGEMENT.md)、[DIAG / EFS](CKB01_DIAG_EFS.md)。
- 配套研究工作区的原始证据（不随本构建仓库分发）：`research/UNIT_UBOOT_USB_BOOT_ANALYSIS.md`、`research/unit-uboot-20211026/critical-path-annotated.txt`、`research/USB_BOOT_SESSION_20261019.md`、`serial_logs/openwrt-boot-20261019-212727.*`。它们分别记录本机二进制控制流和经 `hook_image` / `bootipq_usb` 进入 CKB01 OpenWrt 的实机过程。

这些记录验证了上述本机引导机制；它们不能替代其他 U-Boot 版本或某个新构建 IMG 的实机验收。
