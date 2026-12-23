# CKB01 独立同步 — 2026-12-22

## 独立演进说明

本仓库已从 `JuliusBairaktaris/Qualcommax_NSS_Builder`（已转向 Linux 7.3）独立演进，移除本地 `upstream` 远端（GitHub 平台层 Fork 关系通过 GitHub Support 的 `Detach a fork` 原地解除，保留完整历史与 URL）。此后底层源码固定跟进官方 `openwrt/openwrt main`（SNAPSHOT，Linux 6.18.x），由 `baiyunquan/openwrt` 独立维护 NSS 叠加层。

## 源码版本

- OpenWrt main (SNAPSHOT)：`openwrt/openwrt@4c9b8b49c42ae9b2dcef17f2372be1cea24548ab`（Linux `6.18.68`，`LINUX_KERNEL_HASH-6.18.68 = 9d7f704852de64d324b3583de3c639762895dfb4a00ef788a7109ac6591e340b`）。
- 上一基线：`baiyunquan/openwrt@1176727b99d22dfca5ac3700c057e32948757673`（分支 `ckb01-nss-main-20261202`，Linux `6.18.64`），保留不动。
- 新合并分支：`baiyunquan/openwrt@980082901e8f52c097d6a5c37e755010f2e46a4e`（分支 `ckb01-nss-main-20261222`），合并提交 `a91f1b983b`，在 `e137ec2849` 修复 `pending-6.18/{652-ppp,653-pppoe}` 与 `mac80211/nss-wifi/912`，并在 `980082901e` 移除已被官方 `uclient-2026.12.14` 取代的两个旧补丁。
- NSS 软件包：`JuliusBairaktaris/nss-packages@1f60d7e9409930bbd298eae1831c5b76d21eb1d2`（固定 SHA）。
- `mac80211`：`PKG_SOURCE_VERSION:=7.2`，`PKG_RELEASE` 由 `20` 升至 `23`；`patches/nss-wifi/*` 无需改写。
- 预编译工具链：官方 OpenWrt snapshot GCC 15.3.0 / musl，`scripts/ckb01-toolchain.py` 改为优先对照同目录 `sha256sums` 动态校验（回退哈希更新为 `fc7c717bc1452da5fb757a1abbb3a8f325df133209860bc2e5f6920a664a11e1`）。

## 合并决策与精选 `nss-wifi-drv` 修复

- `qca_edma` / `qca_ppe` 驱动与头文件：从 `ppe-nss/ppe-nss` 取回已完成 6.18 兼容集成（`LINUX_VERSION_CODE` 守卫）的 `qca_edma`/`qca_ppe` 与 `soc/qcom/` 头文件，避免手工拼接 `openwrt/main` 60 个虚拟端口/fraglist-GRO 重构提交带来的歧义；`qca_ppe_main.c` 与 `qca_ppe_vp.c` 已包含 `0173..0177` IPQ8074 NPU rail 与 `65ce246be4` 分流保护（原提交 `3cdac6febc` 已在基线中）。
- `package/base-files/files/sbin/sysupgrade`：同时保留 NSS 所需的 `network shutdown/restart` 与上游 `main` 的 `ubus -S` exit-10 交接判定。
- `target/linux/qualcommax/patches-6.18/0956-net-dsa-qca8k-support-the-qca-etype-tagging-protocol.patch`：保留与 `pending-6.18/968-01..18`（`qca-8021q`）配套的版本（在 Linux 6.18.68 + `714-02` 上以 `--fuzz=0` +4 行偏移应用）。
- 精选合入的 7 个 2026-12 `nss-wifi-drv` 修复（按顺序）：
  1. `68d2d3c4bb`（`6696ce6e19`）：移除冗余 port-arming work item
  2. `b73858c7c8`（`746fa751ab`）：驱动层硬锁仅允许 NSS core 0 probe
  3. `166f42b73f`（`7a4438d592`）：通过 `npu_cpr` 电源域对 NPU rail 投票（与 `0177` 补丁的 `power-domains = <&npu_cpr 0>` 完全匹配）
  4. `674a674284`（`1207f6c755`）：将 NSS 固件统计回写到 conntrack
  5. `902efd1e9d`（`04c84a874c`）：销毁规则时回写最后一段 conntrack 统计
  6. `0c3c9b3051`（`f58a6998eb`）：保持 VLAN 端口上的桥接连接
  7. `23b3616607`（`cb5af3d440`）：桥接端口离开时撤销过期规则
- 显式跳过：`e5654ef964`（官方 `main` 的 `firewall4` 停在 `2026-11-12` `dab12e76`，尚未合入流表热更新；保留 `/usr/share/nss-wifi/flowtable.sh` 与 `95-ckb01-nss-flowtable`）和 `07f3a89014`（`tag_8021q` 交换机端口桥接大改）。

## 补丁刷新与去重

- `0001-qualcommax-add-oppo-ckb01.patch`：更新 `Base:` 至 `980082901e8f52c097d6a5c37e755010f2e46a4e`，刷新 `ipq807x.mk` 与 `config-default` 行号。
- `0002-qualcommax-enable-ckb01-ath11k.patch`：刷新 `ipq807x.mk` 行号。
- `0003-qualcommax-ckb01-sdx55.patch`（`950`）与 `0006-qualcommax-ckb01-mhi-diagnostics.patch`（`951`）：基于 Linux `6.18.68` + `backport-6.18/{908-2,908-3,935}` + `pending-6.18/{790,936}` 重建至 `--fuzz=0` 零偏移（适配 `6.18.68` 新增的 `mhi_pdev->no_m3 = info->no_m3;`）。
- `0011-nss-wifi-drv-rmnet-redir.patch`：刷新 `nss_drv.h` 与 `nss_flow.c` 行号（`437 -> 455`）。
- `0012-qualcommax-ckb01-dae-socket-bpf.patch`：**去重**，删除已在官方 `qualcommax/config-6.18` 中内置的 `CONFIG_BLK_DEV_LOOP=y`，仅保留 `BPF_STREAM_PARSER`、`NETKIT`、`NET_SOCK_MSG`。
- `0005`、`0009`、`0010`、`0013`：保持不变，`--fuzz=0` 通过。
