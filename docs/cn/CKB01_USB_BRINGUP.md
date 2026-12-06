# OPPO CKB01 / SoftBank Air 5 USB 启动适配说明

本镜像为 CKB01 的初始板级移植版本。编译通过与 FIT 校验通过，并不代表物理网口或 SDX55 已经通过实机硬件测试。

## 启动与网络默认配置

- 保留可正常工作的原厂 U-Boot。将完整的 `air5-ckb01-usb.img` 写入**整块外置 U 盘**，在 Air 5 断电状态下插入 U 盘后再上电。该流程无需执行交互式 U-Boot 命令。镜像提供 MBR 分区表以及包含 FAT16 与 `/uimage-initramfs.itb` 的可引导主分区 1。下载后请核对 `sha256sums`。
- 引导分区与根文件系统分离：分区 1（`AIR5BOOT`，FAT16）存放 FIT 镜像；分区 2（`AIR5ROOT`，ext4）存放可写的 OpenWrt 根文件系统。系统设置和已安装软件包会持久保存在分区 2 中。FIT 内同时包含一个 RAM 恢复根文件系统，用于在持久根缺失或不可用时应急启动。
- 物理口 LAN1 规划为 `wan`（DHCP 客户端，启用 NAT）。物理口 LAN2 规划为 `lan`，管理地址为 **192.168.5.1/24**，DHCP 地址池为 **192.168.5.100–249**。SSH 与 LuCI 采用常规 OpenWrt 首次启动默认设置。
- 经硬件确认的端口映射：交换机端口 1 / PHY8 = 物理 LAN1（WAN）；交换机端口 2 / PHY9 = 物理 LAN2（管理 LAN）。
- ath11k 分支在校验本机 ART 后会配置 `Air5-2G` / `Air5-5G`（WPA2 AES 密钥 `Air5-OpenWrt`，国家代码 CN，HE20/HE80）。NSS Wi-Fi 加速与自动蜂窝拨号会话保持禁用状态。参见[无线实现与实机证据](CKB01_WIFI_PORTING.md)。

### 完整 IMG 下载与写入

构建成功后，从 Actions 下载 `ckb01-usb-image-<builder SHA>` 并解压。需要写入的文件是 **`air5-ckb01-usb.img`**，而不是 artifact ZIP 压缩包或单独的 ITB 文件。完整的持久根磁盘镜像大小为 1281 MiB：包含 1 MiB 的 MBR/对齐区域、256 MiB 的 FAT16 引导分区以及 1024 MiB 的 ext4 根分区。首次启动时，分区 2 及其文件系统会自动扩容以利用 U 盘剩余容量。带有警告标记的 RAM-only 镜像大小为 257 MiB 且不包含分区 2；请查阅 `usb-image-report.json`，切勿直接假定其具备持久存储能力。

在 Linux 上，先通过 `lsblk` 识别 U 盘设备并卸载其已挂载的分区，然后写入镜像（此操作会清除目标驱动器原有的分区布局）：

```sh
sha256sum -c sha256sums
# 将 /dev/sdX 替换为 U 盘整盘设备，切勿使用 /dev/sdX1。
sudo wipefs --all /dev/sdX
sudo dd if=air5-ckb01-usb.img of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

也可以使用原始磁盘镜像写入工具的磁盘镜像模式写入该 IMG。写入完成后切勿再次格式化 U 盘。安全弹出 U 盘，在 Air 5 断电时插入设备，然后上电。预期启动路径为现有的原厂 `bootipq_usb` 自动加载器。MBR 布局仍需进一步的实机启动验证。

### 早期启动与持久根恢复

PID-1 `/init` 会先挂载 proc/sysfs，随后在查找 USB 磁盘之前使用 OpenWrt 的 kmodloader 加载 `/etc/modules-boot.d/`。模块加载调用设有 20 秒超时。之后程序会使用整数 `sleep 1` 最多等待 30 秒，查找带有 `AIR5ROOT` 卷标的唯一分区 2；该过程不假定磁盘设备名固定为 `sda`。它直接依据 sysfs 创建块设备节点，不依赖 hotplug。固件中已显式包含 `blkid` 软件包与 USB 启动模块；对于采用 UAS 传输协议的 U 盘，也会在早期加载 UAS 存储驱动。对不含 `blkid` 的已有构建进行修复时，可通过共享卷标辅助脚本调用其已有的 `/sbin/block info`，无需替换系统库。

如果该分区能够以 ext4 挂载，且包含 OpenWrt init 以及与当前运行内核匹配的内核模块，`/init` 会卸载 proc/sysfs 并切换至该可写根文件系统。常规启动服务会将同一块磁盘上的 `AIR5BOOT` 以只读方式挂载到 `/boot`。根分区由 initramfs 脚本动态选择；设备树中不再硬编码 `root=/dev/sda2` 或无限期内核 `rootwait`。

若遇到卷标缺失/歧义、挂载错误或根文件系统不兼容的情况，脚本会输出 `ckb01-init:` 消息并选择 RAM 恢复模式。执行 RAM 拷贝**之前**会先卸载 proc/sysfs，并在拷贝遍历时显式排除 `/proc`、`/sys` 和 `/new_root`。RAM 恢复模式下的配置修改不会在重启后保留。

启动完成后，可检查实际的挂载状态：

```sh
cat /proc/mounts
cat /tmp/ckb01-usb-root
df -h / /boot
```

持久模式下 `/` 为 ext4，`/boot` 为只读 vfat；RAM 模式下 `/` 为 tmpfs，且没有受控挂载的 `/boot`。务必同时部署同一次构建产出的 FIT 与 rootfs。仅替换 FIT 可能导致现有根分区上残留不兼容的内核模块。写入完整的 IMG 会覆盖现有配置，因此在升级已配置好的 U 盘前请先备份旧的 rootfs。

### 持久根属主权限与无线启动

rootfs 压缩包内记录了 root:root 属主。CI 必须在**同一个 fakeroot 会话**中解压压缩包并执行 `mkfs.ext4 -d`；以普通 runner 用户身份解压会悄然将 uid/gid 1001 写入镜像文件。特别是，除非 `/usr/share/acl.d/*.json` 的属主为 root:root，否则 ubusd 会拒绝加载它们，进而导致 hostapd / wpa_supplicant 无法发布其 ubus 对象。镜像检查流程会通过 debugfs 读取实际的 ext4 wpad ACL inode；即使检查失败，也会保留 IMG/GZ 并报告警告，而不会丢弃镜像。

`S09ckb01-caldata` 会在 S10boot 加载 ath11k 之前重新读取并校验本机的 ART。校准文件会持久保存在 ext4 上，但其 `/tmp` 状态文件不会跨重启保留；当校准文件已存在时，仅靠固件热插拔无法重建该状态。该服务在每次启动时都会恢复此状态，且不会写入 ART。`S14ckb01-heartbeat` 会单独在前台监管运行在 TCP19888 的 uhttpd；精确的 SDX55-to-IPQ 入站规则会独立于 LAN/WAN 允许其流量通过。默认配置还将 `169.254.10.1/32` 保留在 netifd 的 loopback 地址列表中。仅在早期执行 `ip addr add` 是不够的：netifd 初始化 loopback 时会移除未配置在列表中的地址，即使此时 uhttpd 仍在监听。请与常规的 `127.0.0.1/8` 地址一并保留。

AP 达到 `AP-ENABLED`、监听端口接受本地 HTTP 请求，或者 MHI 接口被枚举出来，这些都属于各自独立的观测结果。它们均不能证明 SDX55 传输通道已经完成 QMI/RPC 消息交互，也不能证明模块的重启监控器已得到满足。

2026-10-19 的硬件日志仅在插入此前整盘 FAT16 格式的 U 盘时出现了 `** Invalid partition 1 **`，随后进入原厂 `SBAir5, CKB01_11.B.003_291_202304012310` 登录界面。那次启动并未运行新的 OpenWrt 系统。旧镜像没有 MBR 分区表项。U-Boot 2016 的分区代码在分区查找失败时正是输出这条错误；新镜像提供了显式的分区 1，不再依赖从 SDX55 虚拟磁盘推断出的整盘 FAT 处理方式。FIT 内容保持不变。成功启动新内核时应可看到 Linux 6.18.55 / OpenWrt 标识，而非原厂 CLI。所提供日志中的 LTE 附着消息来自原厂固件。

### 可选手动恢复

此步骤仅适用于可访问 U-Boot 控制台的设备；预期自动启动流程无需此操作。请先枚举 `usb storage` 并使用 `fatls` 查看内容。例如，**仅当外置 U 盘为设备 0、分区 1 时**：

```text
usb reset
fatls usb 0:1
fatload usb 0:1 0x44000000 uimage-initramfs.itb
bootm 0x44000000#config@1
```

请使用实际查到的 USB 设备编号；所提供的 IMG 始终包含分区 1。`config@hk09` 与默认的 `config@1` 引用相同的内核与 DTB。内核加载/入口地址为 `0x41000000`；打包工具会拒绝占用范围触及 `0x44000000` FIT 缓冲区的内核体积。

## 板级硬件证据与限制

- 原始 FDT：HK09，board-id 8，512 MiB RAM，PCIe 位于 `0x20000000`，PERST GPIO58，MDIO GPIO68/69，PHY 地址 8/9。
- 本地 OEM 工程记录标明了 PHY8/9 处的 QCA807x 与 BMCR 软复位。新 DTS 在 PSGMII 模式下使用 QCA807x 封装配置。主线驱动会识别出实际的 QCA8072/QCA8075 PHY ID。未确认的外部 PHY 复位 GPIO 保持原厂引导程序配置的状态。
- CKB01 U-Boot DTS 提供了复位/WPS GPIO60/15、状态 LED GPIO42/43 以及 RJ45 LED 使能 GPIO17。这些引脚仍待硬件实机确认。
- SPI NOR 使用 SMEM 分区解析。请按 `0:ART`/`ART` 卷标定位 ART，切勿使用固定 MTD 编号。原厂分区表描述 ART 位于 `0x2a0000`，长度 `0x40000`（262144 字节）。
- Air 5 原厂 `read_caldata_to_fs.sh` 确立了 ART 偏移 `0x1000` 与长度 `0x20000`；镜像在运行时读取并校验该切片。Air 5 原厂 BDF 已打包为 `OPPO-CKB01` 变体。实际射频工作状态仍待硬件验证。
- 有效的引导程序 MAC 地址将被保留。否则 MAC 会依据本机 ART 摘要派生，其次依据 SoC 序列号；若两者均不可得，则采用临时的随机本地管理地址。`/tmp/ckb01-mac-source` 会记录其来源。

## 启动后采集证据

```sh
ckb01-diag
ckb01-art-backup /tmp/air5-art.bin
```

`ckb01-diag` 会输出生成的 `/tmp/ckb01-diag-*.tar.gz` 路径，其中包含日志、网络/PHY/PCI/MHI 状态、运行中的 DTB、分区信息以及 ART 大小/哈希。它不包含 ART 原始字节。单独的备份命令会读取带标签的 ART 分区并检查预期的 256 KiB 大小。

后续硬件检查请按以下顺序进行：

1. 进行三次冷启动 USB 引导，并保持至少十分钟运行时间且无看门狗复位；记录所选的 FIT 配置与内存大小。
2. 检查 PCIe 链路/端点 PCI ID、`mhi_pci_generic` 绑定、MHI 执行状态以及可用的 WWAN/QMI/QRTR 端口。未建立会话并不等同于拨号测试。
3. 确认物理 LAN1/LAN2 端口位置。检查各端口的 1 Gbit/s 全双工协商、LAN DHCP/SSH/LuCI、WAN DHCP、DNS 及 LAN-to-WAN NAT，然后测试重新插拔连接。
4. 连续读取两次 ART 并比对大小和哈希值，检查 MAC 来源，并保留备份以备后续 Wi-Fi 校准工作使用。

## 构建与产物

专用的 **Build CKB01 USB initramfs** 工作流在 `ubuntu-26.04` 上从 `JuliusBairaktaris/openwrt-ppe-nss` 提交 `a0d3cabc052f9c3c19a0abe2b2633195f703bccc` 单板构建。它使用 `COMMON=common-bringup`、`DEVICE=oppo_ckb01`、`VARIANT=ckb01` 以及现有的准备脚本。该工作流不使用通用发布矩阵或 NSS feed。

CI 会检查所选配置、所需的 ath11k 软件包与已禁用的 NSS Wi-Fi，测试 FIT 打包工具，编译固件并校验两个 payload 哈希、内嵌板级身份、内存布局、端口到 PHY 绑定以及所需的 initramfs 内容。提供的已编译 CPIO 必须出现在解压后的内核字节流中。输入文件为实际的 Linux `usr/initramfs_inc_data`，它由 `usr/initramfs_data.S` 嵌入，文件名不会带有压缩后缀。CI 会记录输入路径/大小/哈希；如果构建后校验失败，会将原始 FIT 和 incbin 文件作为明确标注未校验的产物予以保留。

构建成功后，从 Actions 运行记录中下载 `ckb01-usb-image-<builder SHA>`。其中包含 `air5-ckb01-usb.img`、两个名称的 FIT、DTB/DTS、`fit-report.json`、`usb-image-report.json`、initramfs 文件列表、配置、清单、feed 修订版本及校验和。产物和构建日志保留 30 天。在完成硬件测试之前，该镜像均明确处于**待硬件验证（pending hardware validation）**状态。

FIT 校验完成后，CI 在无 root 权限环境下使用 `sfdisk`、`mkfs.fat` 和 `mcopy` 生成磁盘镜像。它会校验 MBR 分区号、类型、引导标志、起始/长度、FAT16 扇区/簇大小、FAT 隐藏扇区数以及卷长度。随后使用 `fsck.fat -n` 检查提取出的分区，并从文件系统中回读 FIT，要求其与已校验源文件逐字节一致。持久构建还会用编译生成的 rootfs 压缩包填充第 2 分区，并使用 `e2fsck -f -n` 检查 ext4。校验错误仍作为警告处理；可用的原始 FIT、IMG 和日志仍会上传并按状态标记。

在 `ckb01-ath11k-bringup` 上，CI 还会额外使用 `ckb01-fit.py --wireless` 检查 BDF 可复现性、无线辅助脚本以及实际的 initramfs/DTB。历史 `ckb01-usb-bringup` 提交保存了仅限有线的镜像。

## 校验失败调查记录（2026-10-16）

构建任务 `38880494854`（有线版）和 `38884886511`（ath11k 版）均已完成编译，并通过了“存在且仅存在一个 CKB01 initramfs FIT”的检查。随后它们在 Python 校验器运行之前失败，原因是工作流搜索了不存在的 `usr/initramfs_data.cpio.zst` 文件名。

Linux 6.18 的 [usr/Makefile](https://github.com/torvalds/linux/blob/v6.18/usr/Makefile) 生成 `usr/initramfs_data.cpio` 并将其压缩为 `usr/initramfs_inc_data`；[initramfs_data.S](https://github.com/torvalds/linux/blob/v6.18/usr/initramfs_data.S) 嵌入的就是这个不带后缀的输出文件。修正后的工作流改为匹配 `*/linux-*/usr/initramfs_inc_data`，并仍然要求在检查 CPIO 内容之前，其精确字节序列必须出现在 FIT 解压后的 Image 中。

用户指定的[上游发布版本](https://github.com/JuliusBairaktaris/Qualcommax_NSS_Builder/releases/tag/ppe-nss-20261013T200550Z-38460054734)使用了相同的 OpenWrt SHA。其上传的 77 个资产均为 sysupgrade 镜像及元数据，不包含独立的 initramfs/FIT/CPIO 资产。下载的 TCL HH500V 镜像大小为 21,227,801 字节，SHA256 为 `9deea1f1bee4685b190920a0eaa7b8464dd6ecc2a750a118138a2522865fa107`。其 tar 包中包含一个 5,996,108 字节的内核 FIT 和一个 15,218,688 字节的独立 rootfs。其中的 gzip ARM64 内核不含 Zstd 帧。它是 sysupgrade 参考镜像，既不是 CKB01 RAM-root 镜像，也不能替代校准数据源。该镜像仅临时下载用于本次检查，检查完毕后已删除。项目仓库中不保存发布版镜像副本。

作为实际内嵌 initramfs 的对照参考，本地临时的 Haze FIT 在 Image 偏移 14,884,808 处包含一个 11,725,191 字节的 Zstd 帧，解码后为 42,983,424 字节的 newc 归档。它的存在证实了字节匹配方法适用于真实的压缩 ramdisk；但其中的板级内容与 CKB01 不同，无法满足 CKB01 的要求。

早期测试仅验证了 Python 打包器，而未验证工作流的文件发现逻辑。如今回归测试会使用 Linux 6.18 构建目录布局和包含 Zstd 的 FIT 实际执行工作流的 Bash 步骤。测试成功复现了旧故障，在使用 `initramfs_inc_data` 时通过，并能拒绝 FIT 中缺失该 incbin 字节的情况。今后若再次发生校验失败，将保留原始构建输出，以便直接检查编译产物。
