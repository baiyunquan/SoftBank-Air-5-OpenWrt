"""Compressed root identity, rescue separation and corruption rejection."""
import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('system_image', ROOT/'scripts/ckb01-system-image.py')
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)


class SystemImage(unittest.TestCase):
    def test_bootstrap_keeps_full_payload_and_removes_rescue_package_records(self):
        with tempfile.TemporaryDirectory() as t:
            root, boot = Path(t)/'full', Path(t)/'boot'
            files = {'usr/bin/dae': b'core', 'usr/share/v2ray/geoip.dat': b'geo',
                'lib/apk/packages/dae.list': b'/usr/bin/dae\n',
                'lib/apk/db/installed': b'P:dae\nV:1\n\nP:busybox\nV:1\n',
                'etc/apk/world': b'dae\nbusybox\n', 'usr/sbin/ckb01-modem': b'preserve',
                'lib/modules/test/driver.ko': b'preserve'}
            for name, data in files.items():
                p=root/name; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
            S.bootstrap(root, boot)
            self.assertEqual((root/'usr/bin/dae').read_bytes(), b'core')
            self.assertFalse((boot/'usr/bin/dae').exists())
            self.assertNotIn('P:dae\n', (boot/'lib/apk/db/installed').read_text())
            self.assertEqual((boot/'etc/apk/world').read_text(), 'busybox\n')
            self.assertEqual((boot/'usr/sbin/ckb01-modem').read_bytes(), b'preserve')
            self.assertEqual((root/S.ID_PATH).read_bytes(), (boot/S.ID_PATH).read_bytes())
            first=(root/S.ID_PATH).read_text(); S.bootstrap(root, boot)
            self.assertEqual(first,(root/S.ID_PATH).read_text())

    def test_wrong_identity_or_hash_never_mounts(self):
        helper=ROOT/'devices/oppo_ckb01/files/lib/functions/ckb01-system.sh'
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'upper').mkdir();(p/'work').mkdir();(p/'id').write_text('expected\n')
            (p/'system.squashfs').write_bytes(b'system')
            for identity, sha in [('wrong',hashlib.sha256(b'system').hexdigest()),('expected','0'*64)]:
                (p/'ckb01-system.conf').write_text(f'FORMAT={S.FORMAT}\nBUILD_ID={identity}\nKERNEL_RELEASE='+subprocess.check_output(['uname','-r'],text=True).strip()+f'\nSYSTEM_SHA256={sha}\n')
                r=subprocess.run(['sh','-c','''
. "$1"
export CKB01_BOOT_ID_FILE="$2/id"
mount() { echo UNEXPECTED_MOUNT; return 88; }
ckb01_system_mount "$2"
''','test',str(helper),str(p)],capture_output=True,text=True)
                self.assertNotEqual(r.returncode,0)
                self.assertNotIn('UNEXPECTED_MOUNT',r.stdout)

    def test_carrier_detects_corrupted_squashfs(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);tree=p/'tree';tree.mkdir()
            for name, data in {'etc/openwrt_release': b'test', 'sbin/init': b'#!/bin/sh\n',
                'lib/modules/test/dummy.ko': b'module', 'usr/share/acl.d/wpad_acl.json': b'{}'}.items():
                f=tree/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(data)
            (tree/'sbin/init').chmod(0o755)
            tar=p/'root.tar.gz';subprocess.run(['tar','--owner=0','--group=0','-czf',str(tar),'-C',str(tree),'.'],check=True)
            partition=p/'p.ext4';work=p/'work';work.mkdir()
            S.build_partition(tar,partition,64*1024*1024,work)
            report=S.verify_partition(partition,work)
            self.assertEqual(report['acl_owner'],'0:0')
            self.assertEqual(report['journal'],'enabled (has_journal)')
            self.assertIn('has_journal', S.run('debugfs', '-R', 'stats', partition))
            bad=p/'bad';bad.write_bytes(b'corrupted')
            S.run('debugfs','-w','-R','rm /system.squashfs',partition)
            S.run('debugfs','-w','-R',f'write {bad} /system.squashfs',partition)
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                S.verify_partition(partition,work)

    def test_fsck_helper_aligns_with_openwrt_e2fsck_exit_codes(self):
        helper = ROOT / 'devices/oppo_ckb01/files/lib/functions/ckb01-system.sh'
        for code, expect_ok in [(0, True), (1, True), (2, True), (4, False), (8, False)]:
            with self.subTest(exit_code=code):
                script = f'''
. "$1"
e2fsck() {{
    [ "$1" = "-p" ] && [ "$2" = "/dev/sdb2" ] || return 99
    return {code}
}}
ckb01_system_fsck /dev/sdb2
'''
                r = subprocess.run(['sh', '-c', script, 'test', str(helper)],
                                   capture_output=True, text=True)
                if expect_ok:
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                else:
                    self.assertEqual(r.returncode, code, r.stdout + r.stderr)

    def test_initramfs_pivot_patch_checks_ext4_before_mount(self):
        patch = (ROOT / 'patches/tree/ckb01/0005-generic-initramfs-pivot-sda2.patch').read_text()
        fsck_pos = patch.find('ckb01_system_fsck "$ROOT_DEV"')
        mount_pos = patch.find('mount -t ext4 -o rw,noatime "$ROOT_DEV" "$NEW_ROOT"')
        self.assertGreater(fsck_pos, 0)
        self.assertGreater(mount_pos, fsck_pos)
