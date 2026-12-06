# 免串口临时 USB 启动、SPI 启用 `boot+root` 与 SDX55 无盘备份指南

[日本語](../jp/persistence.md) · [English](../en/persistence.md) · [返回 README](../../README.md)

2026-12-06，我们将自己的 Actions ITB 通过原厂脚本安装到 SDX55，读回校验后，已实际断电、拔掉 U 盘并成功启动 OpenWrt。本文在原有 SDX55 无盘安装流程基础上，补充**不接串口时如何先用临时启动镜像进入系统，再修改 SPI 环境以支持 `boot+root` 双分区持久根镜像，并同时替换 SDX55 内部原厂 ITB 作为无盘备份**。

---

## 一、 第一步：使用免串口临时启动镜像（Superfloppy 整盘 FAT16）

Release 中的 **`air5-ckb01-usb-default.img.gz`**（解压后为 `air5-ckb01-usb-default.img`）由 [ckb01-usb-default-image.py](../../scripts/ckb01-usb-default-image.py) 生成，专门用于在**未改 U-Boot、未改 SPI 环境变量、不接串口**的原厂设备上首次引导进入 OpenWrt。

### U 盘格式与刷写要求

- **无分区表整盘 FAT16（Superfloppy）**：**绝不能建 MBR 或 GPT 分区表**。镜像从 **LBA 0** 开始直接写入 FAT16 BPB，512 字节扇区，隐藏扇区数 `Hidden Sectors = 0`，偏移 `0x1be..0x1fd` 不包含任何分区表项，文件系统标识为 `FAT16`。
- **根目录文件**：仅包含 `/uImage-initramfs.itb`（256 MiB 整盘 FAT16；U-Boot FAT 层读取时会统一转小写，大小写均可命中）。
- **刷写方法**：解压后使用 `dd`（或 Etcher / Rufus DD 模式）**直接写到整块 U 盘设备**（如 `/dev/sdX`，**不是** `/dev/sdX1`）：

```sh
gzip -d air5-ckb01-usb-default.img.gz
sudo dd if=air5-ckb01-usb-default.img of=/dev/sdX bs=4M status=progress conv=fsync
```

> **限制与注意事项**
> - **仅支持 RAM root**：该临时镜像**无法在同一块 U 盘上共存 MBR 第 2 分区（`AIR5ROOT` ext4 持久根）**，重启后配置不保存，仅用于首次免串口进系统并完成下述修改。
> - **建议冷启动**：部分 U 盘在热重启后可能报告 `Device NOT ready`，首次启动请**完全断电 10 秒**，插上该 U 盘再通电启动。
> - **进入系统**：等待约 30 秒后，用网线连接设备 **LAN2** 口（LAN1 为 DHCP WAN），管理地址为 **`192.168.5.1`**，通过 `ssh root@192.168.5.1` 登录（初始无密码）。

---

## 二、 第二步：登录后修改 SPI 环境变量以启用 `boot+root` 镜像

本机 `2021-10-26` 原厂 U-Boot 会先跑带 `${hook_image}` 的外插 MBR 分区 1（`boot+root` 路径），出厂 `0:APPSBLENV` 未定义 `hook_image`。在临时系统里写入 `hook_image=uImage-initramfs.itb` 后，后续即可直接使用带有 `AIR5BOOT` + `AIR5ROOT` 的双分区持久根镜像 `air5-ckb01-usb.img.gz`。

> 注：如果设备是早期 `2021-03-06` U-Boot（仅有 `usb 0:0` 整盘 FAT 路径，无 `hook_image` 分支），写入该环境变量不会生效也不会产生副作用，仍只走整盘 FAT 路径。

1. 确认 IPQ SPI NOR 上的环境分区 `0:appsblenv` 并**先做备份**：

```sh
grep -i appsblenv /proc/mtd
# 预期输出类似: mtd6: 00010000 00010000 "0:appsblenv"
env_mtd=/dev/$(awk -F: '/appsblenv|APPSBLENV/ {print $1; exit}' /proc/mtd)
echo "ENV MTD: $env_mtd"
dd if="$env_mtd" of=/tmp/appsblenv.before.bin
```

请立即在电脑端执行 `scp root@192.168.5.1:/tmp/appsblenv.before.bin .` 将原始 SPI 环境备份保存到电脑。

2. 确认或生成 `/etc/fw_env.config`（新版镜像已由开机脚本自动配置），核对读出正常再写入 `hook_image`：

```sh
if [ ! -s /etc/fw_env.config ]; then
  printf '%s\t0x0\t0x10000\t0x10000\n' "$env_mtd" >/etc/fw_env.config
fi
fw_printenv bootcmd bootargs
fw_setenv hook_image uImage-initramfs.itb
fw_printenv hook_image
```

确认输出 `hook_image=uImage-initramfs.itb` 且无 CRC 报错后，之后将 Release 中的 **`air5-ckb01-usb.img.gz`** 解压整盘刷入 U 盘，即可自动从 MBR 第 1 分区加载内核并挂载第 2 分区 `AIR5ROOT` 持久保存配置。

- **回退该修改**：如需取消 `hook_image`，在 OpenWrt 下执行 `fw_setenv hook_image`（不带值即删除变量）并确认 `fw_printenv` 即可恢复出厂未定义状态。

---

## 三、 第三步：替换 SDX55 原厂 ITB 作为无盘备份

在用临时镜像（或 `boot+root` 镜像）启动、且 `ckb01-oem` 可与 SDX55 通信后，建议顺手将与当前构建一致的 FIT 写入 SDX55 内部虚拟启动盘，作为**拔掉 U 盘时的无盘 OpenWrt 兜底/备份**。

### 使用脚本 `/root/backup-itb/install.sh`

新的 Actions 构建通过 `ckb01-oem-tools` 包将脚本安装到 **`/root/backup-itb/install.sh`**，不会开机自动执行。Actions 构建附件也包含 `install-itb.sh`。旧镜像没有此脚本时，将仓库 `packages/ckb01-oem-tools/files/install-itb.sh` 复制到设备上述位置，再执行 `chmod 700 /root/backup-itb/install.sh`。

确保 WAN（LAN1）已联网，或把同一次 Release 下载的 `openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb` 上传到 `/tmp/uImage-initramfs.itb`（也可直接从电脑 `scp` 到 `/tmp/`），然后传入文件路径与对应的实际 **SHA256** 执行安装（以下以实机验证过的 Pre-release `ckb01-20261204-ac322de` 为例，使用新版构建时请替换对应 URL 与 SHA256）：

```sh
wget -O /tmp/uImage-initramfs.itb 'https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/download/ckb01-20261204-ac322de/openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb'
sha256sum /tmp/uImage-initramfs.itb
/root/backup-itb/install.sh /tmp/uImage-initramfs.itb 15d0f4b65b15c6bbac28a366ba4afbbc5b40358541bf0ea7fcef7a214d4df54c
```

### 脚本执行的操作

1. 确认机型、FIT 文件头、摘要、大小及原厂脚本存在，确认没有待安装镜像、USB gadget 未挂载启动盘。
2. 拉取当前内部 FAT 镜像到 `/root/backup-itb/<时间-PID>/ipqimage.bin.before`，与模块摘要核对，保存摘要和安装日志。
3. 上传候选 ITB 到 SDX55 临时文件，在模块 `/data/air5-itb-backups/<时间-PID>/` 另存更新前镜像和原厂脚本。
4. 校验并将候选文件移到 `/data/uImage-initramfs.itb`，执行模块侧 `sync`，立即调用原厂 `/usr/lib/oppo/init_ipq_image2.sh` 重建内部 FAT 启动镜像。
5. 只读挂载生成的 FAT，核对内部 ITB 的 SHA256，卸载并恢复模块根分区只读。成功时打印 `INSTALL_VERIFIED_NO_REBOOT`。

这是手动更新 SDX55 启动镜像，不改 SPI U-Boot 程序、不改频段、SIM 或看门狗。脚本不自动重试或重启。失败时查看安装日志，通信超时不能当成未写入，也不要立即断电。

---

## 四、 完成后如何切换与使用

1. **备份原厂镜像到电脑**：在 RAM 临时系统中 `/root/backup-itb/` 重启后会清空，**断电前务必用 `scp` 把 `/root/backup-itb/` 整个目录拉回电脑妥善保存**（模块 `/data/air5-itb-backups/` 内也会保留一份跨断电备份）。
2. **使用 `boot+root` 持久根启动**：将 `air5-ckb01-usb.img.gz` 解压整盘写入 U 盘，完全断电 10 秒后插盘上电。因已设置 `hook_image=uImage-initramfs.itb`，U-Boot Stage 1 会从 U 盘第 1 分区启动并自动挂载第 2 分区 `AIR5ROOT` 保存配置。
3. **无 U 盘备份启动**：拔掉 U 盘重新上电，Stage 1 未找到外置 U 盘后自动转入 Stage 2，由 SDX55 内替换好的 OpenWrt ITB 启动（等待 `AIR5ROOT` 约 30 秒后进入 RAM 根文件系统，管理地址仍为 `192.168.5.1`）。
4. **恢复原厂系统**：从保存的 `ipqimage.bin.before` 中提取原厂 `uImage-initramfs.itb`，计算其 SHA256 后重新执行 `/root/backup-itb/install.sh <原厂itb> <实际sha256>`，若此前修改过 SPI 环境变量可按需执行 `fw_setenv hook_image` 清除。

## 鸣谢

感谢 [Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) 分享 SDX55 原厂更新机制及无盘启动经验，见[原作者说明](https://github.com/Chibiaoiro/openwrt-ckb01/blob/main/docs/persistence.md)。本页及脚本依据我们自己的实机操作与 U-Boot 反汇编分析整理。原先转载文档的许可证声明保留于 [persistence-upstream-LICENSE.txt](../persistence-upstream-LICENSE.txt)。
