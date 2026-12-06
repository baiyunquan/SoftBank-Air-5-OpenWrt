# OPPO CKB01 Device Article: Source and Experiment Summary

> This document is a technical summary of the original article, not a verbatim copy.

## Original Article

- Title: OPPO CKB01
- Author site: 大破雑記帳
- Publication date: 2025-07-31
- Original article URL: https://memo205.hatenablog.jp/entry/2025/07/31/234645
- Locally captured HTML source: [OPPO_CKB01_ARTICLE_SOURCE.html](../OPPO_CKB01_ARTICLE_SOURCE.html)
- Local Markdown version: [OPPO_CKB01_ARTICLE_ORIGINAL.md](../OPPO_CKB01_ARTICLE_ORIGINAL.md)

## Hardware and Firmware Observations Recorded in the Article

### Bootloader and Storage

- The device uses U-Boot 2016.01. The boot command in the environment variables is `bootipq_usb`, and the help output also lists commands for booting from USB devices.
- The board ID is `0x08010008`, and U-Boot identifies it as IPQ807x/AP-HK09. `bdinfo` shows DRAM starting at `0x40000000` with a size of `0x20000000` (512 MiB).
- U-Boot USB enumeration lists a Qualcomm SDXPRAIRIE-MTP mass-storage gadget with USB ID `05c6:f000`. The author infers this is the MTP storage device on the SDX55 side and notes that it does not appear every time during manual enumeration.
- That storage device is about 29 MB and contains an approximately 28 MB `uimage-initramfs.itb` in a FAT16 partition. This describes the MTP path in the article; the article did not verify booting from an external USB flash drive.
- The SMEM partition table lists SBL1, MIBIB, QSEE, DEVCFG, RPM, CDT, APPSBLENV, APPSBL, ART, OEM, and CRASH, with no conventional Linux rootfs partition shown.

### Linux and Board Information

- The stock system runs Linux 4.4.60. Boot logs label the platform `ap-hk09`, which maps to the IPQ807x/HK09 board type.
- The firmware version in the article is `CKB01_11.B.003_293` (August 2023). The stock version in the local project materials is `.251`, so the article and the local image are not the same firmware build.
- The device has 512 MiB of RAM, and the article reports roughly 390 MiB of available memory when Linux is running.
- When entering the system via failsafe, the author observed the device rebooting via watchdog after roughly three minutes; serial logs should be saved during debugging to distinguish watchdog resets from kernel failures.

### PCIe and SDX55

- Linux logs show the `20000000.pci` PCIe controller establishing link, with one endpoint appearing under the root bridge.
- Subsequent logs include a warning that the MHI coherent pool is not reserved, as well as records of the MHI device being enabled. The article does not list the endpoint's PCI vendor/device ID, full MHI channel states, or a successful dial-up/data connection result.
- The article provides no reproducible QMI session or cellular data test, so it cannot be used to assert that the QMI/RMNET data plane is ready for OpenWrt adaptation.

### Wi-Fi, ART, and Wired Interfaces

- The stock boot process reads data from ART and generates `/tmp/virtual_art.bin` in the system. This indicates ART participates in the wireless calibration flow, though the article does not provide calibration offsets, BDF mappings, or MAC mappings directly usable by ath11k.
- Later logs show QSDK WLAN VAP and NSS Wi-Fi offload initialization. These prove the stock software starts wireless-related components, which does not mean the ath11k calibration and board parameters needed by OpenWrt are confirmed.
- The article marks switch, PHY, MAC, and LAN port mappings as unconfirmed, so port definitions still require on-device testing.

### SIM, Bands, and Network Registration

- The cellular logs in the article show repeated LTE attach failures.
- There are no China Unicom SIM test results, no n78 query results, and no proof that the modem actually registered on the China Unicom network.

## Reference Value for the Air 5 Port

1. The HK09 board type, board ID 8, and 512 MiB RAM corroborate the local stock FDT analysis and can be used to establish the initial board identity.
2. The article demonstrates an actual path where U-Boot reads a FIT image over USB, though the enumerated device is the SDX55 MTP gadget. External USB drive boot priority was separately tested on hardware, so the ~29 MB capacity of the MTP device in the article must not be treated as a limit for external USB drives.
3. The PCIe/MHI boot evidence is sufficient to justify continuing investigation of the SDX55, but not sufficient to prove that QMI/RMNET or China Unicom network connectivity is working.
4. ART is part of the wireless calibration chain; until Air 5's own ART/caldata layout is obtained, calibration configurations from Haze or Deco must not be copied verbatim.
5. The article neither confirms LAN/PHY mappings nor verifies n78; both items still need to be filled in using local materials and on-device testing.

## Other Analyses in This Project

- [Three-System and Device Tree Comparison](../../../SYSTEM_COMPARISON.md)
- [CKB01 Porting Repository Review](CKB01_PORTING_REVIEW.md)
