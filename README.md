# SoftBank Air 5 / OPPO CKB01 OpenWrt

[日本語版 README](README_JP.md)

本仓库维护 Air 5 的 OpenWrt，支持 USB 启动，以及通过 SDX55 原厂镜像更新机制实现无 U 盘 RAM 启动。2026-12-06 已在本机验证无盘启动。


## Github Action 构建

- 固定源码：OpenWrt main 与 Qualcomm-NSS 源码的合并提交 `1176727b99d22dfca5ac3700c057e32948757673`。
- Linux 6.18.64，官方 OpenWrt GCC 15.3.0 工具链；复用下载、主机工具和编译缓存。
- 输出：CKB01 initramfs ITB，以及带 `AIR5BOOT` / `AIR5ROOT` 的完整 USB IMG 和压缩包。
- FIT、initramfs、USB 和 preflight 检查失败仅报告警告；继续上传可用原始 ITB、IMG 和日志。真正的编译失败单独报告。

## 当前Pre-Release版本适配

- LAN1 为 DHCP WAN，LAN2 与双频 Wi-Fi 接入 LAN，管理地址 `192.168.5.1`。
- 本机 ART 校准、普通 ath11k 双频 AP、前面板 LED 状态管理。
- SDX55 的 CKB01 专用 MHI 14 环配置、GICv2m MSI 路由、QMI / QRTR 和模块管理网络，蜂窝数据已经可以和U盘内系统通信。
- 开机开启 PCIe DIAG，保留 EFS 只读访问、OEM 命令/文件代理和可重复使用的 ADB 管理入口。
- SDX55 带有中国三家运营商的CU配置

## 当前问题

- 基带有SIM卡厂商认证，无法加载中国运营商SIM卡；能识别并且读取SoftBank SIM卡，不确定是否能完成网络注册，因为我的卡在中国大陆没有日本运营商漫游。
- 就算通过SIMLock,频段仍未解锁。

## 如何使用？

- 刷入Release的最新img,按照[USB 启动与镜像](docs/USB_BringUp.md)启动，也可以使用[串口启动](docs/SERIAL_BOOT.md)自动程序。

- 无 U 盘启动：使用最新 [Pre-release `ckb01-20261204-ac322de`](https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/tag/ckb01-20261204-ac322de) 的 ITB，按[本项目实机安装方法](docs/persistence_cn.md)运行 `/root/backup-itb/install.sh`，自动备份、调用原厂脚本更新并读回校验，再断电拔盘重启。配置自动保存与恢复尚未集成。

## 文档

- SDX55 无盘启动与持久化：[中文](docs/persistence_cn.md) · [日本語](docs/persistence.md)
- [Wi-Fi 与 ART](docs/CKB01_WIFI_PORTING.md)
- [SDX55 适配](docs/CKB01_SDX55_PORTING.md)
- SDX55 看门狗与 USB 调试守护实验：[中文](docs/sdx55-boot-guard/README.md) · [日本語](docs/sdx55-boot-guard/README_JP.md)
- [MHI 配置与 MSI](docs/CKB01_MHI_MAINLINE.md)
- [PCIe DIAG / EFS](docs/CKB01_DIAG_EFS.md)
- [OEM / ADB 管理](docs/CKB01_OEM_MANAGEMENT.md)
- [LED 策略](docs/CKB01_LEDS.md)
- [源码同步记录](docs/CKB01_UPSTREAM_SYNC.md)

## 来源

构建框架源自 [Qualcommax_NSS_Builder](https://github.com/JuliusBairaktaris/Qualcommax_NSS_Builder)，系统源码来自 [OpenWrt](https://github.com/openwrt/openwrt) 与 [openwrt-ppe-nss](https://github.com/JuliusBairaktaris/openwrt-ppe-nss)。保留原有提交历史、许可证以及各组件的来源记录，可以不断和上游ppe/nss同步，引入硬件加速。

## 鸣谢

感谢 [Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) 作者分享并实测 SDX55 原厂镜像更新入口、无 U 盘启动与配置持久化方案。本仓库基于自己的成功实机操作提供自动化脚本和中日安装说明，并保留原作者的资料链接。
