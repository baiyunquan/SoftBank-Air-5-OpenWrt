#!/usr/bin/env python3
"""Stage and install matching CKB01 FIT + persistent rootfs; never reboot."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent

def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('itb', nargs='?', type=Path, default=HERE/'openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb')
    parser.add_argument('--rootfs', type=Path, default=HERE/'openwrt-qualcommax-ipq807x-oppo_ckb01-targz-rootfs.tar.gz')
    parser.add_argument('--target', default=os.environ.get('AIR5_SSH_TARGET', 'root@192.168.3.131'))
    args = parser.parse_args()
    for p in (args.itb, args.rootfs):
        if not p.is_file():
            raise RuntimeError(f'Missing build artifact: {p}')
    info = run(['dumpimage','-l', args.itb], capture_output=True, text=True).stdout
    if 'oppo_ckb01 device tree blob' not in info or 'Linux-6.18.64' not in info:
        raise RuntimeError('Expected CKB01 Linux 6.18.64 FIT')
    if args.itb.stat().st_size > 34*1024*1024:
        raise RuntimeError('FIT exceeds boot FAT capacity')
    packager = HERE/'ckb01-sdx55-rw-image.py'
    if not packager.is_file():
        raise RuntimeError(f'Required image packager not found: {packager}')
    def ssh(command, **kwargs):
        return run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.target,command],timeout=300,**kwargs)
    def oem(command):
        result = ssh('CKB01_OEM_TIMEOUT=240 ckb01-oem exec '+shlex.quote(command),capture_output=True,text=True)
        print(result.stdout,flush=True)
        return result.stdout
    def push(local, remote):
        intermediate = '/tmp/air5-firmware-transfer'
        try:
            with local.open('rb') as f:
                ssh('umask 077; cat > '+intermediate,stdin=f)
            ssh('CKB01_OEM_TIMEOUT=180 ckb01-oem push '+intermediate+' '+shlex.quote(remote),capture_output=True)
        finally:
            ssh('if [ -f '+intermediate+' ]; then rm -- '+intermediate+'; fi',capture_output=True)
    ssh('test "$(cat /tmp/sysinfo/board_name)" = oppo,ckb01; test -x /usr/sbin/ckb01-oem')
    # Inspect the immutable payload and preserve only configuration, not the old
    # package database or kernel modules. Tar ownership remains in one fakeroot.
    with tempfile.TemporaryDirectory(prefix='air5-update-') as td:
        w = Path(td)
        settings=w/'settings.tar.gz'
        print('Reading current network, password and SSH settings...',flush=True)
        command = r'''set -e
        umask 077
        snapshot=$(mktemp -d /tmp/air5-settings.XXXXXX)
        trap 'rm -rf "$snapshot"' EXIT HUP INT TERM
        set --
        for p in /etc/config /etc/dropbear /etc/shadow /etc/passwd /etc/group /root/.ssh; do
          [ ! -e "$p" ] || set -- "$@" "${p#/}"
        done
        tar -cf "$snapshot/config.tar" -C / "$@"
        tar -xf "$snapshot/config.tar" -C "$snapshot"
        rm "$snapshot/config.tar"
        if [ -f /etc/ckb01-modem/sms.db ]; then
          command -v ckb01-sms-backup >/dev/null || { echo 'SMS database exists but consistent backup tool is missing' >&2; exit 1; }
          ckb01-sms-backup "$snapshot/etc/ckb01-modem" >&2
        elif [ -f /etc/ckb01-modem/cell-recovery.json ]; then
          mkdir -p "$snapshot/etc/ckb01-modem"
          cp /etc/ckb01-modem/cell-recovery.json "$snapshot/etc/ckb01-modem/"
        fi
        tar -czf - -C "$snapshot" .
        '''
        with settings.open('wb') as f:
            ssh(command,stdout=f)
        settings.chmod(0o600)
        root=w/'root'; root.mkdir()
        personalized=w/'root.tar.gz'
        q=shlex.quote
        script=f'''set -e
        tar -xzf {q(str(args.rootfs.resolve()))} -C {q(str(root))}
        tar -xzf {q(str(settings))} -C {q(str(root))}
        for m in inet_diag netlink_diag tcp_diag udp_diag raw_diag; do
          test -s {q(str(root))}/lib/modules/6.18.64/$m.ko
        done
        tar -czf {q(str(personalized))} -C {q(str(root))} .
        '''
        run(['fakeroot','sh','-c',script])
        print('Building 110 MiB AIR5ROOT disk with root-owned ACLs...',flush=True)
        module = runpy.run_path(str(packager))
        module['package'](personalized,w/'root-image')
        disk=w/'root-image/air5-rw.img'; compressed=disk.with_suffix('.img.gz')
        boot=w/'boot.img'
        run(['truncate','-s','35M',boot])
        run(['mkfs.vfat',boot],stdout=subprocess.DEVNULL)
        run(['mcopy','-i',boot,args.itb,'::uImage-initramfs.itb'])
        itb_sha,root_sha,boot_sha,gzip_sha=sha(args.itb),sha(disk),sha(boot),sha(compressed)
        # These exact files are this project's previous upgrade staging output.
        # Free them before allocating another root image; leave other backups alone.
        print('Checking SDX55 layout and removing obsolete prior upgrade staging...',flush=True)
        oem('''set -e
        test "$(cat /sys/kernel/config/usb_gadget/g1/functions/mass_storage.0/lun.0/file)" = /run/ipqimage.bin
        test "$(cat /sys/kernel/config/usb_gadget/g1/functions/mass_storage.0/lun.1/file)" = /data/air5-openwrt/air5-rw.img
        test ! -e /data/uImage-initramfs.itb
        test ! -e /usr/lib/oppo/uImage-initramfs.itb
        test ! -e /data/air5-openwrt/air5-rw.img.new
        test ! -e /data/air5-openwrt/air5-rw.img.live-old
        test ! -e /usr/lib/oppo/ipqimage.bin.new
        for f in /data/air5-upgrade-20261211/air5-rw.img.before /data/air5-upgrade-20261211/ipqimage.bin.before /data/air5-upgrade-20261211/ipqimage.new.bin /data/air5-upgrade-20261211/air5-rw.img.gz /data/air5-upgrade-20261211/mode.conf.before; do
          if [ -f "$f" ] || [ -L "$f" ]; then unlink "$f"; fi
        done
        for f in /run/air5-update-root.img.gz /run/air5-update-boot.img; do
          if [ -f "$f" ]; then unlink "$f"; fi
        done
        sync
        df -h /data /run /
        ''')
        oem('''set -e
        test "$(df -Pk /data | awk 'NR==2 {print $4}')" -gt 65000
        test "$(df -Pk /run | awk 'NR==2 {print $4}')" -gt 65000
        test "$(df -Pk / | awk 'NR==2 {print $4}')" -gt 24000
        ''')
        print('Transferring prepared root disk and FAT boot disk through SSH/OEM...',flush=True)
        push(compressed,'/run/air5-update-root.img.gz')
        push(boot,'/run/air5-update-boot.img')
        installer=w/'module-install.sh'
        installer.write_text(f'''#!/bin/sh
set -eu
root=/data/air5-openwrt/air5-rw.img
boot=/usr/lib/oppo/ipqimage.bin
mount_dir=/run/air5-update-check
loopdev=
cleanup() {{
  umount "$mount_dir" >/dev/null 2>&1 || true
  [ -z "$loopdev" ] || losetup -d "$loopdev" >/dev/null 2>&1 || true
  mount -o remount,ro / >/dev/null 2>&1 || true
}}
trap cleanup 0
[ "$(sha256sum /run/air5-update-root.img.gz | awk '{{print $1}}')" = {gzip_sha} ]
[ "$(sha256sum /run/air5-update-boot.img | awk '{{print $1}}')" = {boot_sha} ]
gzip -dc /run/air5-update-root.img.gz > "$root.new"
[ "$(sha256sum "$root.new" | awk '{{print $1}}')" = {root_sha} ]
mkdir -p "$mount_dir"
loopdev=$(losetup -f)
losetup -o 2097152 "$loopdev" "$root.new"
mount -t ext4 -o ro,noload "$loopdev" "$mount_dir"
for m in inet_diag netlink_diag tcp_diag udp_diag raw_diag; do
  test -s "$mount_dir/lib/modules/6.18.64/$m.ko"
done
test -f "$mount_dir/lib/apk/packages/kmod-inet-diag.list"
test -f "$mount_dir/lib/apk/packages/kmod-netlink-diag.list"
umount "$mount_dir"
losetup -d "$loopdev"
loopdev=
mount -o remount,rw /
cp /run/air5-update-boot.img "$boot.new"
[ "$(sha256sum "$boot.new" | awk '{{print $1}}')" = {boot_sha} ]
# The live root LUN must keep its old inode until reboot. Do not detach LUNs.
ln "$root" "$root.live-old"
sync
mv "$boot.new" "$boot"
mv "$root.new" "$root"
sync
mount -o remount,ro /
mount -t vfat -o ro "$boot" "$mount_dir"
[ "$(sha256sum "$mount_dir/uImage-initramfs.itb" | awk '{{print $1}}')" = {itb_sha} ]
umount "$mount_dir"
[ "$(sha256sum "$root" | awk '{{print $1}}')" = {root_sha} ]
# The running gadget still holds the old inode. Its contents were never written.
unlink "$root.live-old"
unlink /run/air5-update-root.img.gz
unlink /run/air5-update-boot.img
sync
rmdir "$mount_dir"
echo UPDATE_VERIFIED_NO_REBOOT
''')
        push(installer,'/run/air5-module-install.sh')
        # Existing gadget file descriptors keep the old inode live. The new
        # root is a separate file; no remount or LUN rebind is required.
        print('Installing independent next-boot images; existing root stays live...',flush=True)
        ssh('sync')
        try:
            out=oem('sh /run/air5-module-install.sh')
            if 'UPDATE_VERIFIED_NO_REBOOT' not in out:
                raise RuntimeError('Installation completion marker missing')
        except Exception:
            print('Update stopped; check /run/air5-module-install.sh and *.new before any reboot.',flush=True)
            raise
        receipt={'target':args.target,'itb_sha256':itb_sha,'root_image_sha256':root_sha,
                 'boot_fat_sha256':boot_sha,'verified_modules':['inet_diag','netlink_diag','tcp_diag','udp_diag','raw_diag'],
                 'settings_preserved':True,'reboot_requested':False}
        (HERE/'air5-update-result.json').write_text(json.dumps(receipt,indent=2)+'\n')
        print('Updated ITB and AIR5ROOT verified. Perform a whole-board power cycle manually.',flush=True)

if __name__=='__main__':
    main()
