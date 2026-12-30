# CKB01 主线测试记录

实机基线为运行 51936766707 的 OpenWrt 6133451，内核 6.18.68。
这里只记录一次启动中的测试。后续 ipq-wifi 包集成使用相同的板级文件。
本次没有重启设备，也没有修改 SDX55 持久配置。

## SDX55 心跳

在 mhi_swip0 抓取 TCP 19888。18 秒内 IPQ 发起 9 次连接，每次都
收到来自 169.254.10.2 的 RST/ACK，未进入应用层。模块上没有该端口的
监听，/etc/appstart/servicedaemon_start.sh 明确跳过 service_daemon，
platform_pet_dog.sh 也是改过的版本。旧调试标记仍在，当前脚本没有读取它。

在 SDX55 的 tmpfs 临时运行一次受限测试端，只接收 IPQ 的一次连接，
然后反向请求一次。抓包显示两个方向均为 205 字节请求和 107 字节应答，
内容比对通过。IPQ 防火墙入站规则命中，ckb01-hb 记录 confirmed，
测试端退出 9 秒后记录 lost。测试结束已移除临时程序。
这验证了 IP_SW0 双向传输和本版报文实现。原厂 service_daemon 的
双向兼容性、监督时限和长期保活需要在原厂模块上另测。
不要为验证心跳在当前机器强行拉起原厂进程。

## 官方工具拨号

实测中国移动 46000，APN cmnet，LTE B8，EARFCN 3590，10 MHz。
使用 qmi-utils、ip-full 和内核 rmnet。通过管理网络 ping 和 OEM RPC，
QMI14 和 QRTR 节点 3 分别读回相同的 DMS revision 后才开启 IP_HW0。
节点和控制设备名为本次枚举结果。拨号前确认没有现存 WDS 会话。

1. 设置 mhi_hwip0 MTU 16384 并拉起。在其上创建 rmnet_data0，
   mux_id 128，开启 ingress-deaggregation、ingress-mapv5-checksum 和
   egress-mapv5-checksum。子接口 MTU 1500。用 netifd 临时 proto none
   接口预占子接口，等待父接口 carrier_changes 稳定在 2。
2. qmicli 通过代理访问 /dev/wwan0qmi0。在 PCIe 接口 4 设置并读回
   raw-ip，UL/DL 均 qmapv5，DL 20 个数据报，上限 16384 字节。
3. 每个地址族独立申请 WDS CID。bind-mux-data-port 指定 PCIe、接口 4、
   mux 128。verbose 确认客户端类型 tethered。复用同一 CID 设置
   IP family、start-network、读 current settings 和最终 stop-network。
   中间命令保留 CID，释放前核对该会话的 handle。
4. 仅为本次蜂窝源地址使用策略路由表 517。默认 WAN 保持不变。
   IPv4 公网 ping 3/3，运营商两台 DNS 分别可用，绑定蜂窝地址的 HTTPS
   测试访问百度和小米均返回 200 并通过证书验证，另一次腾讯首页返回 501。
   IPv6 公网 ping 3/3。随后两族同时保持 connected，未做并发吞吐测试。
5. 结束两个 WDS 会话，删除临时路由、接口和规则。恢复 WDA 原始 raw-ip、
   双向聚合 disabled 并读回，确认 IP_HW0 DOWN、IP_SW0 仍可 ping。

本轮成功的是路由器本机蜂窝通信。现有 uqmi 的 qmi.sh 在发现控制口后
还依赖 usbmisc 和 qmi/raw_ip，未完成上述 WDA、mux 和 rmnet 流程。
后续可将会话编排做成独立的可选 netifd 协议，保留代理、状态门控及清理。
手机经蜂窝转发、5G 数据和跨启动恢复均须另测。

---

## 2026-12-27 新版冷启动第 1 次验收（Run 52037191508 / `854aab3`）

实机基线为 `baiyunquan/linux-air5` Run `52037191508` 产出的 `air5-usb-854aab3855174ef83a2fe1384e6aea577e0d91fe`（Linux `6.18.68`，OpenWrt `r0-6133451`，拆分为 5 封 `0950-0001..0005` MHI/WWAN 补丁，无 `UNVALIDATED-FIT.txt`，FIT SHA-256 `049459235058c99bf351fbbb0917a2ab772f1dd1091221290b48127f26a275cf`）。设备通过 `wan`（`192.168.114.131`）接入管理网，使用树莓派 4B（`192.168.114.103`，`wlan0`）充当真实双频无线客户端。全程未重启，未修改 SDX55 持久配置。

1. **板级与 MHI/MSI 基线**：
   - `compatible = oppo,ckb01 qcom,ipq8074`，512 MiB RAM，11 个 SMEM 分区，11 颗 LED，3 个按键 DT 节点（`kmod-gpio-button-hotplug`），`platform_check_image` 阻止 `sysupgrade`（`rc=1`）。
   - `mhi-pci-generic` 绑定 `ckb01-sdx55`，`mhi0` 为 `PM state: M0 / MHI state: M0 / EE: MISSION MODE`；GICv2m 共享向量 MSI 5/6（IRQ 66/67）活跃增长（`13763/13775` → `16730/16666`）。
   - `lo` 同时保留 `127.0.0.1/8` 和 `169.254.10.1/32`（`network reload` 后仍在），`mhi_hwip0` 默认 `DOWN`。
   - `169.254.10.2` ping 4/4（0% 丢包，avg `1.961 ms`），`QMI14`（`/dev/wwan0qmi0`）与 `qrtr://3` 读回一致 DMS 版本（`MPSS.HI.2.0.3-00217-SDX55_CPEALL_PACK-1.576560.2.578897.2`）。
   - **`mhi_hwip0` 启停周期（RFC 第 3 封）**：`UP` → `DOWN` 零 dmesg 告警，且 `169.254.10.2` ping 仍 3/3（avg `1.806 ms`）。
   - **`QMI1`（`/dev/wwan0qmi1`，通道 16/17，原 RFC 第 4 封）负向实测**：独立直连发送 CTL `Allocate CID (dms)` 在 8s/10s/15s 下均超时，MSI 3（IRQ 64）计数保持 `110` 零增长；随后已在 `linux-air5` v3 中移除第 4 封补丁及 `QMI1(16/17)` 通道。
2. **双频 Wi-Fi（树莓派 4B `wlan0`）**：
   - `ath11k` 加载 PR `#226` 同源 `board-2.bin`（`d53ce59c...`）与本机 `0:art`（131,072 字节）零报错，双频均报告 `4x4` MIMO（`phy1` `0xf` / `phy0` `0xf0`）；接口 MAC 当前呈现 `00:03:7f` QCA 模板前缀。
   - 2.4 GHz（CH1 HE20）：信号 `-19 dBm`，速率 `72.2 Mbit/s`，获址 `192.168.1.139/24` + IPv6 ULA，ping 5/5（avg `6.173 ms`），LuCI HTTP 正常。
   - 5 GHz（CH36 HE80）：信号 `-24 dBm`，速率 `433.3 Mbit/s`，获址 `192.168.1.139/24` + IPv6 ULA，ping 5/5（avg `5.490 ms`），LuCI HTTP 正常。
3. **官方工具蜂窝拨号与 Wi-Fi 客户端转发**：
   - SIM `usim ready`，中国移动 `460-0` LTE（`RSSI -68 dBm`、`RSRP -94 dBm`、`RSRQ -10 dB`、`SNR 6.0 dB`）。
   - `rmnet_data0`（`mux_id 128` + mapv5 校验和卸载），WDA 确认 `raw-ip` + 双向 `qmapv5`（DL `20`/`16384`），双栈独立 WDS `tethered` 拨通，`IP_HW0(100/101)` 均达 `state: 0x2`。
   - 路由器本机（策略表 `517`）：IPv4 ping `223.5.5.5` 4/4（avg `153.86 ms`）、DNS OK；IPv6 ping `2400:3200::1` 4/4（avg `59.05 ms`）、DNS OK。
   - 树莓派 4B 经 5 GHz Wi-Fi 经临时 `nft` NAT 与策略路由强制转发至 `rmnet_data0`：`ping -I wlan0 223.5.5.5` 5/5（`ttl=46`）、`https://www.baidu.com/` `200 OK`，无线蜂窝出口 IP 与有线 `eth0` 出口 IP 不同；`rmnet_data0` 累计 RX `1,704,342` B / `1,786` 包、TX `553,823` B / `1,318` 包，零错误零丢包。
   - 清理复核：已释放双栈 WDS 句柄、还原 WDA（`raw-ip` + UL/DL `disabled`）、删除临时接口/路由/防火墙规则并恢复默认无线配置，`169.254.10.2` ping 3/3、`QMI14`/`qrtr://3` DMS 正常、`dmesg` 零错误/告警/reset。
4. **5G NR SA n41 独立验证（同次冷启动，非持久 `change-duration=0`）**：
   - 根因定位：`--dms-get-band-capabilities` 确认硬件支持 `NR5G 1, 3, 8, 41, 77, 78`，但原厂 SoftBank NV 的 `NR5G SA band preference` 默认仅开启 `3, 77`（不含 `n41`），且 LTE B8 小区不支持 5G NSA。
   - 经 QMI NAS `0x0033`（`TLV 0x11=lte,5gnr`、`0x2f`/`0x30=1,3,8,41,77,78`、`0x17=0x00` 仅当次上电生效、不改写 SDX55 NV）放开 SA `n41` 后 5 秒内自动驻留中国移动 `460-00` **5G NR SA `nr5g-41`**（NR-ARFCN `533070`，带宽 `60 MHz`，`RSRP -91~-93 dBm`，`SNR 7.5~9.5 dB`，`RSRQ -12 dB`，`5G SA service: available`，TAC `4195454`）。
   - `QMAPv5` + `mux 128` + `tethered`（`IP_HW0` 100/101 `state: 0x2`）双栈拨通：路由器本机 IPv4 ping `223.5.5.5` 5/5（min `35.7 ms` / avg `77.4 ms`）、IPv6 ping `2400:3200::1` 5/5（min `38.9 ms` / avg `54.5 ms`）、IPv4/IPv6 DNS 均解析正常。
   - 树莓派 4B 经 5 GHz Wi-Fi 转发至 5G NR SA n41：`ping -I wlan0 223.5.5.5` 5/5（`ttl=46`，avg `63.1 ms`）、`https://www.baidu.com/` `200 OK`（`0.206 s`）、蜂窝出口 IP（与有线 `eth0` 出口独立）；单流 HTTPS 下载清华源 `Contents-amd64.gz`（`12,699,567` B）耗时 `1.85 s`（约 `6.87 MB/s` / `55 Mbps`）；`rmnet_data0` 累计 RX `13,139,597` B / `9,378` 包、TX `71,125` B / `1,286` 包，零错误零丢包，GICv2m 共享 MSI 5/6（IRQ 66/67）平稳增长（`32639/32514` → `33705/33481`）。
   - 标准 OpenWrt `01_leds` 同步核验：`green:status` 常亮，`green:wlan`（`phy0radio`）随射频启停联动（`1` ↔ `0`），`green:mobile`（`netdev mhi_hwip0 link tx rx`）随 `mhi_hwip0` 启停与流量联动（`1`/闪烁 ↔ `0`）。
   - 清理复核：双栈 WDS 已停、WDA 还原 `raw-ip` + `disabled`、`mhi_hwip0 DOWN`、`lo` 保留 `127.0.0.1/8` + `169.254.10.1/32`、`169.254.10.2` ping 3/3、`QMI14`/`qrtr://3` DMS 正常、`dmesg` 零错误/告警/reset。

仍待另测项：剩余 2 次冷启动 + 3 次暖启动 + 拔盘冷启回退、无卡对照及未改动原厂模块的 TCP 19888 双向长稳。
