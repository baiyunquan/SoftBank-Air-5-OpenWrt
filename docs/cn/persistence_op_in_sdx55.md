# OpenWrt 在 SDX55 NAND 上的读写持久化方案（路线 A：双 LUN 虚拟 U 盘）

[日本語](../jp/persistence_op_in_sdx55.md) · [English](../en/persistence_op_in_sdx55.md) · [返回 README](../../README.md)

2026-12-06 实机验证通过：在不修改 OpenWrt 启动代码、也不触碰 SDX55 受保护系统分区（`mtd0`–`mtd25`）的前提下，通过 SDX55 导出 **双 LUN 虚拟 USB 盘**，让无 U 盘冷启动直接挂载位于 SDX55 NAND `/data` 中的可读写 `ext4`（`AIR5ROOT`）根文件系统，重启后配置、防火墙与额外安装的软件包均完整保留；同时**保留外插双分区 U 盘的最高启动优先级**。

> 如你仅需无 U 盘临时 RAM 启动与外插 U 盘引导，请先阅读 [免串口临时 USB 启动、SPI 启用 `boot+root` 与 SDX55 无盘备份指南](persistence.md)。

---

## 一、 原理解析：为何免改 OpenWrt 即可兼顾 NAND 持久化与外插 U 盘优先

1. **U-Boot Stage 2 强制要求整盘 FAT（`usb 0:0`）**：
   - 本机 `2021-10-26` U-Boot 的 `bootipq_usb` 分为两阶段：Stage 1 优先检查外插 U 盘 MBR 第 1 分区的 `${hook_image}`（`fatload usb 0`）；未命中才进入 Stage 2，拉高连接 SDX55 的 `gpio104=1` 触发内部虚拟盘，并固定执行 `fatload usb 0:0 0x44000000 uImage-initramfs.itb`。
   - `:0` 代表从 LBA 0 读取无分区表 FAT，因此原内部启动镜像 `/usr/lib/oppo/ipqimage.bin` 不能改成带 MBR 的镜像。
2. **双 LUN 分工彻底解决结构冲突**：
   - SDX55 `configfs` 的 `mass_storage.0` 支持动态建立 `lun.1`：
     - **`lun.0`（只读 `ro=1`）**：继续挂 `/oatptmp/ipqimage.bin`（Superfloppy FAT32），供 U-Boot Stage 2 通过 `usb 0:0` 读取 OpenWrt FIT。
     - **`lun.1`（读写 `ro=0`）**：挂载 `/data/air5-openwrt/air5-rw.img`（带 MBR：1 MiB 未格式化占位分区 1 + 约 108 MiB `LABEL=AIR5ROOT` 无日志 ext4 分区 2），供 OpenWrt initramfs `/init` 在 30 秒扫描窗口内发现并 `switch_root`。
   - **占位分区 1 不写 FAT / 不标 `AIR5BOOT`**：既避免 U-Boot 误加载 `lun.1`，也符合 `ckb01-boot` 与 `/init` 对 `partition == 2` 且 `LABEL=AIR5ROOT` 的查找逻辑。
3. **`gpio104=1` 锁存避免 `multiple AIR5ROOT` 冲突 & 保持在线**：
   - 经核对 OpenWrt `/init`（`0005-generic-initramfs-pivot-sda2.patch`），系统若同时看到两份 `AIR5ROOT` 会打印 `multiple AIR5ROOT partitions; using RAM recovery` 并退回纯 RAM。
   - 当你**插着外插双分区启动 U 盘**上电时，U-Boot Stage 1 直接由外插盘引导并跳入内核，**不会拉高 SDX55 `gpio104`**；改造后的 `usb_mode_switch.sh` 在每次 SDX55 冷启动将 `stage2_latch` 重置为 `0`，未见到 `gpio104=1` 时绝不挂载 `lun.1`，外插盘成为唯一 `AIR5ROOT`。
   - 当**未插外插 U 盘**时，U-Boot Stage 2 拉高 `gpio104=1`，SDX55 锁存 `stage2_latch=1` 挂载双 LUN 并切换到 `F000 + gpio92=1`；待 OpenWrt 内核接管、`gpio104` 跌回 `0` 后，脚本不再回切 `901D`，保持 `F000 + gpio92=1` 持续在线以维持 OpenWrt 根文件系统。
   - **不擦写 `mtd25 usb_qti`**：`usb_func_switch` 调用 `/sbin/usb_composition F000 n n y y`（第 3 参数为 `n`），仅在内核运行时切换 USB 组合，不对 `usb_qti` 分区执行 `flash_erase` / `nandwrite`。

---

## 二、 SDX55 NAND 分区安全边界与目录占用

经校验 SDX55 分区校验方式（见硬件核查与 `mtd26` `ubi0` 卷结构）：

- **`mtd0`–`mtd25`（包括 `sbl`、`mibib`、`efs2`、`tz`、`abl`、`boot`、`modem`、`factory` 等）全部保持原状、零修改**。
- 实际占用的安全可读写目录位于 `mtd26`（`system`）的 **`ubi0:usrfs`（挂载点 `/data`，总可用约 146 MiB，无 `dm-verity` 或签名校验）**：

```text
/data/air5-openwrt/
├── air5-rw.img          # 默认 110 MiB（1 MiB 占位分区 1 + 108 MiB 无日志 ext4 AIR5ROOT）
├── mode.conf            # 控制模式开关（dual_lun / single_lun_timed / ram_only / debug）
└── backup-oem/          # 原厂 usb_func_switch 与 usb_mode_switch.sh 原始备份
```

- **容量与写放大优化**：
  - `latest/` 的完整根文件系统解包后约 53 MiB，放进 `110 MiB` 镜像（分区 2 净容量约 `102.5 MiB`）后，OpenWrt `/` 开机净可用空间约 **`46 MiB`**（`df -h /` 实测已用 `53.3M` / 可用 `46.0M`），同时在 SDX55 `/data` 仍预留约 `35+ MiB` 最坏情况余量（因 UBIFS 启用了压缩，初始实际占用仅 ~32 MiB，`/data` 实测余量约 `107 MiB`）。
  - 构建脚本关闭了 ext4 日志（`-O ^has_journal`），显著减轻 `ext4-in-UBIFS` 双层文件系统带来的闪存写放大。
- **`/usr/lib/oppo/` 与 `/usr/bin/` 仅改动两处控制脚本**（其余服务与 `ipqimage.bin` 更新流程不变）：
  - `/usr/bin/usb_func_switch`
  - `/usr/lib/oppo/usb_mode_switch.sh`

---

## 三、 前置准备

1. **同批次 FIT 与 `rootfs.tar.gz` 必须严格来自同一套构建**：
   - OpenWrt `/init` 会检查 `AIR5ROOT` 中的 `/etc/openwrt_release`、`/sbin/init` 和 `/lib/modules/$(uname -r)`。
   - 请先按 [persistence.md](persistence.md) 使用 `/root/backup-itb/install.sh` 将同一次构建产物中的 `uImage-initramfs.itb`（如来自 `air5-ckb01-usb-default.img.gz` 或 Release 独立 `.itb`）写入 SDX55 `/usr/lib/oppo/ipqimage.bin`。
2. **确认 SDX55 `/data` 剩余空间充足（建议操作前可用 ≥ 115 MiB）**：
   - 在 OpenWrt 执行 `ckb01-oem exec 'df -m /data /tmp'`。
   - 如你此前在 `/data/` 留存了约 29 MiB 的原厂备份（如 `/data/air5-itb-backups/` 或 `/data/air5-internal-boot-backup-20261206/ipqimage.bin.original`），**务必先通过 `ckb01-oem pull` / `scp` 确认电脑与 U 盘已妥善保留同一份原厂备份**，然后再删除 SDX55 上重复的 29 MiB 文件释放空间（通常可腾出到 ~139 MiB 可用）。
3. **本机构建依赖**：`python3`、`tar`、`fakeroot`、`mke2fs`/`e2fsck`/`debugfs`/`dumpe2fs`（`e2fsprogs`）、`sfdisk`。

---

## 四、 完整制作与部署步骤

### 方法 A（推荐）：直接在 `boot+root` U 盘系统内一键升级 SDX55

新版 `boot+root` 镜像（`air5-ckb01-usb.img.gz`）自带匹配内核的 `/boot/uimage-initramfs.itb` 与完整根目录 `/`，并由 `ckb01-oem-tools` 内置脚本 **`/usr/sbin/ckb01-sdx55-upgrade`**（同时位于 **`/root/backup-itb/upgrade-sdx55.sh`**）：

1. 插入新的 `boot+root` U 盘冷启动进入 OpenWrt（`ssh root@192.168.5.1`）。
2. 直接执行一条命令（自动校验 `/boot/uimage-initramfs.itb`、打包当前 `/` 为无日志 110 MiB `AIR5ROOT` 镜像、更新 SDX55 `ipqimage.bin` 与 `/data/air5-openwrt/`）：

```sh
ckb01-sdx55-upgrade
# 或先试跑只打包校验不写入 SDX55：
# ckb01-sdx55-upgrade --dry-run
```

> 若使用的是较早未内置该命令的旧版 `boot+root` U 盘，可直接把仓库中的 [`packages/ckb01-oem-tools/files/upgrade-sdx55.sh`](../../packages/ckb01-oem-tools/files/upgrade-sdx55.sh) 上传到路由器 `/usr/sbin/ckb01-sdx55-upgrade` 并 `chmod +x` 后直接运行（脚本已内嵌 SDX55 端控制文件，单文件独立运行）。

3. 看到 `UPGRADE_VERIFIED_NO_REBOOT` 后，**断电、拔掉 U 盘、重新通电**即可从 SDX55 NAND 启动新版本持久化系统。

### 方法 B：在电脑离线制作并校验 `air5-rw.img`（手动步骤）

仓库已提供打包脚本 [scripts/ckb01-sdx55-rw-image.py](../../scripts/ckb01-sdx55-rw-image.py)，会在同一个 `fakeroot` 会话中解包并生成 `ext4`，保证 `/usr/share/acl.d/wpad_acl.json` 等文件属主严格为 `0:0`（`root:root`，否则 `ubusd` 与 `wpad` Wi-Fi 会启动失败）：

```sh
python3 scripts/ckb01-sdx55-rw-image.py \
  /path/to/openwrt-qualcommax-ipq807x-oppo_ckb01-targz-rootfs.tar.gz \
  --output ./sdx55-rw-out \
  --total-mib 110
```

脚本会自动校验 `sfdisk --verify`、`e2fsck -f -n`、`AIR5ROOT` 卷标、无日志标志、`wpad_acl.json` `0:0` 权限，并在 `./sdx55-rw-out/` 生成：
- `air5-rw.img`（未压缩 110 MiB 镜像）
- `air5-rw.img.gz`（压缩包，约 19 MiB，便于上传）
- `sdx55-rw-image-report.json`（含原始镜像 `image_sha256`）

### 第二步：上传到路由器并一键部署到 SDX55

相关 SDX55 脚本与原始备份均保存在仓库目录 [`docs/sdx55-nand-persistence/`](../sdx55-nand-persistence/)：

- [`mode.conf`](../sdx55-nand-persistence/mode.conf)：模式策略配置
- [`usb_func_switch`](../sdx55-nand-persistence/usb_func_switch)：双 LUN / 定时单 LUN / debug 控制脚本
- [`usb_mode_switch.sh`](../sdx55-nand-persistence/usb_mode_switch.sh)：`gpio104=1` 锁存与持久化守护脚本
- [`install-on-sdx55.sh`](../sdx55-nand-persistence/install-on-sdx55.sh)：SDX55 端原子安装与 SHA-256 自检脚本
- [`deploy-from-openwrt.sh`](../sdx55-nand-persistence/deploy-from-openwrt.sh)：在 OpenWrt 上执行的推送部署脚本

1. 从电脑把压缩镜像与 [`docs/sdx55-nand-persistence/`](../sdx55-nand-persistence/) 上传至 OpenWrt `/tmp/`：

```sh
ssh root@192.168.5.1 'mkdir -p /tmp/sdx55-nand'
scp ./sdx55-rw-out/air5-rw.img.gz docs/sdx55-nand-persistence/* root@192.168.5.1:/tmp/sdx55-nand/
# （若 OpenWrt 无 sftp-server，请改用 scp -O 或 ssh 'cat > ...' 传输）
```

2. SSH 登录路由器执行部署（建议带上 `sdx55-rw-image-report.json` 里的 `image_sha256` 做端到端核验）：

```sh
chmod +x /tmp/sdx55-nand/deploy-from-openwrt.sh
/tmp/sdx55-nand/deploy-from-openwrt.sh \
  /tmp/sdx55-nand/air5-rw.img.gz \
  /tmp/sdx55-nand \
  <image_sha256>
```

成功时会打印 `SDX55_NAND_PERSISTENCE_INSTALLED`，并恢复 SDX55 根文件系统为只读挂载（`ro`）。

### 第三步：冷启动双路径验收

1. **无外插 U 盘冷启动与持久化验收**：
   - 拔掉所有外置 U 盘，对设备**完全断电后再通电**，等待约 1 分钟连接 LAN2 或 Wi-Fi 登录 `192.168.5.1`：
   - 执行检查：
     ```sh
     awk '$2 == "/"' /proc/mounts   # 预期: /dev/sd*2 / ext4 rw,noatime 0 0（不再是 tmpfs）
     df -h /                        # 预期: Size ~102.5M, Available ~46M
     ubus list | grep hostapd       # 预期正常注册 AP 对象
     ```
   - 写入测试配置（例如 `echo ok > /etc/persist_check && sync && reboot`），再次重启后检查该文件仍存在。
2. **外插 U 盘优先回退验收**：
   - 插入双分区 `air5-ckb01-usb.img` 启动盘，冷启动设备上电；
   - 通过 `cat /tmp/ckb01-usb-root` 与 `ls -l /sys/class/block/sd*` 确认仅加载了外插 U 盘，未导出 SDX55 `lun.1`。

---

## 五、 `mode.conf` 切换模式与应急回退

通过 OpenWrt 终端执行 `ckb01-oem exec` 即可随时调整 SDX55 策略文件 `/data/air5-openwrt/mode.conf`（无需重新挂载 SDX55 只读根分区）：

| `MODE` 取值 | 启动与运行行为 | 适用场景 |
| :--- | :--- | :--- |
| `dual_lun`（默认） | `gpio104=1` 后导出 `lun.0` (`ipqimage.bin`, `ro=1`) + `lun.1` (`air5-rw.img`, `ro=0`)，启动后保持 `F000 + gpio92=1` | 实机已验证通过的主方案 |
| `single_lun_timed` | 先仅导出 `lun.0=ipqimage.bin`，在 `gpio105=1` 延迟 `SWITCH_DELAY_SEC=12` 秒后将 `lun.0` 热切换为 `air5-rw.img` | 兼容性备用方案（若遇特殊 U-Boot 不兼容双 LUN） |
| `ram_only` | 只导出原始 `lun.0=ipqimage.bin`，不挂 `air5-rw.img` | 当 `air5-rw.img` 损坏需要从 RAM 启动做备份/重建时 |
| `debug` | 立即切换为原厂 `05c6:901d`（DIAG + ADB）并拉低 `gpio92=0` | 需临时恢复 SDX55 USB ADB/DIAG 口调试时（亦可 `touch /data/air5-openwrt/.usb_debug` 或 `/tmp/.usb_debug`） |

- **一键退回纯 RAM 启动**：
  ```sh
  ckb01-oem exec "sed -i 's/^MODE=.*/MODE=ram_only/' /data/air5-openwrt/mode.conf && sync"
  ```
- **彻底卸载并恢复原厂脚本**（备份位于 `/data/air5-openwrt/backup-oem/`）：
  ```sh
  ckb01-oem exec "
    set -e
    mount -o remount,rw /
    trap 'mount -o remount,ro /' EXIT
    cp -a /data/air5-openwrt/backup-oem/usb_func_switch /usr/bin/usb_func_switch
    cp -a /data/air5-openwrt/backup-oem/usb_mode_switch.sh /usr/lib/oppo/usb_mode_switch.sh
    chmod 0755 /usr/bin/usb_func_switch /usr/lib/oppo/usb_mode_switch.sh
    sync
    mount -o remount,ro /
  "
  ```

---

## 六、 日常使用与固件升级注意事项

1. **优雅关机与重启习惯**：由于 `air5-rw.img` 为减小闪存磨损关闭了 `ext4` 日志，安装软件包或改完配置后请尽量使用正常 `sync && reboot`，避免在刚写入大量数据时直接拔电源。
2. **升级 OpenWrt 新版本时**：需保证 `ipqimage.bin` 内的 FIT 与 `air5-rw.img` 中的 `/lib/modules/$(uname -r)` **来自同一次编译**。升级步骤为：先通过 `/root/backup-itb/install.sh` 更新 `ipqimage.bin`，若内核版本或内核符号有变化，先将 `mode.conf` 设为 `ram_only` 重启进入新 FIT 后，再重新生成并部署配套的 `air5-rw.img`（可在切换前先把 `/etc/config` 导出备份）。
