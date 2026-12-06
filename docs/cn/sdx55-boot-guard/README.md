# SDX55 USB 调试启动开关

[日本語](../../jp/sdx55-boot-guard/README.md) | [English](../../en/sdx55-boot-guard/README.md)

状态：已安装并从 SDX55 读回脚本摘要与开关文件。2026-10-19 自动 USB 启动后观察到 OpenWrt 连续运行至少 781 秒，详见 [`../USB_STABILITY_TEST_20261019.md`](../USB_STABILITY_TEST_20261019.md)。

## 看门狗和重启策略

实机原厂 `/usr/lib/oppo/platform_pet_dog.sh` 配置硬件 watchdog，设置约 25 秒 bark / 29 秒 bite，向 `0x17817004` 写 1 喂狗，每 5 秒一次，启动脚本仅持续约 120 秒。

实机 `/etc/sysdaemon/reglist/service_daemon_reg.json` 还配置了启动监视：`StartTime=90`、`MonitorMode=1`，远端为 IPQ 的 `169.254.10.1:19888`。OpenWrt 没有原厂 IPQ 业务框架。

不能只因存在这两段代码就断言每次复位都出自同一路径；尚未取得此前某次复位的专用原因寄存器/标志。原先只在运行时执行的临时喂狗措施没有消除 OpenWrt 复位；后来将调试开关和看门狗脚本修改持久化到 SDX55。本次持久化设置下系统运行超过 11 分钟，没有复位。这个结果支持该守护开关有帮助，但不能单独证明所有历史复位的根因。

## 最小持久化修改

修改一个原厂脚本 [`platform_pet_dog.sh`](../../sdx55-boot-guard/platform_pet_dog.sh)，新增数据区开关 `/data/air5-usb-debug-guard.enabled`。

- 开关不存在：原来的 120 秒启动喂狗流程。
- 开关存在：继续每 5 秒喂狗，同时暂停 service_daemon，使原厂业务启动/心跳检查不触发调试期间重启。
- 原 watchdog 寄存器初值保持原厂值；本补丁不将硬件 watchdog 从设备中删除。
- 这是调试开关。service_daemon 的其他业务监视也会随该进程暂停，不能称为仅关闭一条特定心跳检查的量产方案。

原文件 SHA256：`e4d254f1c1cdc90e3e2c2b3765a16b552626fc0a35588baef0746306a68e49e6`，350 字节。

补丁文件 SHA256：`83e04df461f1f629b6efc361515e13870c1b7ef60459cc9e243ad28c2d513b7a`，631 字节。

[`install-on-sdx55.sh`](../../sdx55-boot-guard/install-on-sdx55.sh) 在执行前匹配本机原文件和补丁摘要，检查 shell 语法，将原文件和监视配置备份到 `/data/air5-usb-guard-backup`，通过同目录原子改名替换脚本，最后将 UBIFS 根挂载恢复为只读。只有实际读回安装状态及文件摘要后，才能报告安装成功。

## 回退

在能访问 SDX55 的原厂 IPQ root 中删除开关并同步，然后对整机断电上电：

```sh
oatprsync -e 169.254.10.2 'rm -f /data/air5-usb-debug-guard.enabled; sync'
```

已经暂停的 service_daemon 需通过完整重启恢复；删除标记后不要把当前进程状态当作已经恢复。

若要完全恢复原文件，在 SDX55 root 执行以下命令前，先确认备份 SHA256 与上面的原文件摘要一致：

```sh
sha256sum /data/air5-usb-guard-backup/platform_pet_dog.sh.original
mount -o remount,rw /
cp -p /data/air5-usb-guard-backup/platform_pet_dog.sh.original /usr/lib/oppo/platform_pet_dog.sh.air5-restore
mv /usr/lib/oppo/platform_pet_dog.sh.air5-restore /usr/lib/oppo/platform_pet_dog.sh
sync
mount -o remount,ro /
rm -f /data/air5-usb-debug-guard.enabled
sync
```

## 备份限制

完整在线原始 MTD 备份尚未完成。在读完 mtd0/sbl 和 mtd1/mibib 后，开始读取 mtd2/efs2 时 SDX55 通信中断。不能将现有文件称为全部 27 分区备份，也不应在未调查原因时反复在线读取 EFS2。

原厂看门狗脚本另有电脑副本（[`docs/sdx55-boot-guard/platform_pet_dog.sh.original`](../../sdx55-boot-guard/platform_pet_dog.sh.original)）和 U 盘副本：`air5-backup/sdx55-boot-guard/platform_pet_dog.sh.original`。
