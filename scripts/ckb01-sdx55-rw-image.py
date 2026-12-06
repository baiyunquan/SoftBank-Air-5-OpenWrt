#!/usr/bin/env python3
"""Package a CKB01 persistent AIR5ROOT ext4 disk image for SDX55 /data Dual-LUN export."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import tempfile


IMAGE_NAME = "air5-rw.img"
IMAGE_GZ_NAME = "air5-rw.img.gz"
REPORT_NAME = "sdx55-rw-image-report.json"
SECTOR_SIZE = 512

PARTITION_1_START = 2048
PARTITION_1_SECTORS = 2048  # 1 MiB unformatted spacer (NOT FAT / NOT AIR5BOOT)
PARTITION_2_START = PARTITION_1_START + PARTITION_1_SECTORS  # 4096

DEFAULT_TOTAL_MIB = 110
MIN_TOTAL_MIB = 64
MAX_TOTAL_MIB = 120
DEFAULT_INODES = 16384


def require(condition, message):
    if not condition:
        raise ValueError(message)


def command(*args, input=None):
    result = subprocess.run(
        [str(arg) for arg in args],
        input=input,
        capture_output=True,
        text=True,
        check=False,
    )
    require(
        result.returncode == 0,
        f"{args[0]} failed: {result.stdout.strip()} {result.stderr.strip()}",
    )
    return result.stdout


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy_extent(source, destination, length):
    """Copy an exact byte extent without crossing partition boundaries."""
    while length:
        chunk = source.read(min(length, 1024 * 1024))
        require(bool(chunk), "image ended unexpectedly before partition boundary")
        destination.write(chunk)
        length -= len(chunk)


def verify(image, total_mib=DEFAULT_TOTAL_MIB, work=None):
    expected_total_sectors = total_mib * 2048
    expected_bytes = expected_total_sectors * SECTOR_SIZE
    expected_p2_sectors = expected_total_sectors - PARTITION_2_START
    expected_p2_bytes = expected_p2_sectors * SECTOR_SIZE

    require(
        image.stat().st_size == expected_bytes,
        f"{IMAGE_NAME} must be {expected_bytes} bytes, got {image.stat().st_size}",
    )

    cleanup_work = None
    if work is None:
        cleanup_work = tempfile.TemporaryDirectory()
        work = Path(cleanup_work.name)

    try:
        with image.open("rb") as stream:
            mbr = stream.read(SECTOR_SIZE)
            require(mbr[510:512] == b"\x55\xaa", "missing MBR signature")

            boot1, _, kind1, _, start1, sectors1 = struct.unpack("<B3sB3sII", mbr[446:462])
            require(
                (boot1, kind1, start1, sectors1)
                == (0x00, 0x83, PARTITION_1_START, PARTITION_1_SECTORS),
                "partition 1 must be 1 MiB spacer at LBA 2048 (type 0x83, non-bootable)",
            )

            boot2, _, kind2, _, start2, sectors2 = struct.unpack("<B3sB3sII", mbr[462:478])
            require(
                (boot2, kind2, start2, sectors2)
                == (0x00, 0x83, PARTITION_2_START, expected_p2_sectors),
                f"partition 2 must span LBA {PARTITION_2_START}..{expected_total_sectors - 1}",
            )
            require(mbr[478:510] == bytes(32), "unexpected partitions in slots 3/4")

            stream.seek(PARTITION_1_START * SECTOR_SIZE)
            p1_head = stream.read(SECTOR_SIZE)
            require(
                p1_head[54:57] != b"FAT" and p1_head[82:85] != b"FAT",
                "partition 1 must stay unformatted (no FAT signature)",
            )

            part2_file = work / "partition-2.ext4"
            stream.seek(PARTITION_2_START * SECTOR_SIZE)
            with part2_file.open("wb") as out:
                copy_extent(stream, out, expected_p2_bytes)

        command("sfdisk", "--verify", image)
        e2fsck_out = command("e2fsck", "-f", "-n", part2_file).strip()

        acl_stat = command(
            "debugfs", "-R", "stat /usr/share/acl.d/wpad_acl.json", part2_file
        )
        owner = re.search(r"User:\s*(\d+)\s+Group:\s*(\d+)", acl_stat)
        require(
            owner is not None and owner.groups() == ("0", "0"),
            "ext4 /usr/share/acl.d/wpad_acl.json must be owned by root:root (0:0)",
        )

        dumpe2fs_out = command("dumpe2fs", "-h", part2_file)
        vol_match = re.search(r"Filesystem volume name:\s*(\S+)", dumpe2fs_out)
        require(
            vol_match is not None and vol_match.group(1) == "AIR5ROOT",
            "partition 2 volume label must be AIR5ROOT",
        )
        feat_match = re.search(r"Filesystem features:\s*(.+)", dumpe2fs_out)
        require(
            feat_match is not None and "has_journal" not in feat_match.group(1).split(),
            "partition 2 must disable ext4 journal (^has_journal) for UBIFS wear reduction",
        )

        return {
            "image": image.name,
            "image_bytes": expected_bytes,
            "image_sha256": sha256(image),
            "partition_table": "MBR / DOS",
            "partition_1": {
                "bootable": False,
                "type": "0x83 spacer (unformatted)",
                "start_sector": PARTITION_1_START,
                "sectors": PARTITION_1_SECTORS,
                "volume_bytes": PARTITION_1_SECTORS * SECTOR_SIZE,
            },
            "partition_2": {
                "bootable": False,
                "type": "0x83 Linux native",
                "start_sector": PARTITION_2_START,
                "sectors": expected_p2_sectors,
                "volume_bytes": expected_p2_bytes,
                "label": "AIR5ROOT",
                "filesystem": "ext4",
                "journal": "disabled (^has_journal)",
                "filesystem_check": e2fsck_out,
            },
            "acl_owner": "0:0",
        }
    finally:
        if cleanup_work is not None:
            cleanup_work.cleanup()


def package(rootfs_tarball, output_dir, total_mib=DEFAULT_TOTAL_MIB, inodes=DEFAULT_INODES):
    rootfs_tarball = Path(rootfs_tarball).resolve()
    output_dir = Path(output_dir).resolve()
    require(rootfs_tarball.is_file(), f"missing rootfs tarball: {rootfs_tarball}")
    require(
        MIN_TOTAL_MIB <= total_mib <= MAX_TOTAL_MIB,
        f"total_mib must be between {MIN_TOTAL_MIB} and {MAX_TOTAL_MIB} to fit SDX55 /data safely",
    )

    total_sectors = total_mib * 2048
    total_bytes = total_sectors * SECTOR_SIZE
    p2_sectors = total_sectors - PARTITION_2_START
    p2_bytes = p2_sectors * SECTOR_SIZE

    output_dir.mkdir(parents=True, exist_ok=True)
    image = output_dir / IMAGE_NAME
    image_gz = output_dir / IMAGE_GZ_NAME
    report_path = output_dir / REPORT_NAME

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        rootfs_dir = work / "rootfs"
        rootfs_dir.mkdir()
        part2_file = work / "partition-2.ext4"

        tar_q = shlex.quote(str(rootfs_tarball))
        dir_q = shlex.quote(str(rootfs_dir))
        p2_q = shlex.quote(str(part2_file))

        # Unpack and populate ext4 inside one fakeroot session so root:root ACL ownership survives.
        fakeroot_script = f"""set -e
tar -xzf {tar_q} -C {dir_q}
[ -f {dir_q}/etc/openwrt_release ] || {{ echo 'missing /etc/openwrt_release in rootfs' >&2; exit 1; }}
[ -x {dir_q}/sbin/init ] || {{ echo 'missing executable /sbin/init in rootfs' >&2; exit 1; }}
[ -d {dir_q}/lib/modules ] && [ -n "$(ls -A {dir_q}/lib/modules)" ] || {{ echo 'missing /lib/modules in rootfs' >&2; exit 1; }}
truncate -s {p2_bytes} {p2_q}
mkfs.ext4 -F -L AIR5ROOT -O ^has_journal -m 1 -N {int(inodes)} -E discard -d {dir_q} {p2_q} >/dev/null
"""
        command("fakeroot", "sh", "-c", fakeroot_script)

        with image.open("wb") as out:
            out.truncate(total_bytes)
            out.seek(PARTITION_2_START * SECTOR_SIZE)
            with part2_file.open("rb") as src:
                shutil.copyfileobj(src, out)

        sfdisk_script = "\n".join(
            [
                "label: dos",
                "unit: sectors",
                "",
                f"{image}1 : start={PARTITION_1_START}, size={PARTITION_1_SECTORS}, type=83",
                f"{image}2 : start={PARTITION_2_START}, size={p2_sectors}, type=83",
                "",
            ]
        )
        command("sfdisk", "--no-reread", image, input=sfdisk_script)

        report = verify(image, total_mib=total_mib, work=work)

    with image.open("rb") as src, gzip.open(image_gz, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst)

    report["compressed_image"] = image_gz.name
    report["compressed_bytes"] = image_gz.stat().st_size
    report["compressed_sha256"] = sha256(image_gz)
    report["rootfs_tarball_sha256"] = sha256(rootfs_tarball)
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(
        description="Build CKB01 persistent AIR5ROOT ext4 image for SDX55 Dual-LUN export"
    )
    parser.add_argument("rootfs_tarball", type=Path, help="Path to openwrt-qualcommax-ipq807x-oppo_ckb01-targz-rootfs.tar.gz")
    parser.add_argument("--output", type=Path, required=True, help="Output directory")
    parser.add_argument("--total-mib", type=int, default=DEFAULT_TOTAL_MIB, help=f"Total disk image MiB (default: {DEFAULT_TOTAL_MIB})")
    parser.add_argument("--inodes", type=int, default=DEFAULT_INODES, help=f"ext4 inode count (default: {DEFAULT_INODES})")
    args = parser.parse_args()

    report = package(args.rootfs_tarball, args.output, total_mib=args.total_mib, inodes=args.inodes)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
