# CKB01 上游同步 — 2026-12-02

## 源码版本

- Builder 上游：`JuliusBairaktaris/Qualcommax_NSS_Builder@04d9186a`（19 个新提交），在提交 `518630c3` 中合并入现有的 `ckb01-pcie-edl` 分支。
- NSS 源码：`JuliusBairaktaris/openwrt-ppe-nss@02e9fb482d9d664c7ac60063ef4f2f9adce8c0a2`。
- OpenWrt main：`openwrt/openwrt@9fdf81defe107103244874a1fda6f8c7ed5070e1`（包含 NSS 源码中尚未合入的 76 个提交）。
- 实际源码合并：`baiyunquan/openwrt@1176727b99d22dfca5ac3700c057e32948757673`，分支 `ckb01-nss-main-20261202`。上述两个版本均作为其父提交记录。原有的 Air 6 默认分支保持不变。
- NSS 软件包：`JuliusBairaktaris/nss-packages@1f60d7e9409930bbd298eae1831c5b76d21eb1d2`（`ppe-nss` 分支），作为 feed 固定版本。
- 内核：Linux 6.18.64。外部工具链：官方 OpenWrt GCC 15.3.0 / musl 1.2.6。
- 工具链 SHA256：`a6f38ed33de9b4aed2eaea36ceabb7e7f6636007e2926dd4f682c1c986382c6a`。

## 合并决策与兼容性变更

本次源码合并存在 38 个冲突文件。对于 IPQ807x 板级 include，保留 NSS 并添加上游的 PMP8074 include。对于 IPQ60xx，保留 NSS 并使用上游的 MP5496 include 替代已移除的本地 CPU include。在 target 配置中同时保留 NSS QCA tag 选项与上游的 redirect 选项。新的主线 CPRv4 驱动及其 DTS 补丁取代了旧的本地稳压器（regulator）文件。

CKB01 现在同时包含 `ipq8074.dtsi` 和 `ipq8074-512m.dtsi`：后者在新源码中是一个内存布局片段，不再包含 SoC 定义。新增 `pmp8074.dtsi` 以支持新的 CPU 电源域。保留已验证的 GPIO37 PHY 复位、LAN1 WAN / LAN2 LAN 端口映射、本地 GICv2m MSI 路由、14 槽位 MHI 配置、DIAG 启动、心跳机制以及前面板 LED 映射。

移除历史补丁 0004：核心源码已自带 libffi 3.8.0，与旧的增补文件补丁冲突。CKB01 仍使用常规 ath11k；本次同步未启用未经测试的 NSS Wi-Fi 卸载。

CKB01 排除了未使用的 video feed，其 Qt5/Qt6 定义目前即使未选中也会导致递归 Kconfig 依赖问题。部分无关且未选中的 GStreamer 软件包会发出缺少图形库的警告；它们不属于路由器配置的一部分。其他源码和 feed 版本信息记录在每次构建的 `source-versions.txt` 中。

Builder 采用了上游可复用的 flavour 工作流以及软件包/签名变更。在此设备 fork 中，全系列定时构建仍保持禁用。CKB01 的工具链缓存、URL、校验和以及配置预期已同步迁移至 GCC 15.3.0；apt 安装会对临时拉取失败进行重试。

## 本地检查

- 剩余全部 8 个 builder 补丁均以 `--fuzz=0` 无模糊地应用到精确的源码合并提交上。
- 完整的 generic backport / pending / hack 以及 qualcommax 内核补丁栈均能应用到经过校验和验证的 Linux 6.18.64 归档源码上。
- 完整的 CKB01 DTB 编译通过（35,846 字节）；型号为 `OPPO CKB01 (SoftBank Air 5)`。
- 使用新工具链成功交叉编译了 MHI host/core/PCI/diagnostics、MHI net 与 WWAN control、DWC host 以及 generic MSI IRQ 目标文件。这是一项源码兼容性检查，而非完整固件构建或硬件验收。
- 外部编译器可执行并生成 AArch64 ELF。最终 defconfig 保留了 ath11k、MHI、QMI、ModemManager、其 rpcd 后端以及官方 LuCI 协议界面。
- actionlint 检查通过 CKB01 工作流以及合并后的 builder/flavour 工作流；shell 语法检查与 git 空白字符检查均通过。

所有 FIT/initramfs/USB/preflight 校验失败仍仅作为警告（advisory）。真正的编译错误仍视为失败。可用的原始 ITB、IMG 和日志仍必须上传。完整固件构建是否成功以及实机启动/网络验证仍有待新的 Actions 构建和随后的硬件启动确认。

## 主分支清理

`master` 携带上述源码/工具链及 LED 更新，并移除了已废弃的 PCIe EDL 与维护实现。普通路由器工作流是 `master` 上唯一的 CKB01 固件构建工作流。PCIe DIAG 路由、只读 EFS、OEM/ADB 管理、14 槽位 MHI 配置及 GICv2m MSI 路由均予以保留。旧的 `ckb01-pcie-edl` 分支保留实验历史记录。
