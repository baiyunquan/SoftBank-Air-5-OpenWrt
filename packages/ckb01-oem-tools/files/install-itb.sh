#!/bin/sh
# Install a CKB01 initramfs FIT through SDX55's stock image builder.
# Manual operation only. No SPI writes and no automatic reboot.
set -eu
umask 077

fail() { echo "backup-itb: $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail 'Run as root'
[ "$#" = 2 ] || fail "Usage: $0 /path/to/initramfs.itb SHA256"
image=$(readlink -f "$1")
expected=$(printf '%s' "$2" | tr 'A-F' 'a-f')
[ "${#expected}" = 64 ] || fail 'SHA256 must contain 64 hexadecimal characters'
case "$expected" in *[!0-9a-f]*) fail 'Invalid SHA256';; esac
[ -f "$image" ] || fail 'ITB file does not exist'
[ "$(sha256sum "$image" | awk '{print $1}')" = "$expected" ] || fail 'Input SHA256 mismatch'
[ "$(hexdump -n 4 -e '4/1 "%02x"' "$image")" = d00dfeed ] || fail 'Not a FIT/DTB image'
size=$(wc -c <"$image")
[ "$size" -gt 0 ] && [ "$size" -lt 35000000 ] || fail 'ITB exceeds the stock 35 MiB FAT volume budget'
[ "$(cat /tmp/sysinfo/board_name)" = oppo,ckb01 ] || fail 'Not an OPPO CKB01'
command -v ckb01-oem >/dev/null || fail 'ckb01-oem is required'
mkdir /tmp/ckb01-install-itb.lock 2>/dev/null || fail 'Another installation is running'
trap 'rmdir /tmp/ckb01-install-itb.lock' EXIT
stamp=$(date -u +%Y%m%dT%H%M%SZ)-$$
backup=/root/backup-itb/$stamp
mkdir -p "$backup"
export CKB01_OEM_TIMEOUT=180

# Verify the stock prerequisites before copying or scheduling an image.
ckb01-oem exec 'set -e
[ -f /usr/lib/oppo/ipqimage.bin ]
[ -f /usr/lib/oppo/init_ipq_image2.sh ]
[ ! -e /data/uImage-initramfs.itb ]
[ ! -e /usr/lib/oppo/uImage-initramfs.itb ]
for f in /sys/kernel/config/usb_gadget/g1/functions/mass_storage*/lun*/file; do
 [ ! -r "$f" ] || [ -z "$(cat "$f")" ]
done
sha256sum /usr/lib/oppo/ipqimage.bin' >"$backup/before.txt"
ckb01-oem pull /usr/lib/oppo/ipqimage.bin "$backup/ipqimage.bin.before"
before=$(sha256sum "$backup/ipqimage.bin.before" | awk '{print $1}')
[ "$before" = "$(awk 'NR == 1 {print $1}' "$backup/before.txt")" ] || fail 'Backup SHA256 mismatch'
printf '%s  %s\n' "$before" ipqimage.bin.before >"$backup/SHA256SUMS"
printf '%s  %s\n' "$expected" "$image" >"$backup/candidate.sha256"
ckb01-oem push "$image" /data/air5-itb-update.itb.part

remote=$(cat <<'REMOTE'
set -e
candidate=/data/air5-itb-update.itb.part
[ "$(sha256sum "$candidate" | awk '{print $1}')" = "$expected" ]
[ "$(sha256sum /usr/lib/oppo/ipqimage.bin | awk '{print $1}')" = "$before" ]
[ ! -e /data/uImage-initramfs.itb ]
[ ! -e /usr/lib/oppo/uImage-initramfs.itb ]
for f in /sys/kernel/config/usb_gadget/g1/functions/mass_storage*/lun*/file; do
 [ ! -r "$f" ] || [ -z "$(cat "$f")" ]
done
mkdir -p "$backup"
[ ! -e "$backup/ipqimage.bin.before" ]
cp /usr/lib/oppo/ipqimage.bin "$backup/ipqimage.bin.before"
[ "$(sha256sum "$backup/ipqimage.bin.before" | awk '{print $1}')" = "$before" ]
cp /usr/lib/oppo/init_ipq_image2.sh "$backup/init_ipq_image2.sh"
sha256sum "$backup/ipqimage.bin.before" >"$backup/SHA256SUMS"
sync
mv "$candidate" /data/uImage-initramfs.itb
sync
check=/run/air5-installed-fit-check
cleanup() {
 umount "$check" >/dev/null 2>&1 || true
 mount -o remount,ro / >/dev/null 2>&1 || true
}
trap cleanup EXIT
sh -e /usr/lib/oppo/init_ipq_image2.sh
sync
mkdir -p "$check"
mount -t vfat -o ro /usr/lib/oppo/ipqimage.bin "$check"
sha256sum "$check/uImage-initramfs.itb"
[ "$(sha256sum "$check/uImage-initramfs.itb" | awk '{print $1}')" = "$expected" ]
umount "$check"
[ ! -e /data/uImage-initramfs.itb ]
sha256sum /usr/lib/oppo/ipqimage.bin /run/ipqimage.bin
printf 'INSTALL_VERIFIED_NO_REBOOT\n'
REMOTE
)
# Variables interpolated here contain only validated hex, digits and fixed paths.
if ! ckb01-oem exec "expected=$expected
before=$before
backup=/data/air5-itb-backups/$stamp
$remote" >"$backup/install.log" 2>&1; then
 cat "$backup/install.log" >&2
 fail "Installation failed or response unavailable. Do not power off; inspect $backup/install.log and the module backup. No automatic retry."
fi
cat "$backup/install.log"
grep -qx INSTALL_VERIFIED_NO_REBOOT "$backup/install.log" || fail 'Missing installation confirmation'
echo "Verified. IPQ backup/logs: $backup"
echo "Persistent SDX55 backup: /data/air5-itb-backups/$stamp"
echo 'Copy the IPQ backup to your PC. Power off fully, remove the USB stick, wait 10 seconds, then power on.'
echo 'RAM boot waits about 30 seconds for AIR5ROOT; management address: 192.168.5.1.'
