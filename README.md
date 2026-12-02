# SoftBank Air 5 / OPPO CKB01 OpenWrt

本仓库维护 Air 5 的 USB 启动 OpenWrt，主开发和默认构建分支为 **`master`**。

## 构建

推送 `master` 上的构建相关更改，或在 Actions 手动运行 **Build Air 5 OpenWrt**（`build-ckb01.yml`）。

- 固定源码：OpenWrt main 与 Qualcomm-NSS 源码的合并提交 `1176727b99d22dfca5ac3700c057e32948757673`。
- Linux 6.18.64，官方 OpenWrt GCC 15.3.0 工具链；复用下载、主机工具和编译缓存。
- 输出：CKB01 initramfs ITB，以及带 `AIR5BOOT` / `AIR5ROOT` 的完整 USB IMG 和压缩包。
- FIT、initramfs、USB 和 preflight 检查失败仅报告警告；继续上传可用原始 ITB、IMG 和日志。真正的编译失败单独报告。

## 当前适配

- LAN1 为 DHCP WAN，LAN2 与双频 Wi-Fi 接入 LAN，管理地址 `192.168.5.1`。
- 本机 ART 校准、普通 ath11k 双频 AP、前面板 LED 状态管理。
- SDX55 的 CKB01 专用 MHI 14 环配置、GICv2m MSI 路由、QMI / QRTR 和模块管理网络。
- 开机开启 PCIe DIAG，保留 EFS 只读访问、OEM 命令/文件代理和可重复使用的 ADB 管理入口。
- 蜂窝数据的实际注册、联网和 n78 状态以实机记录为准。

`master` 已移除自定义 PCIe EDL、Firehose programmer、EDL trace 和 maintenance 镜像。正常启动恢复完整的管理链路检查与原有蜂窝启动流程。历史实验保存在旧分支，当前分支不再构建维护镜像。

## 文档

- [USB 启动与镜像](docs/CKB01_USB_BRINGUP.md)
- [Wi-Fi 与 ART](docs/CKB01_WIFI_PORTING.md)
- [SDX55 适配](docs/CKB01_SDX55_PORTING.md)
- [MHI 配置与 MSI](docs/CKB01_MHI_MAINLINE.md)
- [PCIe DIAG / EFS](docs/CKB01_DIAG_EFS.md)
- [OEM / ADB 管理](docs/CKB01_OEM_MANAGEMENT.md)
- [LED 策略](docs/CKB01_LEDS.md)
- [源码同步记录](docs/CKB01_UPSTREAM_SYNC.md)

## 来源

构建框架源自 [Qualcommax_NSS_Builder](https://github.com/JuliusBairaktaris/Qualcommax_NSS_Builder)，系统源码来自 [OpenWrt](https://github.com/openwrt/openwrt) 与 [openwrt-ppe-nss](https://github.com/JuliusBairaktaris/openwrt-ppe-nss)。保留原有提交历史、许可证以及各组件的来源记录。
