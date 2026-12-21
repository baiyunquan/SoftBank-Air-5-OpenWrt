#!/usr/bin/env python3
"""Tests for CKB01 USB image generation and partitioning."""

import importlib.util
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest


class Ckb01UsbImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script_path = Path(__file__).resolve().parents[1] / "ckb01-usb-image.py"
        spec = importlib.util.spec_from_file_location("ckb01_usb_image", cls.script_path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

        cls.default_script_path = Path(__file__).resolve().parents[1] / "ckb01-usb-default-image.py"
        spec_default = importlib.util.spec_from_file_location("ckb01_usb_default_image", cls.default_script_path)
        cls.default_module = importlib.util.module_from_spec(spec_default)
        spec_default.loader.exec_module(cls.default_module)

    def test_dual_partition_generation(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            # Create a mock FIT file with correct magic
            fit_file = work / "mock.itb"
            with fit_file.open("wb") as f:
                f.write(b"\xd0\x0d\xfe\xed" + b"\x00" * 1024)

            # Create a mock rootfs tarball
            rootfs_tree = work / "rootfs_tree"
            etc_dir = rootfs_tree / "etc"
            etc_dir.mkdir(parents=True)
            (etc_dir / "openwrt_release").write_text("TEST-BUILD\n")
            (rootfs_tree / "sbin").mkdir()
            (rootfs_tree / "sbin/init").write_text("#!/bin/sh\nexit 0\n")
            (rootfs_tree / "sbin/init").chmod(0o755)
            (rootfs_tree / "lib/modules/test").mkdir(parents=True)
            (rootfs_tree / "lib/modules/test/dummy.ko").write_bytes(b"module")
            acl_dir = rootfs_tree / "usr/share/acl.d"
            acl_dir.mkdir(parents=True)
            (acl_dir / "wpad_acl.json").write_text("{}\n")
            spec = importlib.util.spec_from_file_location("integration", self.script_path.with_name("ckb01-daede.py"))
            integration = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(integration)
            hashes = {}
            for name in integration.REQUIRED:
                dest = rootfs_tree / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if name != integration.STAMP:
                    dest.write_bytes(b"option active_backend 'dae'" if name == "etc/config/daede" else b"fixture")
                    hashes[name] = hashlib.sha256(dest.read_bytes()).hexdigest()
            (rootfs_tree / integration.STAMP).write_text(json.dumps({"status": "installed", "files": hashes}))
            rootfs_tar = work / "rootfs.tar.gz"
            subprocess.run(["tar", "--owner=0", "--group=0", "-czf", str(rootfs_tar), "-C", str(rootfs_tree), "."], check=True)

            out_dir = work / "out"
            report = self.module.package(fit_file, out_dir, rootfs=rootfs_tar, daede=True, compressed=True)
            self.assertEqual(report['validation'], 'passed')
            self.assertEqual(report['system']['format'], 'ckb01-squashfs-v1')

            img_file = out_dir / "air5-ckb01-usb.img"
            img_gz_file = out_dir / "air5-ckb01-usb.img.gz"
            report_file = out_dir / "usb-image-report.json"

            self.assertTrue(img_file.is_file())
            self.assertTrue(img_gz_file.is_file())
            self.assertTrue(report_file.is_file())

            self.assertEqual(img_file.stat().st_size, self.module.IMAGE_BYTES_DUAL)
            self.assertGreater(img_gz_file.stat().st_size, 0)

    def test_superfloppy_default_generation(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            fit_file = work / "mock.itb"
            with fit_file.open("wb") as f:
                f.write(b"\xd0\x0d\xfe\xed" + b"\x00" * 1024)

            out_dir = work / "out"
            report = self.default_module.package_standalone(fit_file, out_dir)
            self.assertEqual(report.get("validation"), "passed")

            img_file = out_dir / "air5-ckb01-usb-default.img"
            img_gz_file = out_dir / "air5-ckb01-usb-default.img.gz"
            report_file = out_dir / "usb-default-image-report.json"

            self.assertTrue(img_file.is_file())
            self.assertTrue(img_gz_file.is_file())
            self.assertTrue(report_file.is_file())
            self.assertEqual(img_file.stat().st_size, 256 * 1024 * 1024)
            self.assertGreater(img_gz_file.stat().st_size, 0)

            with img_file.open("rb") as f:
                lba0 = f.read(512)
            self.assertEqual(struct.unpack_from("<H", lba0, 11)[0], 512)
            self.assertEqual(struct.unpack_from("<I", lba0, 28)[0], 0)
            self.assertEqual(lba0[54:62], b"FAT16   ")
            self.assertEqual(lba0[446:510], bytes(64))
            self.assertEqual(lba0[510:512], b"\x55\xaa")


if __name__ == "__main__":
    unittest.main()
