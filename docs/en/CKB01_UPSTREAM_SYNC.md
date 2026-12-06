# CKB01 upstream sync — 2026-12-02

## Source revisions

- Builder upstream: `JuliusBairaktaris/Qualcommax_NSS_Builder@04d9186a` (19 new commits), merged into the existing `ckb01-pcie-edl` branch in commit `518630c3`.
- NSS source: `JuliusBairaktaris/openwrt-ppe-nss@02e9fb482d9d664c7ac60063ef4f2f9adce8c0a2`.
- OpenWrt main: `openwrt/openwrt@9fdf81defe107103244874a1fda6f8c7ed5070e1` (76 commits absent from the NSS source).
- Actual source merge: `baiyunquan/openwrt@1176727b99d22dfca5ac3700c057e32948757673`, branch `ckb01-nss-main-20261202`. Both revisions above are its parents. The existing Air 6 default branch was left in place.
- NSS packages: `JuliusBairaktaris/nss-packages@1f60d7e9409930bbd298eae1831c5b76d21eb1d2` (`ppe-nss` branch), pinned as a feed.
- Kernel: Linux 6.18.64. External toolchain: official OpenWrt GCC 15.3.0 / musl 1.2.6.
- Toolchain SHA256: `a6f38ed33de9b4aed2eaea36ceabb7e7f6636007e2926dd4f682c1c986382c6a`.

## Merge decisions and compatibility changes

The source merge has 38 conflicting files. For IPQ807x board includes, retain NSS and add the upstream PMP8074 include. For IPQ60xx, retain NSS and use the upstream MP5496 include instead of the removed local CPU include. Retain NSS QCA tag options alongside the upstream redirect option in target configs. The new mainline CPRv4 driver and its DTS patches replace the old local regulator files.

CKB01 now includes both `ipq8074.dtsi` and `ipq8074-512m.dtsi`: the latter is a memory-layout fragment in the new source and no longer includes the SoC. Add `pmp8074.dtsi` for the new CPU power domain. Retain the verified GPIO37 PHY reset, LAN1 WAN / LAN2 LAN mapping, local GICv2m MSI route, 14-slot MHI profile, DIAG startup, heartbeat and front-panel LED map.

Remove historical patch 0004: core already ships libffi 3.8.0, which conflicts with the old add-file patch. CKB01 still uses ordinary ath11k; this sync does not enable untested NSS Wi-Fi offload.

CKB01 excludes the unused video feed, whose Qt5/Qt6 definitions currently cause recursive Kconfig dependencies even when unselected. Some unrelated, unselected GStreamer packages warn about absent graphics libraries; they are not part of the router configuration. Other source/feed revisions are captured in each build's `source-versions.txt`.

The builder adopts upstream reusable flavour workflows and package/signing changes. The fleet-wide scheduled build remains disabled in this device fork. CKB01's toolchain cache, URL, checksum and config expectation move together to GCC 15.3.0; apt installation retries transient fetch failures.

## Local checks

- All eight remaining builder patches apply to the exact source merge with `--fuzz=0`.
- The complete generic backport / pending / hack and qualcommax kernel patch stack applies to the checksum-verified Linux 6.18.64 archive.
- Full CKB01 DTB compiles (35,846 bytes); model is `OPPO CKB01 (SoftBank Air 5)`.
- Cross compilation succeeds for MHI host/core/PCI/diagnostics, MHI net and WWAN control, DWC host, and generic MSI IRQ objects using the new toolchain. This is a source compatibility check, not a full firmware build or hardware acceptance.
- External compiler executes and produces AArch64 ELF. Final defconfig retains ath11k, MHI, QMI, ModemManager, its rpcd backend and official LuCI protocol UI.
- actionlint accepts the CKB01 workflows and the merged builder/flavour workflows; shell syntax and git whitespace checks pass.

All FIT/initramfs/USB/preflight validation failures remain advisory. Genuine compilation errors remain failures. Available raw ITB, IMG and logs must still be uploaded. Firmware build success and real-device boot/network validation remain pending the new Actions build and subsequent hardware boot.

## Primary branch cleanup

`master` carries the source/toolchain and LED updates above with the abandoned PCIe EDL and maintenance implementation removed. The ordinary router workflow is the only CKB01 firmware build on master. PCIe DIAG routing, read-only EFS, OEM/ADB management, the 14-slot MHI profile and GICv2m MSI route are retained. The old `ckb01-pcie-edl` branch keeps the experimental history.
