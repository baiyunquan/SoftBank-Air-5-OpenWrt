# CKB01 Default USB Boot Image v2

`Package CKB01 default-boot USB` is a standalone packaging workflow. It reuses an already successfully compiled FIT without downloading OpenWrt sources, installing a compiler toolchain, or running firmware compilation.

## Download and Usage

Download the `ckb01-usb-default-v2-<commit>` artifact from this packaging workflow and extract it.

- Image file: `air5-ckb01-usb-default-v2.img`.
- Size: 256 MiB (268435456 bytes).
- Write target: the **whole USB drive**; the image starts directly with FAT16 at LBA 0 without creating a partition table first.
- Filesystem: 512-byte sectors, 4096-byte clusters, two FATs, 0 hidden sectors.
- Root directory contains only `uImage-initramfs.itb`, byte-for-byte identical to the successfully compiled FIT.
- `sha256sums`, `usb-image-report.json`, and `source-provenance.json` record checksums and provenance.

The current system remains an initramfs RAM root; settings do not persist across reboots. LAN1 is DHCP WAN, and LAN2 has management address `192.168.5.1`. Wireless inherits `Air5-2G` / `Air5-5G` with passphrase `Air5-OpenWrt` from the source firmware, reads the unit's ART on boot, and preserves wired management if calibration fails. Port mapping, wireless, and on-device booting all remain pending hardware acceptance.

## Exact Match to the Default U-Boot Path

Based on the SPI backup in [oldcat618/ckb01 pinned commit](https://github.com/oldcat618/ckb01/tree/f989e6f5752d856c805081a1d2f6610a79372a9a), the U-Boot command table, loading branches, and FAT partition parsing have been verified. That backup has a valid environment CRC and version `U-Boot 2016.01 (Mar 06 2021 - 18:24:41 +0800)`.

```text
bootcmd=bootipq_usb
bootargs=console=ttyMSM0,115200n8
bootdelay=2
```

The normal loading path is:

```text
usb start
fatload usb 0:0 0x44000000 uImage-initramfs.itb
bootm 0x44000000
```

In that binary, `0:0` explicitly selects the whole disk of USB device 0 and probes FAT starting at LBA 0. This version therefore removes the MBR and the LBA 2048 partition-1 offset. The USB drive must enumerate as USB device 0 accessed by this path.

The image supplies boot files without modifying the unit's saved `bootargs`, `bootcmd`, or `hook_image`, and without writing to SPI. It contains no U-Boot, third-party ART, `uEnv.txt`, or `boot.scr`. The kernel, device tree, wireless packages, and calibration helper are all inherited unchanged from the source FIT.

That backup differs from later U-Boot builds that include `hook_image`. The user's own unit version has not yet been dumped; v2 is built for the default `0:0` path analyzed above, and a packaging success must not be reported as a confirmed on-device boot success. The earlier MBR edition targets partition 1 access and cannot be mixed with this version.

## Pinned Reused Build Output

| Item | Pinned Value |
|---|---|
| Build run | [38924263239](https://github.com/baiyunquan/Softbank-Air-5-Openwrt/actions/runs/38924263239) |
| Build commit | `6e6cd66997956dd5ff10e66e2c01221a93f6106c` |
| Artifact ID | `12061105888` |
| Artifact name | `ckb01-usb-initramfs-6e6cd66997956dd5ff10e66e2c01221a93f6106c` |
| FIT SHA256 | `7279e8676979c2d075eabef01d89bfe7940716d7b75cbf6ccd7b90334d701f49` |
| Embedded initramfs SHA256 | `3b36bc2ec0997a42271f0c65e4714a2a05c86cb7642a701edd86c2239cf129d9` |

The workflow verifies that the source run succeeded, the commit matches, the artifact has not expired, and the artifact's owning run and digest match. If the artifact has expired, it fails directly rather than falling back to recompilation.

During packaging, it also extracts the original zstd initramfs from the existing FIT, confirms its identity against the known digest, and reuses the existing read-only checks from `ckb01-fit.py`: FIT hash, ARM64 memory ranges, CKB01 DTS, wireless modules, firmware, BDF, calibration helper, and AP configuration. It does not regenerate or edit the FIT.

After generating the FAT image, it runs `fsck.fat -n` to verify the BPB at LBA 0, zero hidden sectors, absence of MBR entries, FAT16 cluster count, and root-directory filename, then reads the FIT back from FAT for a byte-for-byte comparison.

## Workflow Triggers

Triggered on pushes to this workflow, packaging script, or this document on the `ckb01-usb-default-packaging` branch. `workflow_dispatch` is also provided; whether the manual trigger button is shown depends on whether the workflow exists on GitHub's default branch.

This branch is not in the compilation trigger branches of the original `Build CKB01 USB initramfs` workflow; pushes here run packaging only.
