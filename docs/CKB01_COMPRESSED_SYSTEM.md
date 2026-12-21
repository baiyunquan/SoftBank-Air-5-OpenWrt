# CKB01 compressed persistent system

This branch keeps the SDX55 UBI/rootfs layout and existing virtual-USB policy.
The existing FAT boot disk /usr/lib/oppo/ipqimage.bin contains a compact ITB.
The existing /data/air5-openwrt/air5-rw.img contains the persistent system.
There are no automatic NAND writes or reboots at boot or during CI.

## Contents and boot

The NAND disk remains a 110 MiB MBR image with an unformatted partition 1 and
an ext4 partition 2 labeled AIR5ROOT. Partition 2 contains the following files.

- system.squashfs contains the complete system, including dae, geodata, the
  native cellular backend and all five Air 5 management pages.
- upper and work provide persistent OverlayFS writes. New software, package
  records, configuration and SMS survive reboot through this ext4 filesystem.
- ckb01-system.conf identifies the format, build, kernel and SquashFS hash.

The complete USB IMG uses the same carrier format in partition 2, with the
usual AIR5BOOT FAT partition 1. It expands the carrier on the external drive
at first boot. The NAND disk keeps its fixed backing-file size.

Early /init loads the existing boot modules and discovers AIR5ROOT by label.
It checks the kernel/build identity and compressed-system hash, mounts the
SquashFS read-only, then overlays upper/work from ext4. In the final system,
/rom is the immutable system and /overlay is the carrier filesystem. /boot is
mounted read-only from the same external USB disk when AIR5BOOT is present.

A legacy direct-ext4 AIR5ROOT is accepted only with a matching build ID and
kernel modules. A missing, ambiguous, corrupt or mismatched persistent system
falls back to RAM rescue. The rescue image retains wired/wireless support,
ART checks and the existing modem/OEM/heartbeat services. It omits the large
dae/geodata payloads. Installing packages in RAM rescue is temporary.

## Build and artifacts

Kernel/CompileImage installs the latest upstream dae + locally compiled
LuCI frontend into the complete root through QEMU. It generates a shared
build identity and a separate reduced initramfs root. Tar/SquashFS packaging
continues to use the complete root. No kernel load addresses are relaxed.

The build supplies the following artifacts.

- uimage-initramfs.itb provides compact boot and RAM rescue.
- air5-ckb01-usb.img.gz provides external FAT boot plus compressed persistence.
- nand/air5-rw.img.gz provides the internal /data backing disk.
- The rootfs tarball preserves the full installed filesystem for development.

CI checks embedded bootstrap contents, both storage formats, SquashFS hashes,
actual dae files and ACL ownership. Extraction, mksquashfs and mkfs.ext4 run
in the same fakeroot session to preserve UIDs/GIDs. Validator failures remain
advisory and available raw ITB/IMG/GZ/logs are uploaded.

## Migration and recovery

Start with the matching new external USB image. Keep a backup of settings and
use ckb01-sms-backup for a consistent live SMS backup. Boot the new USB image
before migrating NAND, so the kernel, full root and build identity match.

From external USB, ckb01-sdx55-upgrade --dry-run snapshots the merged root,
creates a new compressed system and an empty writable layer, and performs
local filesystem checks without changing SDX55. The normal manual command
uses the existing FIT installation and virtual-USB deployment path. It refuses
to overwrite the disk from a currently active SDX55 root and does not reboot.
It retains the old disk when there is insufficient room to stage the new one.
The boot image and persistent image are separate updates, so retain the USB
and old FIT backup until a full cold-boot test has succeeded.

The old writable layer is not carried blindly into a different build.
Instead the snapshot is a complete, merged system containing current package
records and a consistent SMS database. A later CI upgrade needs explicit
configuration/package migration. Generic OpenWrt firstboot/sysupgrade should
not be assumed to reset or upgrade this custom carrier format.

Hardware acceptance is pending for the new format. Local tests cover real
OverlayFS mount, writes and remount persistence, as well as corrupt-image and
build-identity rejection. CI success is distinct from hardware cold-boot and
dae eBPF/traffic acceptance.
