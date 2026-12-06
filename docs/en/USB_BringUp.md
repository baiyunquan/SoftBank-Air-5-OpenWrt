# New Air 5 Unit: Entering U-Boot over Serial and Enabling USB Boot

Target hardware: **SoftBank Air 5 / OPPO CKB01 (IPQ8072A + SDX55)**. This guide follows the current `master` USB IMG packaging layout and aims to boot an external USB drive flashed with this project's image on a fresh unit that does not yet have USB boot configured.

Overall path: **Intercept U-Boot over serial → inspect external USB drive → temporarily set `hook_image` for a test boot → verify OpenWrt → save `hook_image` → cold-boot to verify automatic boot**.

## 1. Applicable U-Boot and Image

The verified on-device bootloader is:

```text
U-Boot 2016.01 (Oct 26 2021 - 17:26:18 +0800)
```

In this U-Boot version, `bootipq_usb` has two stages:

| Stage | Load command confirmed from unit binary | Role |
| --- | --- | --- |
| External drive first | `fatload usb 0 0x44000000 ${hook_image}` | Reads partition 1 of USB device 0 under this unit's partition parsing rules |
| Internal fallback drive | `fatload usb 0:0 0x44000000 uImage-initramfs.itb` | After module initialization, reads the whole-disk FAT boot image exported by SDX55 |

Both paths execute `bootm 0x44000000` after loading. Board initialization also sets `bootcmd=bootipq_usb`, so this procedure uses its existing `hook_image` hook.

The **2021-03-06 U-Boot** in the public backup only confirms the fixed `usb 0:0` path and lacks the hook mechanism described above. For a new unit, inspect the version and environment first; other versions must not blindly apply the persistence steps in this document. There is also no verified automatic loading mechanism for `uEnv.txt`, `boot.scr`, or `extlinux.conf`.

### What the Flashed USB Drive Should Look Like

Download the complete artifact from a successful **Build Air 5 OpenWrt** run and extract `air5-ckb01-usb.img`, or decompress `air5-ckb01-usb.img.gz` first. The IMG must be written to the USB drive as a **whole-disk image**, preserving the partitions and filesystems contained in the image.

| Location | Filesystem / Label | Contents |
| --- | --- | --- |
| MBR partition table | Partition 1 starts at LBA 2048 | Used by this unit's external-first path |
| Partition 1 | FAT16, `AIR5BOOT`, 256 MiB | Root directory `/uimage-initramfs.itb` |
| Partition 2 | ext4, `AIR5ROOT`, initial 1024 MiB | Writable OpenWrt root filesystem from the same build |

A complete dual-partition IMG is **1281 MiB**. If an artifact is reported as RAM-only / recovery, it is only about 257 MiB with no partition 2, and configuration persistence cannot be expected. Treat that run's `usb-image-report.json`, `source-versions.txt`, `config.buildinfo`, and checksum files as authoritative; a currently running Actions workflow does not yet represent an available image.

Verify in your computer's file manager that `uimage-initramfs.itb` exists in the root directory of partition 1. Historical records use `uImage-initramfs.itb`; **FAT filenames are case-insensitive**, so both refer to the same file. This guide consistently uses the artifact's lowercase name.

The new FIT and `AIR5ROOT` must come from the same build. When updating an existing persistent-root USB drive, replacing only the ITB can leave an incompatible root filesystem and kernel modules behind; see [CKB01_USB_BRINGUP.md](CKB01_USB_BRINGUP.md) for full disk-rewriting instructions.

## 2. Open Serial Console and Intercept U-Boot

Prerequisite: the board's serial pins are properly connected and the host PC recognizes the USB-to-TTL adapter. This document does not specify unverified board pinouts or voltage levels.

Serial parameters: **115200 baud, 8 data bits, no parity, 1 stop bit (8N1), software and hardware flow control disabled**. Close any other terminal or background collector occupying the same serial port.

On a Linux PC, check the port first and then open a terminal (replace the example device name with your actual serial port):

```sh
ls -l /dev/serial/by-id/
picocom -b 115200 --flow n --parity n --databits 8 --stopbits 1 /dev/ttyUSB0
```

In a Windows serial terminal, configure the same parameters and select the actual COM port. Enabling serial log capture is recommended so the original environment and boot sequence are preserved.

Order of operations:

1. Power off the Air 5, insert the flashed USB drive, and open the serial terminal on your PC first.
2. Power on the Air 5 while repeatedly sending **`@@@@`** (four consecutive ASCII `@` characters, without pressing Enter after the four characters).
3. As soon as the interactive prompt **`IPQ807x#`** appears, stop sending `@` immediately. Seeing only the U-Boot version banner does not mean you have entered the command prompt.
4. If leftover characters cause the first line to report an unknown command, clear the current input line and then enter commands one by one starting with `version` in the next section.

Once in U-Boot, press Enter to execute each command in this guide; do not include the `IPQ807x#` prompt when copying commands.

### If Already in Linux / Failsafe

If you already see `Starting kernel`, Linux, or the stock login prompt, the current boot has passed the U-Boot interception window. Keep the terminal open, fully power off for about 10 seconds, power back on, and send `@@@@` again.

Pressing `f` followed by Enter when the prompt below appears enters **Linux failsafe**:

```text
Press the [f] key and hit [enter] to enter failsafe mode
```

A root shell such as `root@(none):/#` is different from `IPQ807x#`. `f` cannot return from Linux to U-Boot, and `setenv` / `saveenv` must be executed at the U-Boot command line. After entering failsafe you can save logs, then intercept again using the power-off procedure above.

## 3. Save Environment Records and Verify the External Drive

Run the following commands in **U-Boot**:

```text
version
printenv
usb start
usb storage
fatls usb 0:1 /
```

Save `version` and the full `printenv` output to your PC, especially recording `bootcmd`, `bootargs`, and the original value (or "not defined" state) of `hook_image`. This is a text record of the environment, not a full SPI flash backup.

Before configuration, the unit originally reported:

```text
bootcmd=bootipq_usb
bootargs=console=ttyMSM0,115200n8 loglevel=0
## Error: "hook_image" not defined
```

Inspect `usb storage`: on the verified unit, device 0 is the large-capacity external USB drive, and device 1 is the ~29 MiB `Linux File-Stor Gadget`. Use your unit's actual output for brand, capacity, and device numbers. `fatls usb 0:1 /` must list `uimage-initramfs.itb` from the new image.

If the numbering differs, you may use read-only commands such as `fatls usb 1:1 /` to inspect other drives, but this vendor hook path strictly uses **device 0** rather than automatically scanning all USB storage devices. Confirm through a full cold boot, checking the external drive connection, and removing other USB devices that device 0 maps to the intended drive before saving boot settings.

`usb 0:1` denotes partition 1 of device 0, whereas `usb 0:0` denotes whole-disk filesystem access; the latter is not a "USB partition 0" storing U-Boot.

## 4. Perform a Temporary USB Boot First

After confirming the drive and file in the previous section, run in **U-Boot**:

```text
setenv hook_image uimage-initramfs.itb
setenv bootargs 'console=ttyMSM0,115200n8 loglevel=7'
printenv bootcmd bootargs hook_image
bootipq_usb
```

This section modifies only the environment in RAM and **does not run `saveenv` yet**. Raising the log level helps observe the first boot.

Using vendor `bootipq_usb` preserves the board-level initialization it executes before `bootm`. Although historical direct `fatload` + `bootm` loads have entered Linux, they must not be assumed equivalent to the full vendor path.

After booting, wait at least until network services finish initializing before pressing Enter to obtain a root shell. Initial ART/wireless initialization may be slow; do not immediately power-cycle repeatedly just because Wi-Fi is not up yet.

## 5. Confirm the New System and USB Persistent Root Booted

Run the following commands in the **OpenWrt root shell**:

```sh
uname -r
cat /etc/openwrt_release
ubus call system board
tr '\000' '\n' < /sys/firmware/devicetree/base/compatible
cat /proc/mounts
cat /tmp/ckb01-usb-root
df -h / /boot
ip -br addr
```

Verify that:

- `model` is `OPPO CKB01 (SoftBank Air 5)`, and `compatible` contains `oppo,ckb01`.
- The kernel and source identity match this build's artifacts. Current `master` sources target Linux **6.18.64**; historical successful boot logs show 6.18.55—do not use the old version number as an acceptance criterion for new artifacts. The stock IPQ system is 4.4.60.
- On a normal boot of the complete IMG, `/` comes from partition 2 of the USB drive as `ext4`, and `/boot` comes from partition 1 of the same drive as read-only `vfat`. The device name may be `sda` or another `sd*`; do not determine the boot source by device name alone.
- `/tmp/ckb01-usb-root` records the actual root and boot devices. The root partition attempts expansion on first boot; check the logs and `df` to confirm completion.

If the serial console shows `ckb01-init: starting RAM recovery; changes will not persist`, or `/` is `tmpfs`, the system has entered RAM recovery fallback. Being able to log in does not mean `AIR5ROOT` is active; check partition labels, mount errors, and whether FIT and rootfs match.

Connect an Ethernet cable to **LAN2** on the unit and set the PC to DHCP; it will normally receive `192.168.5.100–249`, with the management UI at `http://192.168.5.1/`. **LAN1** on the unit is DHCP WAN. The dual-band APs are `Air5-2G` / `Air5-5G` with initial passphrase `Air5-OpenWrt`, initialized after the unit's ART calibration passes.

To set the initial root password, run `passwd` over serial. Configuration changes persist across reboots only when made inside a confirmed ext4 persistent root. After the full system boots, observe for at least 3 minutes to confirm there is no ~2-minute reset loop as seen in earlier issues; boot success, cellular registration, and dialing success must be verified separately.

## 6. Save `hook_image` for Automatic USB Boot Going Forward

After completing the test boot and checks in the previous section, keep the USB drive inserted, fully power off for about 10 seconds, then open the serial console, power on, and send `@@@@` to enter U-Boot.

Because `saveenv` saves the entire current environment, in this section **modify only `hook_image`** after a cold boot so the stock `bootargs` retains its original value:

```text
printenv bootcmd bootargs hook_image
setenv hook_image uimage-initramfs.itb
saveenv
printenv bootcmd bootargs hook_image
bootipq_usb
```

Confirm `saveenv` reports no erase, CRC, or write errors, and reads back:

```text
bootcmd=bootipq_usb
hook_image=uimage-initramfs.itb
```

This step writes to **IPQ's `APPSBLENV` environment partition** and does not replace the U-Boot binary, ART, or SDX55's internal FIT. You do not need to add `uEnv.txt` or write the IMG to internal flash.

Finally, fully power off for about 10 seconds, power back on with the USB drive inserted, and **this time do not send `@@@@`**. Verify that it automatically boots the same OpenWrt system, and re-check the kernel identity and ext4 `/` mount. Also confirm after this boot that newly created configuration changes were preserved.

## 7. Troubleshooting and Rollback

| Symptom | What to check |
| --- | --- |
| Garbled serial output / output only, no input | Check actual serial port, 115200 8N1, flow control disabled, TX/RX wiring, and whether another program holds the port |
| `No boot file defined` | `hook_image` is undefined so the filename macro expands to empty; check `printenv` |
| `Invalid partition 1` | Partition 1 lookup failed; check whether an old whole-disk FAT image was used by mistake, whether an MBR exists, and whether the device number is right—do not look for a "U-Boot partition 0" |
| `fatls` cannot find the ITB | Check the external drive device number, partition, and whether the file is in the root directory; the IMG must be written as a raw whole-disk image, not copied as a regular file |
| Temporary boot succeeds, next boot returns to stock | Check whether `saveenv` succeeded and read back `hook_image` after a cold boot; `setenv` alone does not survive power loss |
| Enters stock CLI / `Mode Switch` retries endlessly | Use `uname -r` to confirm what booted and save a complete power-on log; these application messages do not mean the unit is stuck in U-Boot |
| Stuck in early init / enters RAM recovery | Check `ckb01-init:` logs, `AIR5ROOT` label, and rootfs; use a complete dual-partition IMG from the same build |
| Resets ~2 minutes after boot | Capture a full serial log, check the SDX55 management link and TCP 19888 heartbeat; collect data with `ckb01-diag`—PCIe enumeration alone does not prove communication succeeded |

**Temporary return to stock:** Power off, unplug the external USB drive, and fully power on again to use the internal stock boot path. This does not require reflashing internal firmware.

**Undo this persistent setting:** If `hook_image` was originally undefined, enter U-Boot and run:

```text
setenv hook_image
saveenv
```

If it originally had another value, restore that value from the record saved in Section 3 and run `saveenv`. Although a fallback path exists when external loading or `bootm` returns an error, a crash after Linux takes over is not guaranteed to fall back to stock automatically; unplugging the drive and power-cycling is still required.

## 8. Evidence and Further Reading

- [USB image and persistent root notes](CKB01_USB_BRINGUP.md), [USB packaging script](../../scripts/ckb01-usb-image.py), [early root-switch patch](../../patches/tree/ckb01/0005-generic-initramfs-pivot-sda2.patch).
- [MHI configuration and limits](CKB01_MHI_MAINLINE.md), [OEM / ADB management](CKB01_OEM_MANAGEMENT.md), [DIAG / EFS](CKB01_DIAG_EFS.md).
- Raw evidence in the companion research workspace (not distributed with this build repository): `research/UNIT_UBOOT_USB_BOOT_ANALYSIS.md`, `research/unit-uboot-20211026/critical-path-annotated.txt`, `research/USB_BOOT_SESSION_20261019.md`, `serial_logs/openwrt-boot-20261019-212727.*`. These document the unit's binary control flow and the on-device boot into CKB01 OpenWrt via `hook_image` / `bootipq_usb`.

These records verify the on-device boot mechanism described above; they do not substitute for on-device acceptance testing of other U-Boot versions or newly built IMGs.
