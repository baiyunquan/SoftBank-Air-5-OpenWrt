#!/bin/sh
# Run via the existing root oatprsync channel on SDX55, not on IPQ or the PC.
set -eu

original_sha=e4d254f1c1cdc90e3e2c2b3765a16b552626fc0a35588baef0746306a68e49e6
patched_sha=83e04df461f1f629b6efc361515e13870c1b7ef60459cc9e243ad28c2d513b7a
target=/usr/lib/oppo/platform_pet_dog.sh
staged=/tmp/air5-platform-pet-dog.new
backup=/data/air5-usb-guard-backup
flag=/data/air5-usb-debug-guard.enabled
state=/tmp/air5-guard-install.status

digest() { sha256sum "$1" | awk '{print $1}'; }
stop() { printf 'status=failed\nreason=%s\n' "$1" >"$state"; exit 1; }
[ "$(id -u)" = 0 ] || stop 'root required'
[ -r "$staged" ] || stop 'staged script missing'
[ "$(digest "$staged")" = "$patched_sha" ] || stop 'staged script hash mismatch'
sh -n "$staged" || stop 'staged script syntax invalid'
current=$(digest "$target")
case "$current" in
    "$original_sha"|"$patched_sha") ;;
    *) stop 'target differs from the backed-up unit version' ;;
esac

umask 077
mkdir -p "$backup"
if [ "$current" = "$original_sha" ]; then
    if [ ! -e "$backup/platform_pet_dog.sh.original" ]; then
        cp -p "$target" "$backup/platform_pet_dog.sh.original"
    fi
fi
[ "$(digest "$backup/platform_pet_dog.sh.original")" = "$original_sha" ] || stop 'original backup hash mismatch'
cp /etc/sysdaemon/reglist/service_daemon_reg.json "$backup/service_daemon_reg.json"
printf '%s\n' 'Air5 USB debug guard: enabled; remove this file and cold reboot to restore OEM monitoring.' >"$flag"
sync

if [ "$current" != "$patched_sha" ]; then
    mount -o remount,rw / || stop 'cannot remount root writable'
    trap 'mount -o remount,ro /' EXIT
    cp "$staged" "$target.air5-new"
    chmod 755 "$target.air5-new"
    [ "$(digest "$target.air5-new")" = "$patched_sha" ] || stop 'staged root copy mismatch'
    mv -f "$target.air5-new" "$target"
    if command -v restorecon >/dev/null 2>&1; then
        restorecon "$target" 2>/dev/null || :
    fi
    sync
    # Active OEM mounts may reject a superblock-wide read-only remount (EBUSY).
    # Restore the root mount's read-only flag without changing the other mounts.
    mount -o remount,ro / || mount -o remount,bind,ro / || stop 'cannot restore root read-only mount'
    trap - EXIT
fi
[ "$(digest "$target")" = "$patched_sha" ] || stop 'installed script mismatch'
awk '$2=="/" && $4 ~ /^ro,/ {found=1} END {exit !found}' /proc/mounts || stop 'root mount is not read-only'
printf 'status=installed\nscript_sha256=%s\noriginal_sha256=%s\nbackup=%s\nflag=%s\nactivation=next-module-boot\n' \
    "$patched_sha" "$original_sha" "$backup" "$flag" >"$state"
cat "$state"
