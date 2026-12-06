#!/bin/sh
# Runs directly on SDX55 (ARMv7 Linux) via ckb01-oem exec / oatprsync -e.
set -eu

orig_func_sha=18984ecadef68fb55e636026325015337c17e1a101464a2ed190854e2dc505a5
new_func_sha=09dea61ee66022c2459c28fdbc81c4459d254b9d1f7c53b4047df29fb538ee39
orig_mode_sha=1c3e81dae84f0e2bd93d303d3480bf373701a5c75155693cc254ec9d06fb1452
new_mode_sha=726f6d7c1159a4ed1c54df23e6a63afed612c0720e757f7aeeea5f3296fb230b

dst_dir=/data/air5-openwrt
backup_dir="$dst_dir/backup-oem"
target_func=/usr/bin/usb_func_switch
target_mode=/usr/lib/oppo/usb_mode_switch.sh

staged_conf=/tmp/sdx_mode.conf
staged_func=/tmp/sdx_usb_func_switch
staged_mode=/tmp/sdx_usb_mode_switch.sh

digest() { sha256sum "$1" | awk '{print $1}'; }
fail() { printf 'sdx55-nand-install: ERROR: %s\n' "$1" >&2; exit 1; }

[ "$(id -u)" = 0 ] || fail 'root required'
[ "$(cat /sys/devices/soc0/machine 2>/dev/null || :)" = SDXPRAIRIE ] || fail 'expected SDXPRAIRIE'
[ -r "$staged_conf" ] && [ -r "$staged_func" ] && [ -r "$staged_mode" ] || fail 'staged files missing in /tmp'
[ -f "$dst_dir/air5-rw.img" ] || fail "$dst_dir/air5-rw.img missing"

[ "$(digest "$staged_func")" = "$new_func_sha" ] || fail 'staged usb_func_switch SHA256 mismatch'
[ "$(digest "$staged_mode")" = "$new_mode_sha" ] || fail 'staged usb_mode_switch.sh SHA256 mismatch'
sh -n "$staged_conf" "$staged_func" "$staged_mode" || fail 'shell syntax check failed'

cur_func=$(digest "$target_func")
cur_mode=$(digest "$target_mode")
case "$cur_func" in "$orig_func_sha"|"$new_func_sha") ;; *) fail "unexpected target $target_func hash: $cur_func";; esac
case "$cur_mode" in "$orig_mode_sha"|"$new_mode_sha") ;; *) fail "unexpected target $target_mode hash: $cur_mode";; esac

mkdir -p "$backup_dir"
if [ "$cur_func" = "$orig_func_sha" ] && [ ! -e "$backup_dir/usb_func_switch" ]; then
    cp -a "$target_func" "$backup_dir/usb_func_switch"
fi
if [ "$cur_mode" = "$orig_mode_sha" ] && [ ! -e "$backup_dir/usb_mode_switch.sh" ]; then
    cp -a "$target_mode" "$backup_dir/usb_mode_switch.sh"
fi
[ "$(digest "$backup_dir/usb_func_switch")" = "$orig_func_sha" ] || fail 'backup usb_func_switch SHA256 mismatch'
[ "$(digest "$backup_dir/usb_mode_switch.sh")" = "$orig_mode_sha" ] || fail 'backup usb_mode_switch.sh SHA256 mismatch'

cp -f "$staged_conf" "$dst_dir/mode.conf"
chmod 0644 "$dst_dir/mode.conf"

if [ "$cur_func" != "$new_func_sha" ] || [ "$cur_mode" != "$new_mode_sha" ]; then
    mount -o remount,rw / || fail 'failed to remount root rw'
    trap 'mount -o remount,ro / >/dev/null 2>&1 || true' EXIT
    cp -f "$staged_func" "$target_func.air5-new"
    cp -f "$staged_mode" "$target_mode.air5-new"
    chmod 0755 "$target_func.air5-new" "$target_mode.air5-new"
    [ "$(digest "$target_func.air5-new")" = "$new_func_sha" ] || fail 'staged root usb_func_switch mismatch'
    [ "$(digest "$target_mode.air5-new")" = "$new_mode_sha" ] || fail 'staged root usb_mode_switch.sh mismatch'
    mv -f "$target_func.air5-new" "$target_func"
    mv -f "$target_mode.air5-new" "$target_mode"
    sync
    mount -o remount,ro / || mount -o remount,bind,ro / || fail 'failed to restore root ro'
    trap - EXIT
fi

rm -f "$staged_conf" "$staged_func" "$staged_mode"
[ "$(digest "$target_func")" = "$new_func_sha" ] || fail 'installed usb_func_switch mismatch'
[ "$(digest "$target_mode")" = "$new_mode_sha" ] || fail 'installed usb_mode_switch.sh mismatch'
awk '$2=="/" && $4 ~ /^ro,/ {ok=1} END {exit !ok}' /proc/mounts || fail 'SDX55 root is not read-only'

printf 'SDX55_NAND_PERSISTENCE_INSTALLED\n'
sha256sum "$dst_dir/mode.conf" "$target_func" "$target_mode"
df -m /data
