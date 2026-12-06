# SoftBank Air 5 / OPPO CKB01 OpenWrt

[中文](README.md) · [日本語](README_JP.md) · [English](README_EN.md)

本仓库维护 Air 5 的 OpenWrt，支持免串口临时整盘 USB 启动、双分区持久根（`boot+root`）USB 启动，以及通过 SDX55 原厂镜像更新机制实现无 U 盘 RAM 启动。2026-12-06 已在本机验证无盘启动。

## Github Action 构建

- 固定源码：OpenWrt main 与 Qualcomm-NSS 源码的合并提交 `1176727b99d22dfca5ac3700c057e32948757673`。
- Linux 6.18.64，官方 OpenWrt GCC 15.3.0 工具链；复用下载、主机工具和编译缓存。
- 输出与 Release 发布文件：
  - `openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb`：独立 initramfs FIT 镜像。
  - `air5-ckb01-usb.img.gz`：带 `AIR5BOOT` / `AIR5ROOT` 的双分区持久根（`boot+root`）USB 磁盘镜像。
  - `air5-ckb01-usb-default.img.gz`：256 MiB 整盘 FAT16 Superfloppy 临时 RAM 启动镜像（无 MBR/GPT 分区表，供首次免串口引导进入系统后修改 SPI `hook_image` 与安装 SDX55 备份）。
- FIT、initramfs、USB 和 preflight 检查失败仅报告警告；继续上传可用原始 ITB、IMG 和日志。真正的编译失败单独报告。

## 当前 Pre-Release 版本适配

- LAN1 为 DHCP WAN，LAN2 与双频 Wi-Fi 接入 LAN，管理地址 `192.168.5.1`。
- 本机 ART 校准、普通 ath11k 双频 AP、前面板 LED 状态管理。
- SDX55 的 CKB01 专用 MHI 14 环配置、GICv2m MSI 路由、QMI / QRTR 和模块管理网络，蜂窝数据已经可以和 U 盘内系统通信。
- 开机开启 PCIe DIAG，保留 EFS 只读访问、OEM 命令/文件代理和可重复使用的 ADB 管理入口，并内置 `uboot-envtools`（自动配置 `0:appsblenv`）。
- SDX55 带有中国三家运营商的 CU 配置。

## 当前问题

- 基带有 SIM 卡厂商认证，无法加载中国运营商 SIM 卡；能识别并且读取 SoftBank SIM 卡，不确定是否能完成网络注册，因为测试卡在中国大陆没有日本运营商漫游。
- 就算通过 SIMLock，频段仍未解锁。

## 如何使用？

- **免串口首次引导并启用 `boot+root` + SDX55 无盘备份**：从 Release 下载 `air5-ckb01-usb-default.img.gz`，按 [免串口临时 USB 启动、SPI 启用 `boot+root` 与 SDX55 无盘备份指南](docs/cn/persistence.md) 用 `dd` 写到整块 U 盘 `/dev/sdX` 启动，随后修改 `0:appsblenv`（`hook_image`）以支持 `air5-ckb01-usb.img.gz`，并通过 `/root/backup-itb/install.sh` 替换 SDX55 原厂 ITB 作为无盘备份。
- **串口方式引导**：按 [USB 启动与镜像](docs/cn/USB_BringUp.md) 或使用 [串口启动](docs/cn/SERIAL_BOOT.md) 自动程序进入 U-Boot 启用 `hook_image`。

## 文档

多语言文档按目录组织于 [中文 (`docs/cn/`)](docs/cn/) · [日本語 (`docs/jp/`)](docs/jp/) · [English (`docs/en/`)](docs/en/)：

- 免串口临时 USB、SPI `boot+root` 与 SDX55 无盘备份：[中文](docs/cn/persistence.md) · [日本語](docs/jp/persistence.md) · [English](docs/en/persistence.md)
- SDX55 NAND 双 LUN 持久化 OpenWrt（路线 A）：[中文](docs/cn/persistence_op_in_sdx55.md) · [日本語](docs/jp/persistence_op_in_sdx55.md) · [English](docs/en/persistence_op_in_sdx55.md)
- USB 启动与双分区镜像说明：[中文](docs/cn/CKB01_USB_BRINGUP.md) · [日本語](docs/jp/CKB01_USB_BRINGUP.md) · [English](docs/en/CKB01_USB_BRINGUP.md)
- 串口进入 U-Boot 与启用 U 盘启动：[中文](docs/cn/USB_BringUp.md) · [日本語](docs/jp/USB_BringUp.md) · [English](docs/en/USB_BringUp.md)
- 串口自动入口脚本：[中文](docs/cn/SERIAL_BOOT.md) · [日本語](docs/jp/SERIAL_BOOT.md) · [English](docs/en/SERIAL_BOOT.md)
- 默认整盘 FAT16 镜像说明：[中文](docs/cn/CKB01_USB_DEFAULT_IMAGE.md) · [日本語](docs/jp/CKB01_USB_DEFAULT_IMAGE.md) · [English](docs/en/CKB01_USB_DEFAULT_IMAGE.md)
- Wi-Fi 与 ART：[中文](docs/cn/CKB01_WIFI_PORTING.md) · [日本語](docs/jp/CKB01_WIFI_PORTING.md) · [English](docs/en/CKB01_WIFI_PORTING.md)
- SDX55 适配：[中文](docs/cn/CKB01_SDX55_PORTING.md) · [日本語](docs/jp/CKB01_SDX55_PORTING.md) · [English](docs/en/CKB01_SDX55_PORTING.md)
- SDX55 看门狗与 USB 调试守护实验：[中文](docs/cn/sdx55-boot-guard/README.md) · [日本語](docs/jp/sdx55-boot-guard/README.md) · [English](docs/en/sdx55-boot-guard/README.md)
- MHI 配置与 MSI：[中文](docs/cn/CKB01_MHI_MAINLINE.md) · [日本語](docs/jp/CKB01_MHI_MAINLINE.md) · [English](docs/en/CKB01_MHI_MAINLINE.md)
- PCIe DIAG / EFS：[中文](docs/cn/CKB01_DIAG_EFS.md) · [日本語](docs/jp/CKB01_DIAG_EFS.md) · [English](docs/en/CKB01_DIAG_EFS.md)
- OEM / ADB 管理：[中文](docs/cn/CKB01_OEM_MANAGEMENT.md) · [日本語](docs/jp/CKB01_OEM_MANAGEMENT.md) · [English](docs/en/CKB01_OEM_MANAGEMENT.md)
- LED 策略：[中文](docs/cn/CKB01_LEDS.md) · [日本語](docs/jp/CKB01_LEDS.md) · [English](docs/en/CKB01_LEDS.md)
- 构建架构与自定义：[架构](docs/cn/ARCHITECTURE.md) · [自定义](docs/cn/CUSTOMIZE.md) · [源码同步记录](docs/cn/CKB01_UPSTREAM_SYNC.md)

## 来源

构建框架源自 [Qualcommax_NSS_Builder](https://github.com/JuliusBairaktaris/Qualcommax_NSS_Builder)，系统源码来自 [OpenWrt](https://github.com/openwrt/openwrt) 与 [openwrt-ppe-nss](https://github.com/JuliusBairaktaris/openwrt-ppe-nss)。保留原有提交历史、许可证以及各组件的来源记录，可以不断和上游 ppe/nss 同步，引入硬件加速。

## 鸣谢

感谢 [Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) 作者分享并实测 SDX55 原厂镜像更新入口、无 U 盘启动与配置持久化方案。本仓库基于自己的成功实机操作提供自动化脚本与中/日/英三语说明，并保留原作者的资料链接。
