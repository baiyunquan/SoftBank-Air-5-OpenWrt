#!/usr/bin/env python3
"""CKB01 compressed system in an AIR5ROOT ext4 carrier, plus a RAM rescue root."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

FORMAT = 'ckb01-squashfs-v1'
ID_PATH = 'usr/share/ckb01-system/build-id'
EXTERNAL = ('dae', 'luci-app-daede', 'v2ray-geoip', 'v2ray-geosite')


def run(*args):
    p = subprocess.run(list(map(str, args)), capture_output=True, text=True)
    if p.returncode:
        raise ValueError(f'{args[0]}: {p.stdout[-1000:]} {p.stderr[-2000:]}')
    return p.stdout


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def bootstrap(root, output):
    if root == Path('/') or output == Path('/') or root == output or root in output.parents:
        raise ValueError('Bootstrap output must be separate from the staged complete root')
    if output.exists():
        shutil.rmtree(output)
    # Include release, config and all modules in the identity shared by boot
    # and persistent roots. No unit-specific data enters a CI staging root.
    identity = hashlib.sha256()
    for p in sorted(root.rglob('*')):
        name = p.relative_to(root).as_posix()
        if name == ID_PATH or name.startswith(('tmp/', 'usr/share/ckb01-system/')):
            continue
        if p.is_symlink():
            identity.update((name + ':' + str(p.readlink())).encode())
        elif p.is_file():
            identity.update((name + ':' + sha(p)).encode())
    build_id = identity.hexdigest()
    (root / ID_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / ID_PATH).write_text(build_id + '\n')
    shutil.copytree(root, output, symlinks=True)
    # Remove external proxy package payloads only from the rescue copy.
    # The original root is left complete for SquashFS and tar generation.
    for package in EXTERNAL:
        listing = output / f'lib/apk/packages/{package}.list'
        if listing.exists():
            for name in listing.read_text().splitlines():
                parts = Path(name.lstrip('/')).parts
                if '..' in parts:
                    raise ValueError('Unsafe package list path')
                p = output.joinpath(*parts)
                if p.is_symlink() or p.is_file():
                    p.unlink()
        for p in (output / 'lib/apk/packages').glob(package + '.*'):
            p.unlink()
    for name in ('usr/bin/dae', 'etc/rc.d/S99dae', 'usr/share/v2ray/geoip.dat',
                 'usr/share/v2ray/geosite.dat', 'usr/share/ckb01-daede/build.json'):
        (output / name).unlink(missing_ok=True)
    database = output / 'lib/apk/db/installed'
    if database.exists():
        blocks = database.read_text().split('\n\n')
        database.write_text('\n\n'.join(b for b in blocks if not any(
            '\nP:' + pkg + '\n' in '\n' + b + '\n' for pkg in EXTERNAL)))
    world = output / 'etc/apk/world'
    if world.exists():
        world.write_text(''.join(line for line in world.read_text().splitlines(True)
            if line.strip().split('=')[0] not in EXTERNAL))
    marker = output / 'usr/share/ckb01-system/bootstrap.json'
    marker.write_text(json.dumps({'format': FORMAT, 'build_id': build_id,
        'mode': 'RAM rescue; full dae payload lives in persistent SquashFS'}, indent=2) + '\n')
    print(f'CKB01 bootstrap {build_id}; full persistent root retained')


def build_partition(tarball, partition, size_bytes, work, inodes=16384):
    """Keep extraction, SquashFS creation and ext4 creation in one fakeroot."""
    root, carrier = work / 'system-tree', work / 'carrier-tree'
    root.mkdir(); carrier.mkdir()
    script = '''set -eu
    tar --numeric-owner --same-owner -xzf "$1" -C "$2"
    test -f "$2/etc/openwrt_release"
    test -x "$2/sbin/init"
    test -d "$2/lib/modules"
    id=$(cat "$2/usr/share/ckb01-system/build-id" 2>/dev/null || sha256sum "$1" | cut -d " " -f1)
    mkdir -p "$2/usr/share/ckb01-system"
    printf '%s\\n' "$id" > "$2/usr/share/ckb01-system/build-id"
    mksquashfs "$2" "$3/system.squashfs" -noappend -comp xz -processors 2 >/dev/null
    mkdir -p "$3/upper" "$3/work"
    chmod 600 "$3/system.squashfs"
    chmod 755 "$3/upper"
    chmod 700 "$3/work"
    id=$(cat "$2/usr/share/ckb01-system/build-id" 2>/dev/null || sha256sum "$1" | cut -d " " -f1)
    kernel=$(ls -1 "$2/lib/modules" | head -n1)
    hash=$(sha256sum "$3/system.squashfs" | cut -d " " -f1)
    printf 'FORMAT=ckb01-squashfs-v1\\nBUILD_ID=%s\\nKERNEL_RELEASE=%s\\nSYSTEM_SHA256=%s\\n' "$id" "$kernel" "$hash" > "$3/ckb01-system.conf"
    truncate -s "$5" "$4"
    mkfs.ext4 -F -L AIR5ROOT -m 1 -N "$6" -E discard -d "$3" "$4" >/dev/null
    '''
    run('fakeroot', 'sh', '-ec', script, 'ckb01-system', tarball, root, carrier, partition, size_bytes, inodes)
    return {"system_bytes": (carrier / "system.squashfs").stat().st_size}


def verify_partition(partition, work, daede=False):
    run('e2fsck', '-f', '-n', partition)
    stats = run('debugfs', '-R', 'stats', partition)
    if 'has_journal' not in stats:
        raise ValueError('AIR5ROOT ext4 journal (has_journal) is missing')
    manifest = work / 'carrier-manifest.txt'
    run('debugfs', '-R', f'dump /ckb01-system.conf {manifest}', partition)
    if not manifest.exists():
        raise ValueError('Missing carrier manifest')
    fields = dict(x.split('=', 1) for x in manifest.read_text().splitlines() if '=' in x)
    if fields.get('FORMAT') != FORMAT:
        raise ValueError('Unknown compressed system format')
    sq = work / 'checked-system.squashfs'
    run('debugfs', '-R', f'dump /system.squashfs {sq}', partition)
    if not sq.exists() or sha(sq) != fields.get('SYSTEM_SHA256'):
        raise ValueError('SquashFS hash mismatch')
    for name in ('upper', 'work'):
        stat = run('debugfs', '-R', f'stat /{name}', partition)
        if 'Type: directory' not in stat:
            raise ValueError(f'Missing writable {name} directory')
    entries = {}
    required = [ID_PATH, 'etc/openwrt_release', 'sbin/init', 'usr/share/acl.d/wpad_acl.json']
    if daede:
        spec = importlib.util.spec_from_file_location('ckb01_daede', Path(__file__).with_name('ckb01-daede.py'))
        integration = importlib.util.module_from_spec(spec); spec.loader.exec_module(integration)
        required += list(integration.REQUIRED)
    for name in required:
        p = subprocess.run(['unsquashfs', '-cat', str(sq), name], capture_output=True)
        if p.returncode or not p.stdout:
            raise ValueError(f'SquashFS missing {name}')
        entries[name] = p.stdout
    if entries[ID_PATH].decode().strip() != fields['BUILD_ID']:
        raise ValueError('Carrier/lower build ID mismatch')
    listing = run('unsquashfs', '-ll', sq, 'usr/share/acl.d/wpad_acl.json')
    if 'root/root' not in listing:
        raise ValueError('SquashFS wpad ACL must be root:root')
    if daede:
        for name in ('usr/bin/daed', 'etc/init.d/daed'):
            p = subprocess.run(['unsquashfs', '-cat', str(sq), name], capture_output=True)
            if p.returncode == 0:
                raise ValueError('Unexpected daed in compressed system')
        integration.verify_entries(entries)
    return {'format': FORMAT, 'system_bytes': sq.stat().st_size,
            'system_sha256': sha(sq), 'build_id': fields['BUILD_ID'],
            'kernel_release': fields['KERNEL_RELEASE'], 'acl_owner': '0:0',
            'journal': 'enabled (has_journal)',
            'persistence': 'SquashFS lower + ext4 upper/work on AIR5ROOT; SDX55 backing file stays in /data'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['bootstrap']); p.add_argument('--root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True); a = p.parse_args()
    bootstrap(a.root.resolve(), a.output.resolve())
