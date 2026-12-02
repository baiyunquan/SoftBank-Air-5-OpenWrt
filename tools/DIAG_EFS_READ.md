# C 版 DIAG EFS 读取器

源码：[diag_efs_read.c](diag_efs_read.c)。参考用户指定的 [qcdm-efs2/efs2.py](https://github.com/grmrgecko/qcdm-efs2/blob/309997a175f895f44908b6d2878c9c4813044f89/efs2.py)，读取协议使用 EFS subsystem 19。

## 读取对象

`backup /` 导出模块 DIAG 可访问的逻辑 EFS 文件树。**不是原始 11MiB mtd2 镜像**，也不覆盖未获准读取或未实现的文件类型。错误、跳过与部分文件均记录，不把它们标成完整备份。

工具只实现 HELLO、STAT、READLINK、OPENDIR/READDIR/CLOSEDIR、只读 OPEN/READ/CLOSE 和 DIAG 版本查询。没有 EFS/NV 写入、删除、格式化、重启、EDL 命令。

## 编译与目标

```sh
cd /home/liaic/Documents/softbank_air5
sh tools/build_diag_efs_read.sh
```

| 程序 | 运行位置 | 架构 / 依赖 |
| --- | --- | --- |
| `diag_efs_read-armv7` | SDX55 模块 Linux | ARMv7 EABI、静态 musl |
| `diag_efs_read-aarch64` | IPQ 主控 Linux / 主线 OpenWrt | AArch64、静态 glibc |

脚本使用本地已有的两个交叉编译器，支持 `ARM_TOOLCHAIN` / `AARCH64_CC` 覆盖路径。编译启用 `-Wall -Wextra -Werror -Wformat=2`，不需要在设备安装 Python 或 libdiag。

## 原厂系统首选部署路径

电脑 SSH 进入的是 IPQ；使用原厂 `oatprsync` 将 ARM32 程序送到 SDX55：

```sh
scp -O tools/diag_efs_read-armv7 tools/run_diag_efs_on_sdx55.sh root@192.168.3.1:/tmp/
ssh root@192.168.3.1
```

先确认命令代理和文件服务均可用：

```sh
oatprsync -e 169.254.10.2 'uname -a > /tmp/efs-target.txt'
oatprsync -g 169.254.10.2 /tmp/efs-target.txt /tmp/efs-target.txt
cat /tmp/efs-target.txt
```

应看到 `sdxprairie`、`armv7l`、`4.14.206-perf`，而非 IPQ 的 oatp/aarch64/4.4.60。

代理连通后，在 IPQ 执行：

```sh
sh /tmp/run_diag_efs_on_sdx55.sh /tmp/diag_efs_read-armv7 /tmp/air5-diag-efs-run1
```

包装脚本会：

1. 对命令/文件通道作带返回文件的连通确认。
2. 用 `-p 本地来源 远端目标` 上传，读回 SHA256 确认程序一致。
3. 在 SDX55 `/tmp` 内启动程序，先 EFS HELLO，成功后导出根文件树。
4. 保存身份、HELLO/backup 日志与返回码、原始报文 trace、逐文件 manifest。
5. 在模块上生成 SHA256SUMS 和 tar.gz，经 `-g 本地目标 远端来源` 取回归档，核对归档摘要。

结果在 IPQ 的 `/tmp/air5-diag-efs-run1/archive.tar.gz`。电脑取回：

```sh
scp -O root@192.168.3.1:/tmp/air5-diag-efs-run1/archive.tar.gz ./air5-diag-efs-run1.tar.gz
scp -O root@192.168.3.1:/tmp/air5-diag-efs-run1/archive.sha256 ./air5-diag-efs-run1.sha256
```

每次使用新的 run 名称。程序不覆盖已有最终文件或 `.partial`；包装脚本也拒绝复用已有的输出目录。没有完成标志时保留所有现场文件，以模块实际进程/日志为准，不重复启动同一任务。

## 单独读取与传输方式

在 SDX55 本机：

```sh
/tmp/diag_efs_read-armv7 -t diag --abi new hello
/tmp/diag_efs_read-armv7 -t diag --abi new ls /
/tmp/diag_efs_read-armv7 -t diag --abi new stat /policyman/carrier_policy.xml
/tmp/diag_efs_read-armv7 -t diag --abi new pull /policyman/carrier_policy.xml /tmp/carrier_policy.xml
```

实际上传程序路径以包装脚本 session 为准；上述 `/tmp/diag_efs_read-armv7` 是手动部署示例。

主线 OpenWrt 的裸 QCDM 口使用 HDLC，不带原厂 diagchar 用户态头：

```sh
./diag_efs_read-aarch64 -t hdlc -d /dev/wwan0qcdm0 --trace /tmp/efs.trace hello
```

`wwan0qcdm0` 仅为示例，必须核对实际 PCI 父设备与 DIAG 通道。

原厂 `/dev/diag` 使用 `-t diag`：

- `--abi new`：SDX55 原厂 libdiag 的24字节 logging 参数布局，包含末尾的本地设备掩码；建立会话前执行 ioctl37 回调注册。
- `--abi qsdk`：IPQ 原厂 libdiag 的 req_mode/peripheral_mask/mode_param 布局。
- `--abi old`：只接收整数 mode 的旧内核布局；不是本机 IPQ 默认布局。
- `--proc 0`：当前 SoC 的诊断路由；在 SDX55 本机使用此值。
- `--proc 1`：远端 MDM，要求 ioctl32 的远端 mask 支持；仅有 mask 并不证明模块端 MHI DIAG 已接通。

native 模式通过临时 ioctl logging session 接收 DIAG，关闭时请求恢复 USB 路由并释放会话；不修改 debug_transport.conf。不能把 IPQ 本地 EFS 误记为 SDX55 EFS。

## 成功判据与局限

- HELLO 收到匹配 subsystem/opcode 的合法回复。
- HDLC CRC16 通过；READ 回复中的 fd、offset、nread 和包长均检查。
- 文件读取达到 STAT 长度，短读不标成功；结束再次核对大小/模式，成功文件 fsync 后从 `.partial` 改名。
- 目录结束仅接受 errno=0 的空名字；错误不当作正常 EOF。
- 每个失败文件/目录均记入 `files.manifest.tsv`；退出码2表示部分导出，传输超时后中止进一步遍历。
- 符号链接用 READLINK 读取，原始目标另存为 `<原文件名>.symlink-target`，manifest 标为 LINK_TARGET；不在电脑文件系统上跟随模块绝对路径。
- DIAG `0x13` 为 BAD_CMD，不伪装成模块返回的 EFS errno=13；程序将其映射为本地 EOPNOTSUPP，并在日志保存原始拒绝类型。
- `backup.exit=0`、manifest 的 COMPLETE 和归档摘要匹配，才是本工具访问范围内的完整导出；它仍不是活跃 EFS 的原子快照，也不证明受保护区域均已导出。
- 若 HELLO 不通，不尝试强读 mtd2 或通过重启/复位掩盖错误。

## 2026-10-22 现场进展

**冷启动后的更新：** 已经在 SDX55 本机成功运行 C 读取器，HELLO通过；两次导出886个普通文件逐字节一致。最终还保存了1个符号链接目标，5个路径被DIAG拒绝。归档已取回电脑，归档SHA256及内部895项校验全部通过。见 [实机备份报告](../research/SDX55_DIAG_EFS_BACKUP_20261022.md) 和项目 `air5-backup/sdx55-efs-diag-20261022/`。

以下为冷启动前的历史状态，已被上述结果更新：

已编译两种架构，SSH 上传至 IPQ，并逐项比较本地与 IPQ SHA256；ARM32 程序可在该 IPQ 的兼容执行环境中显示 usage。

开始时 `oatprsync -e/-g` 曾返回 SDX55 身份/进程数据；后续该管理 IP 仍能 ping 通，但 TCP21666 命令代理与 TCP20208 文件服务均出现 `Connection refused`，导致无法继续把程序上传到 SDX55。IPQ 原厂远端 MDM DIAG HELLO 也超时，未取得有效 EFS 回复。

**截至本记录，没有取得新的 SDX55 EFS 备份。** 程序存在和编译成功不等于模块协议已验收。当前现场日志与参考源保存在 `research/diag-efs-backup-20261022/`。需要管理服务恢复后继续；不得将本轮传输到 IPQ 的程序称作已经在 SDX55 执行成功。
