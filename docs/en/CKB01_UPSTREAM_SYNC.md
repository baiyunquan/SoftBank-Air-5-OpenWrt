# CKB01 independent sync — 2026-12-22

## Independence note

This repository has decoupled from `JuliusBairaktaris/Qualcommax_NSS_Builder` (which moved to Linux 7.3). The local `upstream` remote was removed; the GitHub-level fork association is detached in place via GitHub Support (`Detach a fork`), preserving full history and URLs. Going forward, builds track official `openwrt/openwrt main` (SNAPSHOT, Linux 6.18.x) with the NSS overlay maintained independently in `baiyunquan/openwrt`.

## Source revisions

- OpenWrt main (SNAPSHOT): `openwrt/openwrt@4c9b8b49c42ae9b2dcef17f2372be1cea24548ab` (Linux `6.18.68`, `LINUX_KERNEL_HASH-6.18.68 = 9d7f704852de64d324b3583de3c639762895dfb4a00ef788a7109ac6591e340b`).
- Previous base (preserved): `baiyunquan/openwrt@1176727b99d22dfca5ac3700c057e32948757673` (branch `ckb01-nss-main-20261202`, Linux `6.18.64`).
- New merged branch: `baiyunquan/openwrt@980082901e8f52c097d6a5c37e755010f2e46a4e` (branch `ckb01-nss-main-20261222`, merge commit `a91f1b983b`, `e137ec2849` rebasing `pending-6.18/{652-ppp,653-pppoe}` and `mac80211/nss-wifi/912`, and `980082901e` dropping two `uclient` HTTP header patches superseded by `uclient-2026.12.14`).
- NSS packages feed: `JuliusBairaktaris/nss-packages@1f60d7e9409930bbd298eae1831c5b76d21eb1d2` (pinned SHA).
- `mac80211`: `PKG_SOURCE_VERSION:=7.2`, `PKG_RELEASE` bumped `20 -> 23`; `patches/nss-wifi/*` unchanged.
- Prebuilt toolchain: official OpenWrt snapshot GCC 15.3.0 / musl. `scripts/ckb01-toolchain.py` now checks the sibling `sha256sums` file dynamically, with pinned fallback updated to `fc7c717bc1452da5fb757a1abbb3a8f325df133209860bc2e5f6920a664a11e1`.

## Merge decisions and cherry-picked `nss-wifi-drv` fixes

- `qca_edma` / `qca_ppe` drivers and headers: checked out from `ppe-nss/ppe-nss`, which already carries the 6.18-guarded integration of `openwrt/main`'s 60 virtual-port / fraglist-GRO commits alongside `soc/qcom/` exports, `0173..0177` IPQ8074 NPU rail support, and `65ce246be4` (already present as `3cdac6febc`).
- `package/base-files/files/sbin/sysupgrade`: retained NSS `network shutdown/restart` together with `main`'s `ubus -S` exit-10 handoff check.
- `target/linux/qualcommax/patches-6.18/0956-net-dsa-qca8k-support-the-qca-etype-tagging-protocol.patch`: kept the `qca-8021q`-compatible version paired with `pending-6.18/968-01..18` (applies cleanly with `--fuzz=0`, +4 line offset on Linux 6.18.68 + `714-02`).
- Seven cherry-picked Dec 2026 `nss-wifi-drv` fixes (in order):
  1. `68d2d3c4bb` (`6696ce6e19`): drop the port-arming work item
  2. `b73858c7c8` (`746fa751ab`): drive only NSS core 0
  3. `166f42b73f` (`7a4438d592`): vote the NPU rail corner through `npu_cpr` (matches `0177`'s `power-domains = <&npu_cpr 0>`)
  4. `674a674284` (`1207f6c755`): credit firmware counters to conntrack
  5. `902efd1e9d` (`04c84a874c`): credit a destroyed rule's last record to conntrack
  6. `0c3c9b3051` (`f58a6998eb`): keep a bridged connection over a VLAN port
  7. `23b3616607` (`cb5af3d440`): withdraw a bridged rule when its port leaves the bridge
- Explicitly skipped: `e5654ef964` (`openwrt/main`'s `firewall4` is still `2026-11-12` `dab12e76` without live flowtable reload; keeps `/usr/share/nss-wifi/flowtable.sh` and `95-ckb01-nss-flowtable`) and `07f3a89014` (`tag_8021q` switch-port bridging rework).

## Patch refresh and deduplication

- `0001-qualcommax-add-oppo-ckb01.patch`: updated `Base:` to `980082901e8f52c097d6a5c37e755010f2e46a4e`, refreshed `ipq807x.mk` and `config-default` offsets.
- `0002-qualcommax-enable-ckb01-ath11k.patch`: refreshed `ipq807x.mk` offset.
- `0003-qualcommax-ckb01-sdx55.patch` (`950`) and `0006-qualcommax-ckb01-mhi-diagnostics.patch` (`951`): regenerated against Linux `6.18.68` + `backport-6.18/{908-2,908-3,935}` + `pending-6.18/{790,936}` with `--fuzz=0` and zero offset (adapted to `6.18.68`'s `mhi_pdev->no_m3 = info->no_m3;`).
- `0011-nss-wifi-drv-rmnet-redir.patch`: refreshed `nss_drv.h` and `nss_flow.c` offsets (`437 -> 455`).
- `0012-qualcommax-ckb01-dae-socket-bpf.patch`: **deduplicated** by removing `CONFIG_BLK_DEV_LOOP=y` (now built-in upstream in `qualcommax/config-6.18`); retains `BPF_STREAM_PARSER`, `NETKIT`, and `NET_SOCK_MSG`.
- `0005`, `0009`, `0010`, `0013`: unchanged, verified `--fuzz=0`.
