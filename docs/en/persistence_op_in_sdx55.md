# Persistent OpenWrt on SDX55 NAND (Route A: Dual-LUN Virtual USB Disk)

[中文](../cn/persistence_op_in_sdx55.md) · [日本語](../jp/persistence_op_in_sdx55.md) · [Back to README](../../README_EN.md)

Verified on hardware on 2026-12-06: without modifying OpenWrt's initramfs boot logic or touching protected SDX55 partitions (`mtd0`–`mtd25`), SDX55 exports a **Dual-LUN USB Mass Storage gadget** so a diskless cold boot automatically mounts a writable `ext4` (`AIR5ROOT`) root filesystem stored inside SDX55 `/data`. Installed packages, UCI settings, and files persist across cold reboots while **external dual-partition USB drives keep strict boot priority**.

> For serial-less temporary RAM USB boot, SPI `hook_image` configuration, and stock FIT replacement alone, see [Temporary USB Bring-Up, SPI `boot+root` Setup, and SDX55 Diskless Backup](persistence.md).

---

## 1. Architecture: How Unmodified OpenWrt Gets NAND Persistence + External USB Priority

1. **U-Boot Stage 2 requires whole-disk FAT (`usb 0:0`)**:
   - On the unit's `2021-10-26` U-Boot, `bootipq_usb` runs Stage 1 first (`fatload usb 0 0x44000000 ${hook_image}` on an external MBR partition 1). Only if Stage 1 finds no external boot image does U-Boot enter Stage 2, assert SDX55 `gpio104=1`, and execute `fatload usb 0:0 0x44000000 uImage-initramfs.itb`.
   - Because `:0` reads FAT directly at LBA 0 (no MBR), `/usr/lib/oppo/ipqimage.bin` cannot be turned into an MBR dual-partition disk itself.
2. **Dual-LUN separation eliminates the format conflict**:
   - SDX55 `configfs` `mass_storage.0` supports a second LUN (`lun.1`):
     - **`lun.0` (`ro=1`)**: stays mapped to `/oatptmp/ipqimage.bin` (Superfloppy FAT32) so U-Boot Stage 2 loads the OpenWrt FIT via `usb 0:0`.
     - **`lun.1` (`ro=0`)**: exposes `/data/air5-openwrt/air5-rw.img` (MBR with a 1 MiB unformatted spacer as partition 1 + ~108 MiB journal-less ext4 `LABEL=AIR5ROOT` as partition 2) for OpenWrt's 30 s `/init` scan and `switch_root`.
   - **Partition 1 has NO FAT filesystem and NO `AIR5BOOT` label**, preventing U-Boot from booting the wrong LUN and preventing `ckb01-boot` from mounting a dummy partition at `/boot`, while matching `/init`'s `partition == 2` + `LABEL=AIR5ROOT` rule.
3. **`gpio104=1` latching prevents `multiple AIR5ROOT` collisions and keeps the disk attached**:
   - OpenWrt `/init` (`0005-generic-initramfs-pivot-sda2.patch`) falls back to RAM recovery (`multiple AIR5ROOT partitions; using RAM recovery`) if two `AIR5ROOT` partitions appear at once.
   - When you boot with an **external `boot+root` USB drive plugged in**, U-Boot Stage 1 boots straight into Linux and **never asserts SDX55 `gpio104=1`**. Our updated `usb_mode_switch.sh` resets `stage2_latch=0` on every SDX55 cold boot and refuses to attach `lun.1` unless `gpio104=1` was seen—keeping the external drive's `AIR5ROOT` unique.
   - When **no external USB drive is present**, U-Boot Stage 2 asserts `gpio104=1`, SDX55 latches `stage2_latch=1`, exports `lun.0` + `lun.1` under `F000 + gpio92=1`, and keeps `F000 + gpio92=1` latched even after OpenWrt starts and `gpio104` drops back to `0`.
   - **Zero `mtd25 usb_qti` wear**: `usb_func_switch` calls `/sbin/usb_composition F000 n n y y` (3rd argument `n`), switching configfs in RAM without invoking `flash_erase` / `nandwrite` on `mtd25`.

---

## 2. SDX55 NAND Safety Boundaries & Storage Layout

Based on partition authentication verification:

- **`mtd0`–`mtd25`** (`sbl`, `mibib`, `efs2`, `tz`, `abl`, `boot`, `modem`, `factory`, etc.) remain **100% untouched**.
- Persistent storage lives exclusively under `mtd26` (`system`) -> **`ubi0:usrfs` (`/data`, ~146 MiB usable UBIFS, writable, no `dm-verity` or signature enforcement)**:

```text
/data/air5-openwrt/
├── air5-rw.img          # Default 110 MiB (1 MiB unformatted spacer + 108 MiB journal-less ext4 AIR5ROOT)
├── mode.conf            # Runtime mode selector (dual_lun / single_lun_timed / ram_only / debug)
└── backup-oem/          # Stock usb_func_switch & usb_mode_switch.sh originals
```

- **Capacity & flash-wear budget**:
  - Uncompressed OpenWrt rootfs (`latest/`) is ~53 MiB. Inside a `110 MiB` image (partition 2 usable size ~`102.5 MiB`), OpenWrt `/` sees **`~46 MiB` net free** (`53.3M` used / `46.0M` available), while `/data` retains **`~35+ MiB` worst-case UBIFS GC headroom** (and ~`107 MiB` free initially thanks to UBIFS compression).
  - ext4 journaling is disabled (`-O ^has_journal`) to minimize double write amplification (`ext4-in-UBIFS`).
- **Only two control scripts are updated under `/` on SDX55**:
  - `/usr/bin/usb_func_switch`
  - `/usr/lib/oppo/usb_mode_switch.sh`

---

## 3. Prerequisites

1. **FIT and `rootfs.tar.gz` must match the exact same build**:
   - OpenWrt `/init` requires matching `/etc/openwrt_release`, `/sbin/init`, and `/lib/modules/$(uname -r)`.
   - First install the matching `uImage-initramfs.itb` into SDX55 `/usr/lib/oppo/ipqimage.bin` via `/root/backup-itb/install.sh` (see [persistence.md](persistence.md)).
2. **Check SDX55 `/data` free space (`≥ 115 MiB` recommended before deployment)**:
   - Run `ckb01-oem exec 'df -m /data /tmp'` from OpenWrt.
   - If a 29 MiB duplicate stock `ipqimage.bin` backup resides in `/data/`, **verify identical copies are already saved on your PC and USB drive first**, then remove only the duplicate copy on `/data/`.
3. **Host packaging tools**: `python3`, `tar`, `fakeroot`, `e2fsprogs` (`mke2fs`, `e2fsck`, `debugfs`, `dumpe2fs`), `sfdisk`.

---

## 4. Build & Deployment Steps

### Option A (Recommended): One-Click Upgrade Inside a Booted `boot+root` USB System

Standard `boot+root` images (`air5-ckb01-usb.img.gz`) already bundle the matching `/boot/uimage-initramfs.itb` and `/` rootfs, and `ckb01-oem-tools` provides **`/usr/sbin/ckb01-sdx55-upgrade`** (also installed at **`/root/backup-itb/upgrade-sdx55.sh`**):

1. Boot from the new `boot+root` USB drive and log in (`ssh root@192.168.5.1`).
2. Run a single command (automatically reads `/boot/uimage-initramfs.itb`, packs `/` into a 110 MiB journal-less `AIR5ROOT` disk image, updates SDX55 `ipqimage.bin`, and deploys `/data/air5-openwrt/` + SDX55 USB mode scripts):

```sh
ckb01-sdx55-upgrade
# Or verify packaging locally without writing to SDX55:
# ckb01-sdx55-upgrade --dry-run
```

> On an older `boot+root` USB image that does not yet include this command, simply copy [`packages/ckb01-oem-tools/files/upgrade-sdx55.sh`](../../packages/ckb01-oem-tools/files/upgrade-sdx55.sh) to the router and run it—the SDX55 payload scripts are embedded inside so it works standalone.

3. After `UPGRADE_VERIFIED_NO_REBOOT`, **power off, unplug the USB stick, and power back on** to boot the updated persistent NAND system.

### Option B: Build and Verify `air5-rw.img` Offline on a Host PC

Use [scripts/ckb01-sdx55-rw-image.py](../../scripts/ckb01-sdx55-rw-image.py), which unpacks the rootfs tarball and creates the ext4 filesystem inside a **single `fakeroot` session** so `/usr/share/acl.d/wpad_acl.json` keeps `uid/gid 0:0` (non-root ACLs break `ubusd` and Wi-Fi `wpad`):

```sh
python3 scripts/ckb01-sdx55-rw-image.py \
  /path/to/openwrt-qualcommax-ipq807x-oppo_ckb01-targz-rootfs.tar.gz \
  --output ./sdx55-rw-out \
  --total-mib 110
```

This generates `air5-rw.img`, compressed `air5-rw.img.gz` (~19 MiB), and `sdx55-rw-image-report.json` (containing `image_sha256`), and validates `sfdisk --verify`, `e2fsck -f -n`, `LABEL=AIR5ROOT`, `^has_journal`, and `0:0` ACL ownership.

### Step 2: Upload to OpenWrt and Deploy onto SDX55

Companion scripts and stock backups are stored in [`docs/sdx55-nand-persistence/`](../sdx55-nand-persistence/):

1. Copy the compressed image and companion directory to OpenWrt `/tmp/sdx55-nand/`:

```sh
ssh root@192.168.5.1 'mkdir -p /tmp/sdx55-nand'
scp ./sdx55-rw-out/air5-rw.img.gz docs/sdx55-nand-persistence/* root@192.168.5.1:/tmp/sdx55-nand/
```

2. Run the deployment script on OpenWrt (pass `image_sha256` from `sdx55-rw-image-report.json`):

```sh
chmod +x /tmp/sdx55-nand/deploy-from-openwrt.sh
/tmp/sdx55-nand/deploy-from-openwrt.sh \
  /tmp/sdx55-nand/air5-rw.img.gz \
  /tmp/sdx55-nand \
  <image_sha256>
```

Successful installation prints `SDX55_NAND_PERSISTENCE_INSTALLED` and remounts SDX55's UBIFS root `ro`.

### Step 3: Verify Both Cold-Boot Paths

1. **Diskless cold boot & persistence check**:
   - Unplug any external USB drive, **power-cycle** the router, wait ~1 minute for LAN2/Wi-Fi, then verify on `192.168.5.1`:
     ```sh
     awk '$2 == "/"' /proc/mounts   # Expect: /dev/sd*2 / ext4 rw,noatime 0 0
     df -h /                        # Expect: Size ~102.5M, Available ~46M
     ubus list | grep hostapd       # Verify AP interfaces are up
     ```
   - Create a test file, run `sync && reboot`, and confirm it survives across the reboot.
2. **External USB priority fallback check**:
   - Insert your dual-partition `air5-ckb01-usb.img` USB drive and power-cycle; verify `/tmp/ckb01-usb-root` and `/sys/class/block/sd*` show only the external USB drive mounted with no `multiple AIR5ROOT` collision.

---

## 5. Runtime Mode Control (`mode.conf`) & Recovery

Switch behavior via `ckb01-oem exec` by editing `/data/air5-openwrt/mode.conf` (without remounting SDX55 `/`):

| `MODE` value | Behavior | When to use |
| :--- | :--- | :--- |
| `dual_lun` (default) | On `gpio104=1`, exports `lun.0` (`ipqimage.bin`, `ro=1`) + `lun.1` (`air5-rw.img`, `ro=0`) and stays on `F000 + gpio92=1` | Hardware-verified default |
| `single_lun_timed` | Exports `lun.0=ipqimage.bin` during U-Boot, then swaps `lun.0` to `air5-rw.img` after `SWITCH_DELAY_SEC=12` | Contingency mode if a U-Boot variant rejects multi-LUN |
| `ram_only` | Exports only `lun.0=ipqimage.bin` | Boot into RAM recovery to inspect/rebuild `air5-rw.img` |
| `debug` | Switches to stock `05c6:901d` (DIAG + ADB) and `gpio92=0` | Temporary SDX55 USB ADB/DIAG debugging (or create `/data/air5-openwrt/.usb_debug`) |

- **Revert to RAM-only boot in one command**:
  ```sh
  ckb01-oem exec "sed -i 's/^MODE=.*/MODE=ram_only/' /data/air5-openwrt/mode.conf && sync"
  ```
- **Restore original OEM scripts completely** (backups in `/data/air5-openwrt/backup-oem/`):
  ```sh
  ckb01-oem exec "
    set -e
    mount -o remount,rw /
    trap 'mount -o remount,ro /' EXIT
    cp -a /data/air5-openwrt/backup-oem/usb_func_switch /usr/bin/usb_func_switch
    cp -a /data/air5-openwrt/backup-oem/usb_mode_switch.sh /usr/lib/oppo/usb_mode_switch.sh
    chmod 0755 /usr/bin/usb_func_switch /usr/lib/oppo/usb_mode_switch.sh
    sync
    mount -o remount,ro /
  "
  ```

---

## 6. Operational Notes & Upgrades

1. **Clean reboots**: With ext4 journaling disabled for flash longevity, prefer `sync && reboot` after package installs or `/etc/config` edits instead of yanking power mid-write.
2. **Upgrading OpenWrt**: Keep `ipqimage.bin` FIT and `air5-rw.img` `/lib/modules/$(uname -r)` matched from the same build. Update `ipqimage.bin` first via `/root/backup-itb/install.sh`; if kernel ABI/modules changed, temporarily switch `mode.conf` to `ram_only`, reboot into the new FIT, and deploy the matching `air5-rw.img`.
