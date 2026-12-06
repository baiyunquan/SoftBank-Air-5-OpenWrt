# SDX55 无 U 盘启动：本项目实机安装方法

[日本語](persistence.md) · [返回 README](../README.md)

2026-12-06，我们将自己的 Actions ITB 通过原厂脚本安装到 SDX55，读回校验后，已实际断电、拔掉 U 盘并成功启动 OpenWrt。本文记录这次操作，并使用同一流程的自动化脚本。

## 使用脚本

新的 Actions 构建通过 `ckb01-oem-tools` 包将脚本安装到 **`/root/backup-itb/install.sh`**，不会开机自动执行。Actions 构建附件也包含 `install-itb.sh`。旧镜像没有此脚本时，将仓库 `packages/ckb01-oem-tools/files/install-itb.sh` 复制到设备上述位置，再执行 `chmod 700 /root/backup-itb/install.sh`。

先从可用的 OpenWrt 登录 root，确保 `ckb01-oem` 可以与模块通信。下载[已实机验证的 Pre-release `ckb01-20261204-ac322de`](https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/tag/ckb01-20261204-ac322de) ITB，然后执行：

```sh
wget -O /tmp/uImage-initramfs.itb 'https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/download/ckb01-20261204-ac322de/openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb'
/root/backup-itb/install.sh /tmp/uImage-initramfs.itb 15d0f4b65b15c6bbac28a366ba4afbbc5b40358541bf0ea7fcef7a214d4df54c
```


镜像大小 21,957,680 字节。第二个参数为 SHA256，脚本会校验输入及模块上传文件。未来使用其他构建时，须同时更换文件和对应的 SHA256。

## 脚本执行的操作

1. 确认机型、FIT 文件头、摘要、大小及原厂脚本存在，确认没有待安装镜像、USB gadget 未挂载启动盘。
2. 拉取当前内部 FAT 镜像到 `/root/backup-itb/<时间-PID>/ipqimage.bin.before`，与模块摘要核对，保存摘要和安装日志。
3. 上传候选 ITB 到 SDX55 临时文件，在模块 `/data/air5-itb-backups/<时间-PID>/` 另存更新前镜像和原厂脚本。
4. 校验并将候选文件移到 `/data/uImage-initramfs.itb`，执行模块侧 `sync`，立即调用原厂 `/usr/lib/oppo/init_ipq_image2.sh` 重建内部 FAT 启动镜像。
5. 只读挂载生成的 FAT，核对内部 ITB 的 SHA256，卸载并恢复模块根分区只读。成功时打印 `INSTALL_VERIFIED_NO_REBOOT`。

这是手动更新 SDX55 启动镜像，不改 SPI U-Boot，不改频段、SIM 或看门狗。脚本不自动重试或重启。失败时查看安装日志，通信超时不能当成未写入，也不要立即断电。

## 完成后启动

成功后先将 `/root/backup-itb/` 中的备份另存到电脑，特别是当前正在 RAM 系统运行时。模块 `/data` 内的另一份备份可跨断电保留。

完全断电后拔掉 U 盘，等待约 10 秒重新上电。启动时等待 `AIR5ROOT` 约 30 秒后进入 RAM 根文件系统。LAN1 为 WAN，LAN2 与双频 Wi-Fi 为 LAN，管理地址 **192.168.5.1**。

本版本只实现启动镜像持久化，未集成配置自动保存和恢复，RAM 内修改重启后丢失。替换内部镜像后，拔掉 U 盘将启动该镜像。恢复原厂需要从原厂备份 FAT 提取原厂 ITB，再用本脚本及其实际 SHA256 安装。

## 鸣谢

感谢 [Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) 分享 SDX55 原厂更新机制及无盘启动经验，见[原作者说明](https://github.com/Chibiaoiro/openwrt-ckb01/blob/main/docs/persistence.md)。本页及脚本依据我们自己的实机刷写过程整理。原先转载文档的许可证声明保留于 [persistence-upstream-LICENSE.txt](persistence-upstream-LICENSE.txt)。
