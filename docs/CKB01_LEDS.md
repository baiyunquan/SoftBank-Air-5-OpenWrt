# CKB01 前面板灯控

## 显示规则

| 灯 | 规则 |
|---|---|
| 三格蓝色信号灯 | 仅已注册且有有效 LTE/NR RSRP 时亮；未注册、拒绝注册、查询失败、无信号或无效读数时全灭 |
| 信号格数 | RSRP < −110 dBm：1 格；−110 至 < −95：2 格；≥ −95：3 格 |
| 4G/5G | 无可用服务红色；LTE 绿色；NR 有有效 RSRP 且 RF 查询报告当前 NR 接口时蓝色 |
| SIM | 找到本机 PCIe QMI 口且本轮 DMS 版本查询成功为绿色，否则红色；不以 SIM 是否解锁或是否注册判断 |
| Status | LAN 接口就绪绿色常亮，等待 LAN 时绿色慢闪 |
| Wi-Fi | 至少一个 hostapd AP 状态为 ENABLED 时绿色常亮，否则关闭 |
| Power | 保留 SDX55 原厂独立电源自检策略；当前模块正常运行绿亮红灭。独立于蜂窝注册和主控网络状态 |

`ckb01-leds` 由 S98 的独立 procd 服务启动。每轮清空旧采样结果，按 PCIe 父设备发现控制口，
通过 qmi-proxy 执行只读 DMS/NAS GET；请求由已安装的 GNU timeout 限制为 5 秒，采样结束后间隔 15 秒。
Wi-Fi/LAN 每秒检查。仅状态变化写灯、记日志；LAN 等待时更新慢闪。启动立即清除 U-Boot 遗留的信号格。
EDL 维护标记存在时不发 QMI。灯控不更改 MHI、注册策略、SIM/PIN、PDC 或 NV。

```sh
cat /tmp/ckb01-leds/status
logread -e ckb01-leds
/etc/init.d/ckb01-leds restart
```

## GPIO 来源与旧版 DT 兼容

依据项目已有原厂 `extracted_kernel/fdt.dts`、实机 `ipq-live.dts` 和解密 `ledmng.json` 交叉核对。
原厂 IPQ `gpio-led.ko` 的 SetLedOn 分支调用 `gpiod_set_raw_value(..., 1)`，确认以下灯均为高电平亮。

| 原厂 ID | 实物灯 | IPQ TLMM GPIO | 新版 LED 类名 |
|---|---|---|---|
| 0x100 | Wi-Fi 绿 | 3 | green:wlan |
| 0x200 / 0x201 | SIM 红 / 绿 | 11 / 14 | red:sim / green:sim |
| 0x300 | Status 绿 | 16 | green:status |
| 0x400 / 0x401 / 0x501 | 4G/5G 红 / 绿 / 蓝 | 42 / 43 / 18 | red:mobile / green:mobile / blue:mobile |
| 0x600 / 0x601 / 0x602 | 蓝色信号 1 / 2 / 3 | 0 / 19 / 20 | blue:signal1 / blue:signal2 / blue:signal3 |
| 0x603 | 信号红 | 51 | red:signal（本策略保持关闭） |

Power 不属于 IPQ GPIO：原厂 SDX55 DT 中 GPIO78 对应绿灯 ID0，GPIO77 对应红灯 ID1。
本策略沿用模块 `ledmng`，不暂停或替换它。

早期 OpenWrt DT 错把 GPIO42/43 声明为 red:status/green:status。补丁 `0009` 纠正名称，
将真实 Status GPIO16 及其余前面板灯补入 gpio-leds。已启动旧内核无需重启：
灯控根据新 mobile 节点是否存在识别布局，对已有 42/43 使用原 LED 类，其他已核对的 LED GPIO
通过 sysfs 临时取得；GPIO 基址按 `1000000.pinctrl` 动态查找，不能传入任意引脚。
下一版含正确 DT 的内核直接使用 LED 类。

## 2026-12-02 设备验证

- SSH 部署到 USB 持久 ext4 根，procd 服务运行并启用开机启动。
- 新鲜 DMS 查询成功，NAS 为 `not-registered-searching`：`communication=1 bars=0 mobile=red lan=1 wifi=1`。
- GPIO0/19/20 全为 0；GPIO42=1、43/18=0；SIM GPIO14=1、11=0；Status GPIO16=1；Wi-Fi GPIO3=1。
- 只读原厂 `led_dft 2 0/1` 读回 Power 绿=1、红=0。
- 7 项策略回归及 17 项 FIT 检查通过。LED 子树在现有 CKB01 DT 上重新编译、读回全部 11 根引脚匹配。
- 完整新版内核尚未编译/启动；已注册 LTE/NR 的实物灯和断电重启验收待相应现场条件验证。
