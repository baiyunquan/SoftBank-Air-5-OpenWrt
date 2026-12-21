#!/usr/bin/env python3
"""Stage and install matching CKB01 SquashFS FIT + AIR5ROOT; never reboot."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
SDX55_FILES_DIR = REPO_ROOT / 'docs' / 'sdx55-nand-persistence'
SECTOR_BYTES = 512
PART2_START_SECTOR = 4096
PART2_OFFSET_BYTES = PART2_START_SECTOR * SECTOR_BYTES


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def resolve_default_itb():
    primary = HERE / 'openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb'
    if primary.is_file():
        return primary
    alt = HERE / 'uimage-initramfs.itb'
    if alt.is_file():
        return alt
    return primary


def inspect_artifacts(itb_path, rootfs_path):
    for p in (itb_path, rootfs_path):
        if not p.is_file():
            raise RuntimeError(f'Missing build artifact: {p}')
    info = run(['dumpimage', '-l', itb_path], capture_output=True, text=True).stdout
    if 'oppo_ckb01 device tree blob' not in info:
        raise RuntimeError('Expected CKB01 device tree blob in FIT')
    m = re.search(r'Linux-([0-9]+\.[0-9]+\.[0-9]+[^\s]*)', info)
    if not m:
        raise RuntimeError('Expected Linux kernel version in FIT')
    kver = m.group(1)
    if itb_path.stat().st_size > 34 * 1024 * 1024:
        raise RuntimeError('FIT exceeds 35 MiB boot FAT capacity')

    tar_list = set(run(['tar', '-ztf', rootfs_path], capture_output=True, text=True).stdout.splitlines())

    def has_tar_entry(rel):
        return rel in tar_list or f'./{rel}' in tar_list

    build_id_entry = './usr/share/ckb01-system/build-id' if './usr/share/ckb01-system/build-id' in tar_list else 'usr/share/ckb01-system/build-id'
    if build_id_entry not in tar_list:
        raise RuntimeError('Missing usr/share/ckb01-system/build-id in rootfs tarball (expected SquashFS build)')
    build_id = run(['tar', '-xzOf', rootfs_path, build_id_entry], capture_output=True, text=True).stdout.strip()
    if not build_id:
        raise RuntimeError('Empty usr/share/ckb01-system/build-id in rootfs tarball')

    diag_modules = ['inet_diag', 'netlink_diag', 'tcp_diag', 'udp_diag', 'raw_diag']
    for mod in diag_modules:
        if not has_tar_entry(f'lib/modules/{kver}/{mod}.ko'):
            raise RuntimeError(f'Missing kernel module lib/modules/{kver}/{mod}.ko in rootfs tarball')
    for pkg in ('kmod-inet-diag.list', 'kmod-netlink-diag.list'):
        if not has_tar_entry(f'lib/apk/packages/{pkg}'):
            raise RuntimeError(f'Missing package list lib/apk/packages/{pkg} in rootfs tarball')
    if not has_tar_entry('usr/share/acl.d/wpad_acl.json'):
        raise RuntimeError('Missing usr/share/acl.d/wpad_acl.json in rootfs tarball')
    return kver, build_id, diag_modules


def build_boot_fat(itb_path, out_path):
    run(['truncate', '-s', '35M', out_path])
    run(['mkfs.vfat', out_path], stdout=subprocess.DEVNULL)
    run(['mcopy', '-i', out_path, itb_path, '::uImage-initramfs.itb'])
    gz_path = out_path.with_suffix('.img.gz')
    with out_path.open('rb') as src, gzip.open(gz_path, 'wb', compresslevel=6) as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
    return out_path, gz_path


def parse_system_conf(text):
    conf = {}
    for line in text.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            conf[k.strip()] = v.strip()
    return conf


def inject_upper_settings(disk_path, settings_tar, total_mib, work_dir, packager):
    part2_bytes = (total_mib - 2) * 1024 * 1024
    part2_orig = work_dir / 'part2.orig.ext4'
    with disk_path.open('rb') as src, part2_orig.open('wb') as dst:
        src.seek(PART2_OFFSET_BYTES)
        remaining = part2_bytes
        while remaining > 0:
            chunk = src.read(min(1024 * 1024, remaining))
            if not chunk:
                raise RuntimeError('Unexpected EOF extracting partition 2 from air5-rw.img')
            dst.write(chunk)
            remaining -= len(chunk)

    carrier = work_dir / 'carrier'
    carrier.mkdir()
    conf_path = carrier / 'ckb01-system.conf'
    sq_path = carrier / 'system.squashfs'
    run(['debugfs', '-R', f'dump /ckb01-system.conf {conf_path}', part2_orig], capture_output=True)
    run(['debugfs', '-R', f'dump /system.squashfs {sq_path}', part2_orig], capture_output=True)

    part2_new = work_dir / 'part2.new.ext4'
    run(['truncate', '-s', str(part2_bytes), part2_new])

    q = shlex.quote
    script = f'''set -e
mkdir -p {q(str(carrier / 'upper'))} {q(str(carrier / 'work'))}
tar -xzpf {q(str(settings_tar))} -C {q(str(carrier / 'upper'))} --numeric-owner
chmod 0755 {q(str(carrier / 'upper'))}
[ ! -d {q(str(carrier / 'upper/etc'))} ] || chmod 0755 {q(str(carrier / 'upper/etc'))}
[ ! -d {q(str(carrier / 'upper/etc/config'))} ] || chmod 0755 {q(str(carrier / 'upper/etc/config'))}
chmod 0700 {q(str(carrier / 'work'))}
chmod 0600 {q(str(sq_path))} {q(str(conf_path))}
mkfs.ext4 -F -L AIR5ROOT -O ^has_journal -m 1 -N 16384 -E discard -d {q(str(carrier))} {q(str(part2_new))} >/dev/null
'''
    run(['fakeroot', 'sh', '-c', script])
    run(['e2fsck', '-f', '-n', part2_new], capture_output=True)

    with part2_new.open('rb') as src, disk_path.open('r+b') as dst:
        dst.seek(PART2_OFFSET_BYTES)
        shutil.copyfileobj(src, dst, length=1024 * 1024)

    upper_ls = run(['debugfs', '-R', 'ls -l /upper', part2_new], capture_output=True, text=True).stdout
    if 'etc' not in upper_ls:
        raise RuntimeError('Expected /upper/etc in rebuilt AIR5ROOT partition')
    etc_stat = run(['debugfs', '-R', 'stat /upper/etc', part2_new], capture_output=True, text=True).stdout
    if not re.search(r'Mode:\s+(?:04)?0755\b', etc_stat):
        raise RuntimeError(f'Unexpected /upper/etc mode in rebuilt AIR5ROOT partition:\n{etc_stat}')

    report = packager['verify'](disk_path, total_mib=total_mib)
    gz_path = disk_path.with_suffix('.img.gz')
    with disk_path.open('rb') as src, gzip.open(gz_path, 'wb', compresslevel=6) as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
    return report, gz_path


def build_carrier_disk(rootfs_path, settings_tar, packager_path, work_dir, total_mib, expected_build_id):
    packager = runpy.run_path(str(packager_path))
    out_dir = work_dir / 'root-image'
    report = packager['package'](rootfs_path.resolve(), out_dir, total_mib=total_mib)
    disk = out_dir / 'air5-rw.img'
    compressed = disk.with_suffix('.img.gz')
    if settings_tar is not None:
        report, compressed = inject_upper_settings(disk, settings_tar, total_mib, work_dir, packager)

    sys_info = report.get('system') or {}
    if sys_info.get('format') != 'ckb01-squashfs-v1':
        raise RuntimeError(f"Unexpected carrier format: {sys_info.get('format')}")
    if sys_info.get('build_id') != expected_build_id:
        raise RuntimeError(f"Build ID mismatch: {sys_info.get('build_id')} != {expected_build_id}")
    if report.get('acl_owner') != '0:0' or sys_info.get('acl_owner') != '0:0':
        raise RuntimeError(f"Unexpected ACL owner: {report.get('acl_owner')}")
    sq_sha = sys_info.get('system_sha256')
    if not sq_sha:
        raise RuntimeError('Missing system_sha256 in carrier verification report')
    return disk, compressed, sq_sha, report


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('itb', nargs='?', type=Path, default=resolve_default_itb())
    parser.add_argument('--rootfs', type=Path, default=HERE / 'openwrt-qualcommax-ipq807x-oppo_ckb01-targz-rootfs.tar.gz')
    parser.add_argument('--target', default=os.environ.get('AIR5_SSH_TARGET', 'root@192.168.3.131'))
    parser.add_argument('--total-mib', type=int, default=110)
    parser.add_argument('--skip-settings', action='store_true', help='Do not extract router settings into /upper')
    parser.add_argument('--install-usb-scripts', action='store_true', help='Ensure SDX55 mode.conf / usb_func_switch / usb_mode_switch.sh are installed')
    parser.add_argument('--receipt', type=Path, default=HERE / 'air5-update-result.json')
    parser.add_argument('--dry-run', action='store_true', help='Build and verify images locally plus SDX55 preflight without writing')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if not (80 <= args.total_mib <= 120):
        raise RuntimeError(f'--total-mib must be between 80 and 120 (got {args.total_mib})')
    kver, build_id, diag_modules = inspect_artifacts(args.itb, args.rootfs)
    packager = HERE / 'ckb01-sdx55-rw-image.py'
    if not packager.is_file():
        raise RuntimeError(f'Required image packager not found: {packager}')

    def ssh(command, **kwargs):
        return run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.target, command], timeout=300, **kwargs)

    def oem(command):
        try:
            result = ssh('CKB01_OEM_TIMEOUT=240 ckb01-oem exec ' + shlex.quote(command), capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:
            if exc.stdout:
                print(exc.stdout, flush=True)
            if exc.stderr:
                print(exc.stderr, flush=True)
            raise
        if result.stdout:
            print(result.stdout, flush=True)
        return result.stdout

    def pull(remote, local):
        intermediate = '/tmp/air5-firmware-pull'
        try:
            ssh('CKB01_OEM_TIMEOUT=180 ckb01-oem pull ' + shlex.quote(remote) + ' ' + intermediate, capture_output=True)
            with local.open('wb') as f:
                ssh('cat ' + intermediate, stdout=f)
        finally:
            ssh('if [ -f ' + intermediate + ' ]; then rm -f -- ' + intermediate + '; fi', capture_output=True)

    def push(local, remote):
        intermediate = '/tmp/air5-firmware-transfer'
        try:
            with local.open('rb') as f:
                ssh('umask 077; cat > ' + intermediate, stdin=f)
            ssh('CKB01_OEM_TIMEOUT=180 ckb01-oem push ' + intermediate + ' ' + shlex.quote(remote), capture_output=True)
        finally:
            ssh('if [ -f ' + intermediate + ' ]; then rm -f -- ' + intermediate + '; fi', capture_output=True)

    ssh('test "$(cat /tmp/sysinfo/board_name)" = oppo,ckb01; test -x /usr/sbin/ckb01-oem')

    with tempfile.TemporaryDirectory(prefix='air5-update-') as td:
        w = Path(td)
        settings = None
        if not args.skip_settings:
            settings = w / 'settings.tar.gz'
            print('Reading current network, password and SSH settings...', flush=True)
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
            rm -f "$snapshot/config.tar"
            chmod 0755 "$snapshot"
            [ ! -d "$snapshot/etc" ] || chmod 0755 "$snapshot/etc"
            [ ! -d "$snapshot/etc/config" ] || chmod 0755 "$snapshot/etc/config"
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
                ssh(command, stdout=f)
            settings.chmod(0o600)

        print(f'Building {args.total_mib} MiB SquashFS AIR5ROOT disk ({build_id})...', flush=True)
        disk, compressed, sq_sha, _ = build_carrier_disk(
            args.rootfs, settings, packager, w, args.total_mib, build_id,
        )
        boot, boot_gz = build_boot_fat(args.itb, w / 'boot.img')
        itb_sha, root_sha, boot_sha, gzip_sha = sha(args.itb), sha(disk), sha(boot), sha(compressed)
        boot_gz_sha = sha(boot_gz)

        print('Checking SDX55 layout and available space...', flush=True)
        preflight = oem(r'''set -e
[ "$(cat /sys/devices/soc0/machine 2>/dev/null || :)" = SDXPRAIRIE ]
rm -f /data/air5-upgrade-20261211/air5-rw.img /data/air5-upgrade-20261211/air5-rw.img.gz
rm -f /run/air5-update-boot.img /run/air5-update-root.img.gz /run/air5-module-boot.sh /run/air5-module-root.sh
rm -f /data/air5-openwrt/.air5-update-* /data/air5-openwrt/.air5-module-*.sh
avail_root=$(df -Pm / | awk 'NR==2 {print $4}')
avail_data=$(df -Pm /data | awk 'NR==2 {print $4}')
avail_run=$(df -Pm /run | awk 'NR==2 {print $4}')
cur_boot_sha=$(sha256sum /usr/lib/oppo/ipqimage.bin 2>/dev/null | awk '{print $1}' || :)
cur_itb_sha=
if [ -f /usr/lib/oppo/ipqimage.bin ]; then
  mkdir -p /run/air5-boot-check
  mount -t vfat -o ro /usr/lib/oppo/ipqimage.bin /run/air5-boot-check 2>/dev/null || true
  cur_itb_sha=$(sha256sum /run/air5-boot-check/uImage-initramfs.itb 2>/dev/null | awk '{print $1}' || :)
  umount /run/air5-boot-check >/dev/null 2>&1 || true
  rmdir /run/air5-boot-check >/dev/null 2>&1 || true
fi
lun0=$(cat /sys/kernel/config/usb_gadget/g1/functions/mass_storage.0/lun.0/file 2>/dev/null || :)
lun1=$(cat /sys/kernel/config/usb_gadget/g1/functions/mass_storage.0/lun.1/file 2>/dev/null || :)
has_mode=0; [ -f /data/air5-openwrt/mode.conf ] && has_mode=1
has_func=0; [ -x /usr/bin/usb_func_switch ] && has_func=1
has_switch=0; [ -x /usr/lib/oppo/usb_mode_switch.sh ] && has_switch=1
echo "AVAIL_ROOT_MB=$avail_root AVAIL_DATA_MB=$avail_data AVAIL_RUN_MB=$avail_run CUR_BOOT_SHA=$cur_boot_sha CUR_ITB_SHA=$cur_itb_sha HAS_MODE=$has_mode HAS_FUNC=$has_func HAS_SWITCH=$has_switch LUN0=$lun0 LUN1=$lun1"
''')
        kv = dict(tok.split('=', 1) for tok in preflight.split() if '=' in tok)
        avail_root = int(kv['AVAIL_ROOT_MB'])
        avail_data = int(kv['AVAIL_DATA_MB'])
        avail_run = int(kv['AVAIL_RUN_MB'])
        cur_boot_sha = kv.get('CUR_BOOT_SHA', '')
        cur_itb_sha = kv.get('CUR_ITB_SHA', '')
        live_lun0 = kv.get('LUN0', '')
        live_lun1 = kv.get('LUN1', '')

        if live_lun0 == '/usr/lib/oppo/ipqimage.bin':
            raise RuntimeError('LUN0 directly backs /usr/lib/oppo/ipqimage.bin; refuse overwriting live file handle')

        if args.dry_run:
            print(json.dumps({
                'dry_run': True,
                'build_id': build_id,
                'kernel_release': kver,
                'itb_sha256': itb_sha,
                'system_squashfs_sha256': sq_sha,
                'root_image_sha256': root_sha,
                'boot_fat_sha256': boot_sha,
                'sdx55': kv,
            }, indent=2))
            return

        if cur_boot_sha != boot_sha and cur_itb_sha != itb_sha:
            if avail_root < 36 and cur_boot_sha:
                backup_boot = args.receipt.parent / 'ipqimage.before.bin'
                if not backup_boot.is_file():
                    print(f'Pulling /usr/lib/oppo/ipqimage.bin backup to {backup_boot}...', flush=True)
                    backup_boot.parent.mkdir(parents=True, exist_ok=True)
                    pull('/usr/lib/oppo/ipqimage.bin', backup_boot)
            # Stage on /data UBIFS rather than /run tmpfs so SDX55 RAM is not exhausted.
            if avail_data >= 30:
                boot_stage = '/data/air5-openwrt/.air5-update-boot.img.gz'
                oem('mkdir -p /data/air5-openwrt')
            elif avail_run >= 30:
                boot_stage = '/run/air5-update-boot.img.gz'
            else:
                raise RuntimeError(f'Insufficient SDX55 space for boot stage (/data={avail_data} MiB, /run={avail_run} MiB)')
            print(f'Uploading compressed boot FAT to {boot_stage}...', flush=True)
            push(boot_gz, boot_stage)
            boot_installer = w / 'module-boot.sh'
            boot_installer.write_text(f'''#!/bin/sh
set -eu
boot=/usr/lib/oppo/ipqimage.bin
stage={shlex.quote(boot_stage)}
mount_dir=/run/air5-boot-check
cleanup() {{
  umount "$mount_dir" >/dev/null 2>&1 || true
  rmdir "$mount_dir" >/dev/null 2>&1 || true
  mount -o remount,ro / >/dev/null 2>&1 || true
}}
trap cleanup 0
[ "$(sha256sum "$stage" | awk '{{print $1}}')" = {boot_gz_sha} ]
gzip -t "$stage"
avail_root=$(df -Pm / | awk 'NR==2 {{print $4}}')
mount -o remount,rw /
if [ "$avail_root" -lt 36 ]; then
  rm -f "$boot"
fi
gzip -dc "$stage" > "$boot.new"
[ "$(sha256sum "$boot.new" | awk '{{print $1}}')" = {boot_sha} ]
sync
mv -f "$boot.new" "$boot"
chmod 0644 "$boot"
sync
mount -o remount,ro /
mkdir -p "$mount_dir"
mount -t vfat -o ro "$boot" "$mount_dir"
[ "$(sha256sum "$mount_dir/uImage-initramfs.itb" | awk '{{print $1}}')" = {itb_sha} ]
umount "$mount_dir"
rmdir "$mount_dir"
rm -f "$stage"
sync
echo BOOT_VERIFIED_NO_REBOOT
''')
            boot_script_remote = '/data/air5-openwrt/.air5-module-boot.sh' if boot_stage.startswith('/data/') else '/run/air5-module-boot.sh'
            push(boot_installer, boot_script_remote)
            out = oem(f'sh {boot_script_remote}; rc=$?; rm -f {boot_script_remote}; exit $rc')
            if 'BOOT_VERIFIED_NO_REBOOT' not in out:
                raise RuntimeError('Boot installation completion marker missing')
        else:
            print('SDX55 /usr/lib/oppo/ipqimage.bin already matches target boot FAT.', flush=True)

        root_stage = '/data/air5-openwrt/.air5-update-root.img.gz' if avail_data >= 62 else '/run/air5-update-root.img.gz'
        if root_stage.startswith('/run/') and avail_run < 36:
            raise RuntimeError(f'Insufficient SDX55 space for root stage (/data={avail_data} MiB, /run={avail_run} MiB)')
        print(f'Uploading compressed SquashFS AIR5ROOT disk to {root_stage}...', flush=True)
        push(compressed, root_stage)
        is_live_root = (live_lun1 == '/data/air5-openwrt/air5-rw.img')
        if is_live_root and avail_data < 45:
            raise RuntimeError(f'Insufficient /data space ({avail_data} MiB) to update live LUN1 safely')
        upper_check = 'test -d "$mount_dir/upper/etc/config"' if not args.skip_settings else 'true'
        root_installer = w / 'module-root.sh'
        root_installer.write_text(f'''#!/bin/sh
set -eu
root=/data/air5-openwrt/air5-rw.img
stage={shlex.quote(root_stage)}
mount_dir=/run/air5-root-check
loopdev=
cleanup() {{
  umount "$mount_dir" >/dev/null 2>&1 || true
  rmdir "$mount_dir" >/dev/null 2>&1 || true
  [ -z "$loopdev" ] || losetup -d "$loopdev" >/dev/null 2>&1 || true
}}
trap cleanup 0
[ "$(sha256sum "$stage" | awk '{{print $1}}')" = {gzip_sha} ]
gzip -t "$stage"
mkdir -p /data/air5-openwrt "$mount_dir"
avail_data=$(df -Pm /data | awk 'NR==2 {{print $4}}')
if [ -f "$root" ] && [ {1 if is_live_root else 0} -eq 1 ]; then
  rm -f "$root.live-old"
  ln "$root" "$root.live-old"
elif [ -f "$root" ] && [ "$avail_data" -lt 45 ]; then
  rm -f "$root"
fi
gzip -dc "$stage" > "$root.new"
[ "$(sha256sum "$root.new" | awk '{{print $1}}')" = {root_sha} ]
loopdev=$(losetup -f)
losetup -o {PART2_OFFSET_BYTES} "$loopdev" "$root.new"
mount -t ext4 -o ro,noload "$loopdev" "$mount_dir"
grep -qx 'FORMAT=ckb01-squashfs-v1' "$mount_dir/ckb01-system.conf"
grep -qx {shlex.quote(f'BUILD_ID={build_id}')} "$mount_dir/ckb01-system.conf"
grep -qx {shlex.quote(f'KERNEL_RELEASE={kver}')} "$mount_dir/ckb01-system.conf"
grep -qx {shlex.quote(f'SYSTEM_SHA256={sq_sha}')} "$mount_dir/ckb01-system.conf"
[ "$(sha256sum "$mount_dir/system.squashfs" | awk '{{print $1}}')" = {sq_sha} ]
test -d "$mount_dir/upper"
test -d "$mount_dir/work"
{upper_check}
umount "$mount_dir"
rmdir "$mount_dir"
losetup -d "$loopdev"
loopdev=
sync
mv -f "$root.new" "$root"
chmod 0600 "$root"
sync
[ "$(sha256sum "$root" | awk '{{print $1}}')" = {root_sha} ]
rm -f "$root.live-old" "$stage"
sync
awk '$2=="/" && $4 ~ /^ro,/ {{ok=1}} END {{exit !ok}}' /proc/mounts
echo ROOT_VERIFIED_NO_REBOOT
''')
        root_script_remote = '/data/air5-openwrt/.air5-module-root.sh' if root_stage.startswith('/data/') else '/run/air5-module-root.sh'
        push(root_installer, root_script_remote)
        out = oem(f'sh {root_script_remote}; rc=$?; rm -f {root_script_remote}; exit $rc')
        if 'ROOT_VERIFIED_NO_REBOOT' not in out:
            raise RuntimeError('Rootfs installation completion marker missing')

        if args.install_usb_scripts or kv.get('HAS_MODE') != '1' or kv.get('HAS_FUNC') != '1' or kv.get('HAS_SWITCH') != '1':
            if not (SDX55_FILES_DIR / 'usb_func_switch').is_file():
                raise RuntimeError(f'Missing SDX55 script sources under {SDX55_FILES_DIR}')
            print('Installing SDX55 USB persistence scripts...', flush=True)
            push(SDX55_FILES_DIR / 'mode.conf', '/run/air5-mode.conf')
            push(SDX55_FILES_DIR / 'usb_func_switch', '/run/air5-usb_func_switch')
            push(SDX55_FILES_DIR / 'usb_mode_switch.sh', '/run/air5-usb_mode_switch.sh')
            usb_out = oem('''set -e
cp -f /run/air5-mode.conf /data/air5-openwrt/mode.conf
chmod 0644 /data/air5-openwrt/mode.conf
mount -o remount,rw /
trap 'mount -o remount,ro / >/dev/null 2>&1 || true' EXIT
cp -f /run/air5-usb_func_switch /usr/bin/usb_func_switch.new
cp -f /run/air5-usb_mode_switch.sh /usr/lib/oppo/usb_mode_switch.sh.new
chmod 0755 /usr/bin/usb_func_switch.new /usr/lib/oppo/usb_mode_switch.sh.new
mv -f /usr/bin/usb_func_switch.new /usr/bin/usb_func_switch
mv -f /usr/lib/oppo/usb_mode_switch.sh.new /usr/lib/oppo/usb_mode_switch.sh
sync
mount -o remount,ro /
trap - EXIT
rm -f /run/air5-mode.conf /run/air5-usb_func_switch /run/air5-usb_mode_switch.sh
echo USB_SCRIPTS_OK
''')
            if 'USB_SCRIPTS_OK' not in usb_out:
                raise RuntimeError('Failed to install SDX55 USB scripts')

        receipt = {
            'target': args.target,
            'format': 'ckb01-squashfs-v1',
            'build_id': build_id,
            'kernel_release': kver,
            'itb_sha256': itb_sha,
            'system_squashfs_sha256': sq_sha,
            'root_image_sha256': root_sha,
            'boot_fat_sha256': boot_sha,
            'verified_modules': diag_modules,
            'settings_preserved': not args.skip_settings,
            'reboot_requested': False,
        }
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(json.dumps(receipt, indent=2) + '\n')
        print('Updated FIT and SquashFS AIR5ROOT verified. Perform a whole-board power cycle manually.', flush=True)


if __name__ == '__main__':
    main()
