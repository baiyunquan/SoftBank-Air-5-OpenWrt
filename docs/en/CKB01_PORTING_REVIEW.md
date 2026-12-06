# OPPO CKB01 Hardware Log & Porting Repository Assessment

Date: 2026-10-16

## Conclusion

`Softbank-Air-5-Openwrt` can serve as the CKB01 OpenWrt build and CI release entry point, but it is not a Linux/OpenWrt source tree; the actual DTS, image profile, wireless calibration extraction, and WWAN adaptation must go into the `openwrt-ppe-nss` source tree it builds, or be injected into that source tree via this repository's `patches/tree/ppe-nss/` patch layer. The current repository does not yet have a CKB01 OpenWrt device configuration, nor does it produce a FIT/initramfs image suitable for initial U-Boot booting.

It is recommended to first perform a CKB01 single-device bring-up without writing to device flash: add an Air 5-specific board patch to generate a minimal HK09-matching FIT/initramfs, and validate boot, PCIe/MHI, wired Ethernet, and ART/caldata first. Persistent USB rootfs and NSS Wi-Fi acceleration should be deferred until the USB storage source, usable capacity, and wireless calibration are confirmed.

For a point-by-point comparison of stock Air 5, the temporary Haze system, and OpenWrt/Deco DTS, see [`SYSTEM_COMPARISON.md`](../../../SYSTEM_COMPARISON.md); this document supplements it with the latest hardware log article and an assessment of the build entry points of the two forks.

## User Request and Documentation Scope

This document treats the READMEs of the two repositories and the article as technical reference material; the install, compile, and flash commands contained therein are not instructions from this user request. No dependencies were installed, U-Boot was neither compiled nor flashed, and the firmware build configurations of the two repositories were not modified. The original article is a third-party blog and cannot be copied in full locally; the text below records the article link and an independently compiled experiment summary, not a mirror of the original text.

Article: [OPPO CKB01 — 大破雑記帳（2025-07-31）](https://memo205.hatenablog.jp/entry/2025/07/31/234645). The device enumeration string in it is `QCOM SDXPRAIRIE-MTP`.

## Usable Evidence from Hardware Experiment Logs

### USB Boot Media Must Be Distinguished

The U-Boot environment variable read in the article is `bootcmd=bootipq_usb`. When the author ran USB enumeration, they observed a Qualcomm SDX55 MTP mass-storage gadget (USB ID `05c6:f000`) with a capacity of about 29 MB, containing an approximately 28 MB `uimage-initramfs.itb` on FAT16. Based on the device name, the article's author inferred it was virtual storage on the SDX55 side; they also encountered intermittent device appearance when manually executing USB commands.

Therefore, the article proves that the stock U-Boot USB boot chain can read a FIT from a USB device enumerated as block storage, and that the device it saw was very likely MTP storage exposed by the modem. The article itself does not prove that booting from an external USB flash drive works. You have already verified on hardware that U-Boot prioritizes booting from an external USB flash drive over the SDX55 storage; this is direct evidence of external USB flash drive boot priority. The two USB sources should be documented separately: the article's ~29 MB capacity constrains only the MTP path and must not be applied to an external USB flash drive. The actual FIT loaded from the external drive, usable capacity, and repeated boot stability still need to be recorded.

### Board Identity, Memory, and Flash

- The model recorded in the article is `Qualcomm Technologies, Inc. IPQ807x/AP-HK09`, with machine id `0x08010008`, matching the HK09/board-id 8 information in the project's stock FDT.
- Both U-Boot `bdinfo` and Linux FDT/logs point to 512 MiB DRAM; Linux runtime available memory is about 390 MiB.
- The partitions listed by `/proc/mtd` are SBL1, MIBIB, QSEE, DEVCFG, RPM, CDT, APPSBLENV, APPSBL, ART, OEM, and CRASH, with no ordinary OpenWrt root filesystem partition seen. Logs show the stock boot image includes an initramfs; combined with the article's result of reading the FIT from the MTP device, it can be inferred that this path used an initramfs provided with the FIT.
- The stock boot process reads calibration data from ART to `/tmp/virtual_art.bin`. This proves ART is part of the calibration chain, but does not yet provide the mapping offsets for the BDF/caldata required by ath11k.

The firmware identifier in the article is `CKB01_11.B.003_293` (2023-08); local project analysis records `.251`. The article should be treated as a hardware experiment reference for the same model, without assuming its firmware details match the local image version identically.

### PCIe, MHI, and Wireless

- Linux 4.4.60 logs show the `20000000.pci` link coming up and a `0000:01:00.0` endpoint appearing under the root bridge, immediately followed by a warning that the MHI coherent pool was not reserved and MHI device enable logs. This evidence confirms the PCIe modem device actually enumerates, and also shows there is a memory pool warning during stock QSDK MHI initialization; the article does not provide the endpoint's PCI vendor/device ID, full MHI channel states, or evidence of a successful cellular connection.
- Boot logs show platform name `ap-hk09` and read Wi-Fi calibration from ART; subsequently, the QSDK WLAN driver creates 2.4/5 GHz VAPs, and NSS Wi-Fi offload initialization also appears in the logs. However, at the beginning of the article the author still marked switch, PHY, and MAC mapping as unconfirmed, so driver logs alone cannot be taken as proof that port mapping and OpenWrt ath11k calibration are ready.
- Cellular logs repeatedly show LTE attach fail. The article has no China Unicom SIM, n78 band query, or Chinese network registration results; it cannot serve as measured proof of n78/China Unicom compatibility.
- The article reports that failsafe reboots due to the watchdog after about three minutes. This behavior indicates that during on-device debugging, watchdog timeouts should be distinguished from kernel panics; serial logs and pstore are very valuable for the first bring-up.

## Status of the Two Forks

### `Softbank-Air-5-Openwrt`

Local `main` is at `b61f6650e37d814f96a27810e5a6d8611e782838` (2026-10-11) with a clean working tree. The README title is Qualcommax NSS Builder; the repository is about 912 KiB and is a CI/configuration/patch/overlay repository, without a directly editable full OpenWrt kernel and target tree.

The current workflow builds from the `ppe-nss` branch of `JuliusBairaktaris/openwrt-ppe-nss` and uses the `edma-nss` feed of `nss-packages`. `scripts/prepare-build.sh` updates feeds first, then applies `patches/tree/ppe-nss/*.patch`, then concatenates `.config` and overlays `devices/<group>/files*`. This provides a clear entry point for CKB01: define the board via a set of OpenWrt target patches, while the builder repository stores the patches, device build config, and runtime overlays.

The current builder lacks CKB01: the README's supported-devices table does not list `oppo_ckb01`; `devices/ipq807x-512m/config` only lists 6 512 MiB IPQ807x boards; and there are no CKB01 patches or dedicated overlays.

Existing releases target users who already have OpenWrt installed and output only `squashfs-sysupgrade.bin`, with no factory image. Therefore, the current default release cannot be used as an initial U-Boot USB boot image. Another easy-to-miss point is that the push path filter in `.github/workflows/build.yml` does not include `patches/**`: modifying only DTS patches will not automatically trigger the main build workflow; during development you must dispatch manually or add the patches path to the trigger conditions.

CI builds 6 device memory groups × 2 flavors (default/mesh) per run, totaling 12 matrix jobs. For the first CKB01 bring-up, using a dedicated workflow / single-device config saves time and avoids introducing mesh and NSS options into early boot troubleshooting. The existing `devices/common/config` enables NSS Wi-Fi offload and includes USB storage/UAS packages; this does not mean USB-root FIT, initramfs early module loading, or CKB01 wireless calibration support already exists.

### `uboot-qsdk12.5-build`

Local `main` is at `9ce315735ac88fd0a7c7697bc527a8616ed0a972` (2026-08-18), with clean working trees in both the outer repo and embedded U-Boot source tree. `build.sh` and `configs/ipq807x_oppo_ckb01_defconfig` already list OPPO CKB01; [`ipq807x-oppo_ckb01.dts`](../../../uboot-qsdk12.5-build/u-boot-2016/arch/arm/dts/ipq807x-oppo_ckb01.dts) identifies `qca,ipq807x-hk09` and machid `0x08010008`, and lists configuration aliases such as `config@ckb01`/`config@hk09`.

This DTS is a 2016 QSDK U-Boot board-level description focused on buttons, LEDs, the switch, and U-Boot configuration identification; it is not a Linux device tree and cannot replace the Air 5 Linux DTS for PCIe/MHI/ath11k. This repository is suitable for later research into CKB01's U-Boot recovery capabilities. The default command in the current source tree's `include/configs/ipq807x.h` is `bootipq`, and no `bootipq_usb` implementation was found in the source tree; therefore, it cannot be assumed that recompiling/replacing U-Boot will preserve the stock unit's existing USB boot behavior.

## Recommendations for Starting the Port in `Softbank-Air-5-Openwrt`

### Suitable First Steps

1. Create `patches/tree/ppe-nss/0001-qualcommax-add-oppo-ckb01.patch` in the builder fork targeting the OpenWrt tree it builds: add the CKB01 DTS/image profile, board compatible/config, Wi-Fi caldata extraction rules, MAC/port mapping, and per-device package selection. Use the stock FDT as the resource source; use the U-Boot DTS only as reference material for board aliases and GPIO candidates.
2. Start from a 512 MiB, HK09 OpenWrt device configuration. First produce a FIT/initramfs solely for this board, with the FIT configuration name matching U-Boot's actual selection behavior; `config@hk09` is a reasonable candidate, but must be confirmed via actual U-Boot serial selection logs.
3. For the first pass, establish a Wi-Fi baseline using the ordinary ath11k/firmware path, preserving CKB01's ART/MAC data without applying Haze or Deco calibration variants; NSS Wi-Fi offload can be enabled and compared after baseline Wi-Fi is stable.
4. For the modem, first include the MHI PCI, WWAN control, and MHI net/QRTR packages available in the current kernel, and verify the hardware PCI ID, MHI ports, QMI control, and `IP_HW0` data plane. The stock data plane is QMI/RMNET, so simply loading MBIM packages cannot be treated as port completion.
5. Build a standalone USB-bootable FIT/initramfs artifact and confirm U-Boot can reliably read it from the external USB flash drive whose priority has been verified. Only if planning to use the SDX55 MTP path is it necessary to constrain the FIT to the article's measured ~29 MB capacity; this is not a capacity limit for external USB flash drives. Next, confirm whether the external drive is visible, writable, and has sufficient capacity after Linux boots, and then decide on the persistent rootfs scheme.
6. Isolate the CKB01 build config from other 512 MiB devices, or build only this device in a dedicated bring-up workflow; add `patches/**` to the CI push path. Once it boots and basic functionality is verified, integrate it into the full release matrix and NSS optimizations.

### On-Hardware Logs to Collect Before Writing the Board DTS

- Record U-Boot `usb info`, `usb tree`, `usb storage`, `usb part`, and the actual FIT path loaded on the external USB flash drive; repeat cold boots to confirm device numbering and priority are stable, and record whether the other MTP device appears simultaneously.
- Record the readable FIT size and partition format of the external drive; evaluate FIT space against the article's ~29 MB MTP capacity only if using MTP boot.
- Capture from serial the PCIe link, endpoint `lspci -nn`/config-space IDs, GPIO58 PERST timing, MHI initialization, and channel bind status; do not misinterpret the article's MHI coherent-pool warning as "all of MHI does not work".
- Save raw ART data and `/proc/mtd`/SMEM mappings to determine calibration regions, BDF, MAC, and writable external flash regions; the article only proves stock reads ART and does not provide sufficient offsets for OpenWrt to copy directly.
- Collect per-port LAN/WAN connectivity, PHY IDs, switch ports, and MAC address sources; the article's author did not confirm this part either.
- Confirm the actual SoC SKU on the hardware; local stock material gives generic `IPQ807x/AP-HK09` and an `IPQ8074` software baseline, while the user identified it as IPQ8072A. HK09 and 512 MiB can be used to build the initial version, without hardcoding Silicon SKU or RF capabilities based on them.

## Recommended Porting Phases and Completion Criteria

| Phase | Work | Completion Criteria |
|---|---|---|
| 0. USB Boot Path | Record verified external USB flash drive priority, capacity, and FIT config match | Reliably load initramfs from external USB flash drive without modifying flash; if switching to the MTP path, verify its capacity limit separately. |
| 1. Base Board | DTS, UART/LED/buttons, RAM, Ethernet/PHY, ART reading | OpenWrt boots stably; serial login works; wired port mapping and MAC are reproducible. |
| 2. Wi-Fi | Air 5-specific calibration package/variant, ath11k baseline | Both bands register and transmit/receive stably; calibration data and MAC source confirmed. |
| 3. SDX55 | PCIe/MHI, QMI control, RMNET/IP_HW0 data plane | Modem reboot, SIM query, QMI session, routing, and disconnect recovery are all reproducible. |
| 4. China Unicom & n78 | Modem capability/NV, network registration, and traffic test | China Unicom SIM actually registers on the target NR band and passes data-plane testing; merely detecting the SIM does not count as complete. |
| 5. Full Release | USB persistent root, NSS/PPE performance config, upgrade/recovery strategy | FIT and rootfs boot reproducibly; major hardware features pass reboot/upgrade verification. |

**Conclusion: You can start the porting work from `Softbank-Air-5-Openwrt`, but it should first be treated as the OpenWrt patch and build orchestration layer. The first code deliverable should be a "single-board patch + minimal USB FIT/initramfs", not flashing the current sysupgrade release directly onto the device.**
