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
