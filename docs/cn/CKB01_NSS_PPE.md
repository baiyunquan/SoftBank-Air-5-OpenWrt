# CKB01 NSS + PPE 加速

本轮使用独立维护的 OpenWrt `e137ec28`（合并官方 `openwrt/openwrt@4c9b8b49c4`，Linux `6.18.68`，精选合入 7 个 2026-12 `nss-wifi-drv` 稳定性修复，并完成 `652-ppp`/`653-pppoe`/`nss-wifi/912` 对 6.18.68 与 backports-7.2 的全栈补丁适配）、NSS feed `1f60d7e9`，不引入旧版 ECM 栈。

> 2026-12-10：用户取消本轮实机部署/测速，交付范围为代码与 Actions 构建。Wi-Fi、PPE、蜂窝与代理兼容性均待实机验收。

## 路径与默认值

- 有线转发由现有 PPE/EDMA 和 fw4 flowtable 处理。
- 双频 ath11k 使用 NSS core0，core1 关闭。S09 校验本机 ART，S19 nss-wifi 决定并启动数据路径，S95 配置 AP。`br-lan` MAC 写入 `br-lan` `device` 段，而非仅设置在 `lan` 接口段。
- 蜂窝保持既有 QMAP_V5 / mux128 / rmnet / netifd 认领流程。`ckb01-modem` 在拉起 `rmnet_data0` 后启用 `ethtool -K rx on tx on` 硬件校验和卸载，并通过 `/etc/hotplug.d/net/30-ckb01-mhi-irq` 将 MHI PCIe MSI 中断分散绑定到 CPU2/CPU3。
- `patches/tree/ckb01/0011-nss-wifi-drv-rmnet-redir.patch` 仅针对 `rtnl_link_ops->kind == "rmnet"` 放行 `nss_redir`（严格排除 `mhi_hwip0` 与 `mhi_swip0`），为裸 IP 设备提供有效虚拟 6 字节 MAC，并在重定向期间关闭 GRO 以确保下行转发至 NSS core0。
- `cellular.auto=0`，本轮不自动拨号。接口上线复用上游 flowtable helper，下线重载 fw4 清理旧表项；蜂窝 IPv6 关闭 `masq6`（`masq6=0`）并开启 `odhcpd` NDP relay（`dhcp.lan.ndp='relay'`、`dhcp.cellular.ndp='relay'`），使原生路由 IPv6 流量可直接命中 NSS 硬件流表。
- 新安装开启两项 flow offload，升级保留明确设置的开关。已有配置为 0 时，需按下文显式开启。

512MB 初始配置使用 `/etc/config/nss-wifi` 的 `list param`：`pool_low=2048`、`pool_size=10240`、`payloads=4096`、`radio_bufs=4096`。zram 为 128MiB 逻辑容量、LZO；不是额外物理内存，不能换出 NSS/DMA 缓冲。参数实际内存及稳定性需实测，保留 ModemManager。

镜像包含 TUN、nft TPROXY/socket 基础模块，不预装代理程序或 SQM。代理用户态流量仍需 CPU；未来接入代理需核对分流、mark 与 flowtable 策略，不能仅凭模块齐全认定兼容。

## 启用与回退

启用路由卸载：

```sh
uci set firewall.@defaults[0].flow_offloading='1'
uci set firewall.@defaults[0].flow_offloading_hw='1'
uci commit firewall
/etc/init.d/firewall reload
```

启用 NSS Wi-Fi，或关闭后退回 Host，均需重启；不要运行时卸载重载 ath11k：

```sh
uci set nss-wifi.general.offload='1' # 改为 0 即 Host 模式
uci commit nss-wifi
reboot
```

代理兼容回退可以仅关闭三层流卸载并保持 NSS Wi-Fi：

```sh
uci set firewall.@defaults[0].flow_offloading='0'
uci set firewall.@defaults[0].flow_offloading_hw='0'
uci commit firewall
/etc/init.d/firewall reload
```

上游 `/etc/nss-wifi.pending` 在不完整启动后阻止下次再次尝试 NSS。此保护需要持久根目录；RAM 根目录的标记不会跨断电保留。首轮使用可恢复的 USB ext4 根进行验收，不覆盖 SDX55 内部启动镜像。清除该标记意味着显式重新尝试 NSS。

## 验证

`ckb01-diag` 收集被动 NSS flows/redir、PPE offload、flowtable、内存和 zram 信息，不读取会执行启动动作的 `wifili_start` 文件。

确认 NSS core0、两个 radio、实际连接及数据包计数，再比较相同客户端和端点的 Host/NSS TCP/UDP 双向吞吐、丢包及软中断占用。IPv4/IPv6 分开记录。接口出现或 `flags offload` 本身不代表实际命中。

首版目标为双频关联、DHCP、管理及经有线 WAN 联网，3 次冷启动、3 次暖启动和 30 分钟持续负载。蜂窝数据加速与代理兼容性单独标记待验收。

CI 检查实际 initramfs 中的 NSS 固件/驱动、启动顺序及池配置。FIT kernel load 为 `0x41000000`，解压后不得触及 `0x44000000`；`boot-safety.json` 记录内存边界和原厂 35MiB FAT 容量评估。校验失败继续上传原始镜像和日志，但未验证或越界镜像不得部署。
