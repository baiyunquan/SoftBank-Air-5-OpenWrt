#!/usr/bin/env python3
"""Tests for SDX55 persistent AIR5ROOT RW disk image generation."""

import importlib.util
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest


class Ckb01Sdx55RwImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script_path = Path(__file__).resolve().parents[1] / "ckb01-sdx55-rw-image.py"
        spec = importlib.util.spec_from_file_location("ckb01_sdx55_rw_image", cls.script_path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_sdx55_rw_image_generation(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            rootfs = work / "rootfs_tree"
            (rootfs / "etc").mkdir(parents=True)
            (rootfs / "etc/openwrt_release").write_text("DISTRIB_ID='OpenWrt'\n")
            (rootfs / "sbin").mkdir()
            init_bin = rootfs / "sbin/init"
            init_bin.write_text("#!/bin/sh\nexit 0\n")
            init_bin.chmod(0o755)
            (rootfs / "lib/modules/6.18.64").mkdir(parents=True)
            (rootfs / "lib/modules/6.18.64/dummy.ko").write_bytes(b"ELF")
            (rootfs / "usr/share/acl.d").mkdir(parents=True)
            (rootfs / "usr/share/acl.d/wpad_acl.json").write_text("{}\n")

            tarball = work / "rootfs.tar.gz"
            subprocess.run(
                ["tar", "--owner=0", "--group=0", "-czf", str(tarball), "-C", str(rootfs), "."],
                check=True,
            )

            out_dir = work / "out"
            report = self.module.package(tarball, out_dir, total_mib=80, inodes=4096)

            img_file = out_dir / "air5-rw.img"
            gz_file = out_dir / "air5-rw.img.gz"
            report_file = out_dir / "sdx55-rw-image-report.json"

            self.assertTrue(img_file.is_file())
            self.assertTrue(gz_file.is_file())
            self.assertTrue(report_file.is_file())
            self.assertEqual(img_file.stat().st_size, 80 * 1024 * 1024)
            self.assertEqual(report["partition_2"]["label"], "AIR5ROOT")
            self.assertEqual(report["partition_2"]["journal"], "enabled (has_journal)")
            self.assertEqual(report["acl_owner"], "0:0")

            with img_file.open("rb") as f:
                mbr = f.read(512)
            self.assertEqual(mbr[510:512], b"\x55\xaa")
            b1, _, t1, _, s1, sz1 = struct.unpack("<B3sB3sII", mbr[446:462])
            b2, _, t2, _, s2, sz2 = struct.unpack("<B3sB3sII", mbr[462:478])
            self.assertEqual((b1, t1, s1, sz1), (0x00, 0x83, 2048, 2048))
            self.assertEqual((b2, t2, s2, sz2), (0x00, 0x83, 4096, 80 * 2048 - 4096))


if __name__ == "__main__":
    unittest.main()
