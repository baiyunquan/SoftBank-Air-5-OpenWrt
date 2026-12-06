# SoftBank Air 5 / OPPO CKB01 OpenWrt

[中文](README.md) · [日本語](README_JP.md) · [English](README_EN.md)

This repository maintains OpenWrt for the SoftBank Air Terminal 5 (OPPO CKB01), supporting serial-less whole-disk USB bring-up, dual-partition (`boot+root`) persistent USB rootfs boot, and USB-less RAM boot via SDX55's stock image builder (verified on hardware on 2026-12-06).

## GitHub Actions Builds

- Pinned source: merge commit `1176727b99d22dfca5ac3700c057e32948757673` combining OpenWrt main and the Qualcomm-NSS source tree.
- Linux 6.18.64 with the official OpenWrt GCC 15.3.0 external toolchain; reuses downloads, host tools, and ccache.
- Outputs & Release assets:
  - `openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb`: standalone initramfs FIT image.
  - `air5-ckb01-usb.img.gz`: persistent dual-partition (`AIR5BOOT` + `AIR5ROOT`, `boot+root`) USB disk image.
  - `air5-ckb01-usb-default.img.gz`: 256 MiB whole-disk FAT16 Superfloppy temporary RAM-boot USB image (no MBR/GPT partition table) for initial stock bring-up without UART/serial to configure SPI `hook_image` and install a diskless SDX55 backup.
- FIT, initramfs, USB image, and preflight check failures emit warnings while retaining raw ITB/IMG artifacts and build logs; genuine compile errors fail the workflow separately.

## Current Pre-Release Status

- LAN1 is DHCP WAN; LAN2 and dual-band Wi-Fi serve LAN at management IP `192.168.5.1`.
- Stock ART calibration extraction, standard `ath11k` dual-band AP, and front-panel LED control.
- CKB01-specific 14-slot MHI ring layout, GICv2m MSI routing, QMI/QRTR control, and modem management network (`169.254.10.1/24 <-> 169.254.10.2`) verified on hardware.
- Automatic PCIe DIAG routing, read-only EFS access, isolated OEM command/file proxy (`ckb01-oem`), reversible ADB (`ckb01-adb`), and `uboot-envtools` preconfigured for `0:appsblenv`.
- SDX55 includes China carrier CU profiles (China Unicom / Mobile / Telecom).

## Known Limitations

- Baseband SP personalization lock prevents Chinese carrier SIM registration; SoftBank SIM cards are detected and readable, though network registration has not been verified outside Japan without roaming.
- Band restrictions remain independent of SIM lock state.

## Usage

- **Serial-less initial bring-up, enabling `boot+root`, and SDX55 diskless backup**: download `air5-ckb01-usb-default.img.gz` from Releases and follow [Temporary USB Bring-Up, SPI `boot+root` Setup, and SDX55 Diskless Backup](docs/en/persistence.md) to flash it with `dd` to the whole USB drive (`/dev/sdX`), boot into OpenWrt RAM root, set `hook_image` in `0:appsblenv` for `air5-ckb01-usb.img.gz`, and install the FIT into SDX55 via `/root/backup-itb/install.sh`.
- **Serial UART workflow**: see [USB Bring-Up via Serial](docs/en/USB_BringUp.md) and [Serial Entry Helper](docs/en/SERIAL_BOOT.md).

## Documentation

Documentation is organized into three mirrored directories: [中文 (`docs/cn/`)](docs/cn/) · [日本語 (`docs/jp/`)](docs/jp/) · [English (`docs/en/`)](docs/en/)

- Temporary USB Bring-Up, SPI `boot+root` & SDX55 Persistence: [中文](docs/cn/persistence.md) · [日本語](docs/jp/persistence.md) · [English](docs/en/persistence.md)
- SDX55 NAND Dual-LUN Persistent OpenWrt (Route A): [中文](docs/cn/persistence_op_in_sdx55.md) · [日本語](docs/jp/persistence_op_in_sdx55.md) · [English](docs/en/persistence_op_in_sdx55.md)
- Dual-Partition USB Bring-Up & Image Format: [中文](docs/cn/CKB01_USB_BRINGUP.md) · [日本語](docs/jp/CKB01_USB_BRINGUP.md) · [English](docs/en/CKB01_USB_BRINGUP.md)
- Serial U-Boot Bring-Up: [中文](docs/cn/USB_BringUp.md) · [日本語](docs/jp/USB_BringUp.md) · [English](docs/en/USB_BringUp.md)
- Serial Boot Entry Helper: [中文](docs/cn/SERIAL_BOOT.md) · [日本語](docs/jp/SERIAL_BOOT.md) · [English](docs/en/SERIAL_BOOT.md)
- Whole-Disk FAT16 Default Image: [中文](docs/cn/CKB01_USB_DEFAULT_IMAGE.md) · [日本語](docs/jp/CKB01_USB_DEFAULT_IMAGE.md) · [English](docs/en/CKB01_USB_DEFAULT_IMAGE.md)
- Wi-Fi & ART: [中文](docs/cn/CKB01_WIFI_PORTING.md) · [日本語](docs/jp/CKB01_WIFI_PORTING.md) · [English](docs/en/CKB01_WIFI_PORTING.md)
- SDX55 Porting: [中文](docs/cn/CKB01_SDX55_PORTING.md) · [日本語](docs/jp/CKB01_SDX55_PORTING.md) · [English](docs/en/CKB01_SDX55_PORTING.md)
- SDX55 Watchdog & USB Boot Guard Notes: [中文](docs/cn/sdx55-boot-guard/README.md) · [日本語](docs/jp/sdx55-boot-guard/README.md) · [English](docs/en/sdx55-boot-guard/README.md)
- MHI Layout & MSI: [中文](docs/cn/CKB01_MHI_MAINLINE.md) · [日本語](docs/jp/CKB01_MHI_MAINLINE.md) · [English](docs/en/CKB01_MHI_MAINLINE.md)
- PCIe DIAG & EFS: [中文](docs/cn/CKB01_DIAG_EFS.md) · [日本語](docs/jp/CKB01_DIAG_EFS.md) · [English](docs/en/CKB01_DIAG_EFS.md)
- OEM / ADB Management: [中文](docs/cn/CKB01_OEM_MANAGEMENT.md) · [日本語](docs/jp/CKB01_OEM_MANAGEMENT.md) · [English](docs/en/CKB01_OEM_MANAGEMENT.md)
- LED Policy: [中文](docs/cn/CKB01_LEDS.md) · [日本語](docs/jp/CKB01_LEDS.md) · [English](docs/en/CKB01_LEDS.md)
- Build Architecture & Customization: [Architecture](docs/en/ARCHITECTURE.md) · [Customize](docs/en/CUSTOMIZE.md) · [Upstream Sync](docs/en/CKB01_UPSTREAM_SYNC.md)

## Credits & Sources

Build framework adapted from [Qualcommax_NSS_Builder](https://github.com/JuliusBairaktaris/Qualcommax_NSS_Builder) using [OpenWrt](https://github.com/openwrt/openwrt) and [openwrt-ppe-nss](https://github.com/JuliusBairaktaris/openwrt-ppe-nss) sources.

Thanks to the author of [Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) for documenting and testing SDX55's stock image builder, USB-less boot, and configuration persistence. This repository provides automated packaging, SPI `ubootenv` integration, and trilingual guides based on hardware verification.
