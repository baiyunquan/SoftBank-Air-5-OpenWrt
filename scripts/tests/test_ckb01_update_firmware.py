#!/usr/bin/env python3
"""Tests for SquashFS carrier packaging and FIT checks in update-air5-firmware.py."""

import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('update_air5_firmware', ROOT / 'scripts' / 'update-air5-firmware.py')
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class UpdateAir5FirmwareTests(unittest.TestCase):
    def _make_rootfs_tarball(self, work: Path, build_id: str = 'test-build-313ce07e', kver: str = '6.18.64'):
        rootfs = work / 'rootfs'
        files = {
            'etc/openwrt_release': "DISTRIB_ID='OpenWrt'\n",
            'etc/config/network': "config interface 'loopback'\n",
            'sbin/init': '#!/bin/sh\nexit 0\n',
            'usr/share/acl.d/wpad_acl.json': '{}\n',
            'usr/share/ckb01-system/build-id': build_id + '\n',
            'lib/apk/packages/kmod-inet-diag.list': '/lib/modules/6.18.64/inet_diag.ko\n',
            'lib/apk/packages/kmod-netlink-diag.list': '/lib/modules/6.18.64/netlink_diag.ko\n',
        }
        for mod in ('inet_diag', 'netlink_diag', 'tcp_diag', 'udp_diag', 'raw_diag'):
            files[f'lib/modules/{kver}/{mod}.ko'] = f'MOD-{mod}\n'
        for rel, content in files.items():
            p = rootfs / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        (rootfs / 'sbin/init').chmod(0o755)
        tarball = work / 'rootfs.tar.gz'
        subprocess.run(['tar', '--owner=0', '--group=0', '-czf', str(tarball), '-C', str(rootfs), '.'], check=True)
        return tarball

    def _make_settings_tarball(self, work: Path):
        snap = work / 'snap'
        (snap / 'etc/config').mkdir(parents=True)
        (snap / 'etc/config/network').write_text("config interface 'lan'\n  option ipaddr '192.168.5.1'\n")
        (snap / 'etc/dropbear').mkdir(parents=True)
        (snap / 'etc/dropbear/authorized_keys').write_text('ssh-ed25519 AAAA\n')
        (snap / 'etc').chmod(0o700)
        (snap / 'etc/dropbear').chmod(0o700)
        (snap / 'etc/dropbear/authorized_keys').chmod(0o600)
        tarball = work / 'settings.tar.gz'
        subprocess.run(['tar', '--owner=0', '--group=0', '-czf', str(tarball), '-C', str(snap), '.'], check=True)
        return tarball

    def test_build_carrier_disk_places_settings_in_upper_and_keeps_squashfs_pure(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            rootfs_tar = self._make_rootfs_tarball(work)
            settings_tar = self._make_settings_tarball(work)
            packager = ROOT / 'scripts' / 'ckb01-sdx55-rw-image.py'

            disk, compressed, sq_sha, report = MOD.build_carrier_disk(
                rootfs_tar, settings_tar, packager, work, total_mib=80, expected_build_id='test-build-313ce07e',
            )
            self.assertTrue(disk.is_file())
            self.assertTrue(compressed.is_file())
            self.assertEqual(disk.stat().st_size, 80 * 1024 * 1024)
            self.assertEqual(report['system']['format'], 'ckb01-squashfs-v1')
            self.assertEqual(report['system']['build_id'], 'test-build-313ce07e')
            self.assertEqual(report['acl_owner'], '0:0')
            self.assertEqual(len(sq_sha), 64)

            part2 = work / 'part2.new.ext4'
            stats = subprocess.check_output(['debugfs', '-R', 'stats', str(part2)], text=True)
            self.assertIn('has_journal', stats)
            out = subprocess.check_output(['debugfs', '-R', 'cat /upper/etc/config/network', str(part2)], text=True)
            self.assertIn("192.168.5.1", out)
            etc_stat = subprocess.check_output(['debugfs', '-R', 'stat /upper/etc', str(part2)], text=True)
            self.assertRegex(etc_stat, r'Mode:\s+(?:04)?0755\b')
            dropbear_stat = subprocess.check_output(['debugfs', '-R', 'stat /upper/etc/dropbear', str(part2)], text=True)
            self.assertRegex(dropbear_stat, r'Mode:\s+(?:04)?0700\b')
            auth_stat = subprocess.check_output(['debugfs', '-R', 'stat /upper/etc/dropbear/authorized_keys', str(part2)], text=True)
            self.assertRegex(auth_stat, r'Mode:\s+(?:010)?0600\b')

            sq_extract = work / 'verify-sq'
            sq_extract.mkdir()
            sq_file = work / 'carrier' / 'system.squashfs'
            lower_net = subprocess.check_output(
                ['unsquashfs', '-n', '-cat', str(sq_file), 'etc/config/network'],
                text=True,
            )
            self.assertIn('loopback', lower_net)
            self.assertNotIn('192.168.5.1', lower_net)

    def test_build_carrier_disk_without_settings(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            rootfs_tar = self._make_rootfs_tarball(work, build_id='no-settings-id')
            packager = ROOT / 'scripts' / 'ckb01-sdx55-rw-image.py'
            disk, compressed, _, report = MOD.build_carrier_disk(
                rootfs_tar, None, packager, work, total_mib=80, expected_build_id='no-settings-id',
            )
            self.assertTrue(disk.is_file())
            self.assertTrue(compressed.is_file())
            self.assertEqual(report['system']['build_id'], 'no-settings-id')


if __name__ == '__main__':
    unittest.main()
