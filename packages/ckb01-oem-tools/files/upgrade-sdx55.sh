#!/bin/sh
# One-click upgrade of SDX55 internal Route-A persistence (ipqimage.bin + AIR5ROOT + USB mode scripts)
# directly from a running boot+root OpenWrt USB system (which provides /boot/uimage-initramfs.itb and /).
# Manual operation only. No SPI writes, no mtd0-mtd25 modifications, and no automatic reboot.
set -eu
umask 077

FIT_PATH=""
TOTAL_MIB=110
MODE=dual_lun
SWITCH_DELAY_SEC=12
DRY_RUN=0
ROOTFS_SRC=/

usage() {
	cat <<EOF
Usage: $0 [--fit /boot/uimage-initramfs.itb] [--total-mib 110] [--mode dual_lun|single_lun_timed|ram_only] [--rootfs DIR] [--dry-run]
Defaults:
  --fit        /boot/uimage-initramfs.itb (from boot+root partition 1)
  --total-mib  110 (80..120 MiB MBR disk image in SDX55 /data/air5-openwrt/air5-rw.img)
  --mode       dual_lun
EOF
}

while [ "$#" -gt 0 ]; do
	case "$1" in
		--fit) FIT_PATH=${2:?missing --fit value}; shift 2 ;;
		--total-mib) TOTAL_MIB=${2:?missing --total-mib value}; shift 2 ;;
		--mode) MODE=${2:?missing --mode value}; shift 2 ;;
		--delay) SWITCH_DELAY_SEC=${2:?missing --delay value}; shift 2 ;;
		--rootfs) ROOTFS_SRC=${2:?missing --rootfs value}; shift 2 ;;
		--dry-run) DRY_RUN=1; shift ;;
		-h|--help) usage; exit 0 ;;
		*) echo "ckb01-sdx55-upgrade: unknown option: $1" >&2; usage >&2; exit 64 ;;
	esac
done

fail() { printf 'ckb01-sdx55-upgrade: ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf 'ckb01-sdx55-upgrade: %s\n' "$*"; }

[ "$(id -u)" = 0 ] || fail 'Run as root'
[ "$(cat /tmp/sysinfo/board_name 2>/dev/null || :)" = oppo,ckb01 ] || fail 'Not an OPPO CKB01'

case "$TOTAL_MIB" in
	''|*[!0-9]*) fail "--total-mib must be an integer ($TOTAL_MIB)" ;;
esac
[ "$TOTAL_MIB" -ge 80 ] && [ "$TOTAL_MIB" -le 120 ] || fail '--total-mib must be between 80 and 120 to fit SDX55 /data safely'

case "$MODE" in
	dual_lun|single_lun_timed|ram_only) ;;
	*) fail "Unsupported --mode: $MODE" ;;
esac

for cmd in ckb01-oem mkfs.ext4 e2fsck sfdisk tar gzip dd hexdump awk sed sha256sum du df mktemp mksquashfs; do
	command -v "$cmd" >/dev/null 2>&1 || fail "Missing required command: $cmd"
done

if [ -z "$FIT_PATH" ]; then
	if [ -f /boot/uimage-initramfs.itb ]; then
		FIT_PATH=/boot/uimage-initramfs.itb
	elif [ -f /boot/uImage-initramfs.itb ]; then
		FIT_PATH=/boot/uImage-initramfs.itb
	else
		fail 'No FIT found at /boot/uimage-initramfs.itb; mount AIR5BOOT at /boot or pass --fit'
	fi
fi
FIT_PATH=$(readlink -f "$FIT_PATH")
[ -f "$FIT_PATH" ] || fail "FIT file not found: $FIT_PATH"
[ "$(hexdump -n 4 -e '4/1 "%02x"' "$FIT_PATH")" = d00dfeed ] || fail "Invalid FIT magic in $FIT_PATH"
fit_size=$(wc -c <"$FIT_PATH")
[ "$fit_size" -gt 0 ] && [ "$fit_size" -lt 35000000 ] || fail "FIT size ($fit_size bytes) exceeds 35 MiB ipqimage.bin limit"
fit_sha256=$(sha256sum "$FIT_PATH" | awk '{print $1}')

# Guard against running directly off SDX55's own virtual File-Stor Gadget AIR5ROOT.
. /lib/functions/ckb01-block.sh
root_dev=$(ckb01_root_device)
if [ "$ROOTFS_SRC" = / ]; then
	case "$root_dev" in
		/dev/sd[a-z]2)
			root_part=${root_dev##*/}
			root_disk=$(basename "$(readlink -f "/sys/class/block/$root_part/..")")
			disk_model=$(cat "/sys/class/block/$root_disk/device/model" 2>/dev/null || :)
			case "$disk_model" in
				*'File-Stor Gadget'*)
					fail "Booted from SDX55 virtual disk ($root_dev / $disk_model); boot from an external boot+root USB drive to upgrade SDX55 safely"
					;;
			esac
			;;
		*)
			fail "Root filesystem is $root_dev (expected external /dev/sd*2 boot+root); pass --rootfs DIR if testing from RAM"
			;;
	esac
fi

kver=$(uname -r)
[ -f "$ROOTFS_SRC/etc/openwrt_release" ] || fail "Missing $ROOTFS_SRC/etc/openwrt_release"
[ -x "$ROOTFS_SRC/sbin/init" ] || fail "Missing executable $ROOTFS_SRC/sbin/init"
[ -d "$ROOTFS_SRC/lib/modules/$kver" ] || fail "Missing matching kernel modules $ROOTFS_SRC/lib/modules/$kver"
acl_file="$ROOTFS_SRC/usr/share/acl.d/wpad_acl.json"
[ -f "$acl_file" ] || fail "Missing $acl_file"
acl_ug=$(ls -ln "$acl_file" | awk '{print $3 ":" $4}')
[ "$acl_ug" = "0:0" ] || fail "$acl_file owner is $acl_ug (must be 0:0)"

mkdir /tmp/ckb01-sdx55-upgrade.lock 2>/dev/null || fail 'Another upgrade is already running'
WORK=""
cleanup() {
	[ -n "$WORK" ] && rm -rf "$WORK" >/dev/null 2>&1 || true
	rmdir /tmp/ckb01-sdx55-upgrade.lock >/dev/null 2>&1 || true
}
trap cleanup EXIT

# Choose staging directory with >= 300 MiB free (external USB ext4 / has gigabytes free; /tmp is ~200M tmpfs).
root_free_mb=$(df -Pm "$ROOTFS_SRC" | awk 'NR==2 {print $4}')
tmp_free_mb=$(df -Pm /tmp | awk 'NR==2 {print $4}')
if [ "$root_free_mb" -ge 320 ]; then
	if [ -d /overlay/upper ]; then
        WORK=$(mktemp -d "/overlay/.sdx55-upgrade.XXXXXX")
    else
        WORK=$(mktemp -d "/.sdx55-upgrade.XXXXXX")
    fi
elif [ "$tmp_free_mb" -ge 280 ]; then
	WORK=$(mktemp -d "/tmp/sdx55-upgrade.XXXXXX")
else
	fail "Insufficient staging free space (root=${root_free_mb}M, /tmp=${tmp_free_mb}M; need >=320M on / or 280M on /tmp)"
fi
chmod 700 "$WORK"

log "Using FIT $FIT_PATH ($fit_sha256)"
log "Building ${TOTAL_MIB} MiB AIR5ROOT image from $ROOTFS_SRC in $WORK..."

cat >"$WORK/exclude" <<'EOF'
./proc/*
proc/*
./sys/*
sys/*
./dev/*
dev/*
./tmp/*
tmp/*
./boot/*
boot/*
./mnt/*
mnt/*
./overlay/*
overlay/*
./rom/*
rom/*
./oatptmp/*
oatptmp/*
./lost+found
lost+found
./.sdx55-upgrade.*
.sdx55-upgrade.*
./root/backup-itb/2*
root/backup-itb/2*
./root/backup-itb/sdx55-upgrade-*
root/backup-itb/sdx55-upgrade-*
./root/air5-*
root/air5-*
./root/backup-*
root/backup-*
./overlay/.sdx55-upgrade.*
overlay/.sdx55-upgrade.*
./.sdx55-upgrade.*
.sdx55-upgrade.*
./system.squashfs
system.squashfs
./ckb01-system.conf
ckb01-system.conf
./root/efs-ls
root/efs-ls
./root/--help
root/--help
./etc/air5_nand_persist_test
etc/air5_nand_persist_test
EOF

mkdir -p "$WORK/rootfs"
tar -cf - -C "$ROOTFS_SRC" -X "$WORK/exclude" . | tar -xf - -C "$WORK/rootfs"
for d in proc sys dev tmp boot mnt overlay rom; do
	mkdir -p "$WORK/rootfs/$d"
done
chmod 1777 "$WORK/rootfs/tmp"
[ -e "$WORK/rootfs/dev/console" ] || mknod -m 600 "$WORK/rootfs/dev/console" c 5 1
[ -e "$WORK/rootfs/dev/null" ] || mknod -m 666 "$WORK/rootfs/dev/null" c 1 3

if [ "$ROOTFS_SRC" = / ] && [ -f /etc/ckb01-modem/sms.db ]; then
 command -v ckb01-sms-backup >/dev/null || fail 'SMS database exists but backup helper is missing'
 rm -f "$WORK/rootfs/etc/ckb01-modem/sms.db" "$WORK/rootfs/etc/ckb01-modem/sms.db-wal" "$WORK/rootfs/etc/ckb01-modem/sms.db-shm"
 ckb01-sms-backup "$WORK/rootfs/etc/ckb01-modem"
fi

rootfs_mb=$(du -sm "$WORK/rootfs" | awk '{print $1}')
p2_mib=$((TOTAL_MIB - 2))
[ -s "$WORK/rootfs/usr/share/ckb01-system/build-id" ] || fail 'Missing system build ID; boot a matching compressed-system USB build first'
mkdir -p "$WORK/carrier/upper" "$WORK/carrier/work"
chmod 755 "$WORK/carrier/upper"
chmod 700 "$WORK/carrier/work"
mksquashfs "$WORK/rootfs" "$WORK/carrier/system.squashfs" -noappend -comp xz -processors 2 >/dev/null
chmod 600 "$WORK/carrier/system.squashfs"
sq_sha=$(sha256sum "$WORK/carrier/system.squashfs" | awk '{print $1}')
sq_bytes=$(wc -c <"$WORK/carrier/system.squashfs")
[ "$sq_bytes" -lt $(((p2_mib - 16) * 1048576)) ] || fail 'Compressed system leaves less than 16 MiB for metadata and writable data'
build_id=$(cat "$WORK/rootfs/usr/share/ckb01-system/build-id")
printf 'FORMAT=ckb01-squashfs-v1\nBUILD_ID=%s\nKERNEL_RELEASE=%s\nSYSTEM_SHA256=%s\n' "$build_id" "$kver" "$sq_sha" > "$WORK/carrier/ckb01-system.conf"
p2_sectors=$((p2_mib * 2048))
total_sectors=$((TOTAL_MIB * 2048))
dd if=/dev/zero of="$WORK/part2.ext4" bs=512 count=1 seek=$((p2_sectors - 1)) >/dev/null 2>&1
mkfs.ext4 -F -L AIR5ROOT -O ^has_journal -m 1 -N 16384 -E discard -d "$WORK/carrier" "$WORK/part2.ext4" >/dev/null
e2fsck -f -n "$WORK/part2.ext4" >/dev/null

dd if=/dev/zero of="$WORK/air5-rw.img" bs=512 count=1 seek=$((total_sectors - 1)) >/dev/null 2>&1
dd if="$WORK/part2.ext4" of="$WORK/air5-rw.img" bs=1048576 seek=2 conv=notrunc >/dev/null 2>&1
sfdisk --no-reread "$WORK/air5-rw.img" >/dev/null <<EOF
label: dos
unit: sectors

$WORK/air5-rw.img1 : start=2048, size=2048, type=83
$WORK/air5-rw.img2 : start=4096, size=$p2_sectors, type=83
EOF
sfdisk --verify "$WORK/air5-rw.img" >/dev/null

raw_sha256=$(sha256sum "$WORK/air5-rw.img" | awk '{print $1}')
gzip -c "$WORK/air5-rw.img" >"$WORK/air5-rw.img.gz"
gz_bytes=$(wc -c <"$WORK/air5-rw.img.gz")
log "Built air5-rw.img (${TOTAL_MIB} MiB raw sha256=$raw_sha256, gz=${gz_bytes} bytes, rootfs=${rootfs_mb} MiB)"

# Prepare SDX55 control files locally in $WORK/sdx55
mkdir -p "$WORK/sdx55"
cat >"$WORK/sdx55/mode.conf" <<EOF
# SDX55 virtual USB mode policy for OpenWrt Route A
# MODE: dual_lun | single_lun_timed | ram_only | debug
MODE=$MODE
SWITCH_DELAY_SEC=$SWITCH_DELAY_SEC
RW_IMG=/data/air5-openwrt/air5-rw.img
BOOT_IMG=/oatptmp/ipqimage.bin
EOF

cat >"$WORK/sdx55/usb_func_switch" <<'EOF'
#!/bin/sh
USB_GPIO=92
NOTIFY_GPIO=105
usb_func="$1"
CONF=/data/air5-openwrt/mode.conf
G=/sys/kernel/config/usb_gadget/g1
F="$G/functions/mass_storage.0"

MODE=dual_lun
SWITCH_DELAY_SEC=12
RW_IMG=/data/air5-openwrt/air5-rw.img
BOOT_IMG=/oatptmp/ipqimage.bin
[ -r "$CONF" ] && . "$CONF"
[ -e "$BOOT_IMG" ] || BOOT_IMG=/run/ipqimage.bin

ensure_gpio_out() {
	n="$1"
	[ -e "/sys/class/gpio/gpio${n}/value" ] || {
		echo "$n" >/sys/class/gpio/export 2>/dev/null || true
		echo out >"/sys/class/gpio/gpio${n}/direction" 2>/dev/null || true
	}
}

ensure_gpio_out "$USB_GPIO"
ensure_gpio_out "$NOTIFY_GPIO"

clear_luns() {
	echo "" >"$G/UDC" 2>/dev/null || true
	[ -e "$F/lun.0/file" ] && echo "" >"$F/lun.0/file" 2>/dev/null || true
	[ -e "$F/lun.1/file" ] && echo "" >"$F/lun.1/file" 2>/dev/null || true
	rmdir "$F/lun.1" 2>/dev/null || true
}

wait_udc_bound() {
	w=0
	while [ "$w" -lt 10 ]; do
		[ -n "$(cat "$G/UDC" 2>/dev/null)" ] && return 0
		sleep 1
		w=$((w + 1))
	done
	return 0
}

if [ "$usb_func" = "debug" ]; then
	echo "Change usb to debug interface"
	clear_luns
	/sbin/usb_composition 901D n n y y >/dev/null 2>&1
	wait_udc_bound
	systemctl start adbd >/dev/null 2>&1 || true
	echo 0 >"/sys/class/gpio/gpio${USB_GPIO}/value"
	exit 0
fi

if [ "$usb_func" = "udisk" ]; then
	if [ "$MODE" = "debug" ]; then
		exec "$0" debug
	fi

	echo "Change usb to USB Storage (mode=$MODE)"
	echo 1 >"/sys/class/gpio/gpio${USB_GPIO}/value"
	systemctl stop adbd >/dev/null 2>&1 || true

	clear_luns
	echo 1 >"$F/lun.0/ro"
	echo 0 >"$F/lun.0/cdrom"
	echo 1 >"$F/lun.0/removable"
	echo "$BOOT_IMG" >"$F/lun.0/file"

	if [ "$MODE" = "dual_lun" ] && [ -f "$RW_IMG" ]; then
		if mkdir "$F/lun.1" 2>/dev/null; then
			echo 0 >"$F/lun.1/ro"
			echo 0 >"$F/lun.1/cdrom"
			echo 1 >"$F/lun.1/removable"
			echo "$RW_IMG" >"$F/lun.1/file"
		fi
	fi

	/sbin/usb_composition F000 n n y y >/dev/null 2>&1
	wait_udc_bound
	sleep 1
	echo 1 >"/sys/class/gpio/gpio${NOTIFY_GPIO}/value"

	if [ "$MODE" = "single_lun_timed" ] && [ -f "$RW_IMG" ]; then
		(
			sleep "${SWITCH_DELAY_SEC:-12}"
			echo "" >"$F/lun.0/file" 2>/dev/null || true
			echo 0 >"$F/lun.0/ro"
			echo 0 >"$F/lun.0/cdrom"
			echo 1 >"$F/lun.0/removable"
			echo "$RW_IMG" >"$F/lun.0/file"
		) >/dev/null 2>&1 &
	fi
fi
EOF

cat >"$WORK/sdx55/usb_mode_switch.sh" <<'EOF'
#!/bin/sh
flag_gpio=104
last_value=2
curren_state="default"
stage2_latch=0
CONF=/data/air5-openwrt/mode.conf
DEBUG_FLAG="/tmp/.usb_debug"
DEBUG_DATA_FLAG="/data/air5-openwrt/.usb_debug"

devmem 0x0F168000 32 0

do_power_led_change() {
	/usr/lib/oppo/DFT/led_dft 0 0x001
	/usr/lib/oppo/DFT/led_dft 1 0x000
}

get_mode() {
	MODE=dual_lun
	[ -r "$CONF" ] && . "$CONF"
	if [ -e "$DEBUG_FLAG" ] || [ -e "$DEBUG_DATA_FLAG" ]; then
		MODE=debug
	fi
	echo "$MODE"
}

[ -e "/sys/class/gpio/gpio${flag_gpio}/value" ] || {
	echo "$flag_gpio" >/sys/class/gpio/export
	echo in >"/sys/class/gpio/gpio${flag_gpio}/direction"
}

while :; do
	gpio_value=$(cat "/sys/class/gpio/gpio${flag_gpio}/value" 2>/dev/null || echo 0)
	mode=$(get_mode)

	if [ "$mode" = "debug" ]; then
		if [ "$curren_state" != "debug" ]; then
			/usr/bin/usb_func_switch debug
			curren_state="debug"
			stage2_latch=0
			last_value="$gpio_value"
		fi
		sleep 3
		continue
	fi

	if [ "$gpio_value" = "1" ]; then
		stage2_latch=1
		if [ "$curren_state" != "udisk" ]; then
			/usr/bin/usb_func_switch udisk
			curren_state="udisk"
			do_power_led_change
		fi
		last_value=1
	else
		if [ "$stage2_latch" = "1" ]; then
			# Keep F000 + gpio92=1 active for OpenWrt AIR5ROOT after U-Boot Stage 2
			last_value=0
		elif [ "$last_value" != "0" ]; then
			/usr/bin/usb_func_switch debug
			curren_state="debug"
			last_value=0
		fi
	fi
	sleep 3
done
EOF

if [ "$DRY_RUN" = 1 ]; then
	log "DRY-RUN complete. No changes made to SDX55."
	exit 0
fi

export CKB01_OEM_TIMEOUT=180
stamp=$(date -u +%Y%m%dT%H%M%SZ)-$$
ipq_backup="/root/backup-itb/sdx55-upgrade-$stamp"
mkdir -p "$ipq_backup"

log "Checking SDX55 MHI/OEM reachability and current FIT state..."
cat >"$WORK/sdx_preflight.sh" <<EOF
#!/bin/sh
set -e
[ "\$(cat /sys/devices/soc0/machine 2>/dev/null || :)" = SDXPRAIRIE ]
[ -f /usr/lib/oppo/ipqimage.bin ]
[ -f /usr/lib/oppo/init_ipq_image2.sh ]
avail_data=\$(df -Pm /data | awk 'NR==2 {print \$4}')
avail_tmp=\$(df -Pm /tmp | awk 'NR==2 {print \$4}')
old_rw_mb=0
[ -f /data/air5-openwrt/air5-rw.img ] && old_rw_mb=\$(du -sm /data/air5-openwrt/air5-rw.img | awk '{print \$1}')
mkdir -p /run/air5-fit-chk
mount -t vfat -o ro /usr/lib/oppo/ipqimage.bin /run/air5-fit-chk 2>/dev/null || true
cur_fit_sha=\$(sha256sum /run/air5-fit-chk/uImage-initramfs.itb 2>/dev/null | awk '{print \$1}' || :)
umount /run/air5-fit-chk >/dev/null 2>&1 || true
rmdir /run/air5-fit-chk >/dev/null 2>&1 || true
echo "AVAIL_DATA_MB=\$avail_data AVAIL_TMP_MB=\$avail_tmp OLD_RW_MB=\$old_rw_mb CUR_FIT_SHA=\$cur_fit_sha"
EOF
ckb01-oem push "$WORK/sdx_preflight.sh" /tmp/sdx_preflight.sh
preflight=$(ckb01-oem exec 'sh /tmp/sdx_preflight.sh; rc=$?; rm -f /tmp/sdx_preflight.sh; exit $rc')
log "SDX55 preflight: $preflight"

avail_data=$(printf '%s\n' "$preflight" | sed -n 's/.*AVAIL_DATA_MB=\([0-9]*\).*/\1/p')
avail_tmp=$(printf '%s\n' "$preflight" | sed -n 's/.*AVAIL_TMP_MB=\([0-9]*\).*/\1/p')
old_rw_mb=$(printf '%s\n' "$preflight" | sed -n 's/.*OLD_RW_MB=\([0-9]*\).*/\1/p')
cur_fit_sha=$(printf '%s\n' "$preflight" | sed -n 's/.*CUR_FIT_SHA=\([0-9a-f]*\).*/\1/p')

[ -n "$avail_data" ] && [ -n "$avail_tmp" ] || fail 'Could not parse SDX55 preflight output'
[ "$avail_tmp" -ge 30 ] || fail "SDX55 /tmp free space too low (${avail_tmp}M < 30M)"
effective_data=$((avail_data + ${old_rw_mb:-0}))
[ "$effective_data" -ge "$TOTAL_MIB" ] || fail "Insufficient SDX55 /data capacity (free=${avail_data}M + old_img=${old_rw_mb}M < ${TOTAL_MIB}M)"

# Step 1: Update /usr/lib/oppo/ipqimage.bin if FIT changed
if [ "$cur_fit_sha" = "$fit_sha256" ]; then
	log "SDX55 ipqimage.bin already matches $fit_sha256; skipping FIT rebuild."
else
	[ "$avail_data" -ge 25 ] || fail "SDX55 /data needs >=25 MiB free temporarily to stage FIT (has ${avail_data}M)"
	log "Backing up previous ipqimage.bin to IPQ $ipq_backup/ipqimage.bin.before..."
	ckb01-oem pull /usr/lib/oppo/ipqimage.bin "$ipq_backup/ipqimage.bin.before"
	sha256sum "$ipq_backup/ipqimage.bin.before" >"$ipq_backup/SHA256SUMS"

	log "Pushing new FIT to SDX55 and rebuilding ipqimage.bin via init_ipq_image2.sh..."
	ckb01-oem push "$FIT_PATH" /data/air5-itb-update.itb.part
	cat >"$WORK/sdx_install_fit.sh" <<EOF
#!/bin/sh
set -e
expected=$fit_sha256
[ "\$(sha256sum /data/air5-itb-update.itb.part | awk '{print \$1}')" = "\$expected" ]
for lun in /sys/kernel/config/usb_gadget/g1/functions/mass_storage*/lun*/file; do
	[ ! -w "\$lun" ] || echo "" >"\$lun" || true
done
mv -f /data/air5-itb-update.itb.part /data/uImage-initramfs.itb
sync
trap 'umount /run/air5-fit-chk >/dev/null 2>&1 || true; mount -o remount,ro / >/dev/null 2>&1 || true' EXIT
sh -e /usr/lib/oppo/init_ipq_image2.sh
sync
mkdir -p /run/air5-fit-chk
mount -t vfat -o ro /usr/lib/oppo/ipqimage.bin /run/air5-fit-chk
installed=\$(sha256sum /run/air5-fit-chk/uImage-initramfs.itb | awk '{print \$1}')
umount /run/air5-fit-chk
rmdir /run/air5-fit-chk
[ "\$installed" = "\$expected" ]
echo "FIT_INSTALLED=\$installed"
EOF
	ckb01-oem push "$WORK/sdx_install_fit.sh" /tmp/sdx_install_fit.sh
	ckb01-oem exec 'sh /tmp/sdx_install_fit.sh; rc=$?; rm -f /tmp/sdx_install_fit.sh; exit $rc'
fi

# Step 2: Push and deploy air5-rw.img + USB scripts atomically on SDX55
func_sha=$(sha256sum "$WORK/sdx55/usb_func_switch" | awk '{print $1}')
mode_sha=$(sha256sum "$WORK/sdx55/usb_mode_switch.sh" | awk '{print $1}')

log "Pushing air5-rw.img.gz (${gz_bytes} bytes) and SDX55 scripts..."
ckb01-oem push "$WORK/air5-rw.img.gz" /tmp/air5-rw.img.gz
ckb01-oem push "$WORK/sdx55/mode.conf" /tmp/sdx_mode.conf
ckb01-oem push "$WORK/sdx55/usb_func_switch" /tmp/sdx_usb_func_switch
ckb01-oem push "$WORK/sdx55/usb_mode_switch.sh" /tmp/sdx_usb_mode_switch.sh

cat >"$WORK/sdx_install_rw.sh" <<EOF
#!/bin/sh
set -e
orig_func_sha=18984ecadef68fb55e636026325015337c17e1a101464a2ed190854e2dc505a5
orig_mode_sha=1c3e81dae84f0e2bd93d303d3480bf373701a5c75155693cc254ec9d06fb1452
expected_rw=$raw_sha256
trap 'rm -f /data/air5-openwrt/air5-rw.img.new' EXIT
expected_func=$func_sha
expected_mode=$mode_sha

sh -n /tmp/sdx_mode.conf /tmp/sdx_usb_func_switch /tmp/sdx_usb_mode_switch.sh
[ "\$(sha256sum /tmp/sdx_usb_func_switch | awk '{print \$1}')" = "\$expected_func" ]
[ "\$(sha256sum /tmp/sdx_usb_mode_switch.sh | awk '{print \$1}')" = "\$expected_mode" ]

mkdir -p /data/air5-openwrt/backup-oem
cur_func=\$(sha256sum /usr/bin/usb_func_switch | awk '{print \$1}')
cur_mode=\$(sha256sum /usr/lib/oppo/usb_mode_switch.sh | awk '{print \$1}')
if [ "\$cur_func" = "\$orig_func_sha" ] && [ ! -e /data/air5-openwrt/backup-oem/usb_func_switch ]; then
	cp -a /usr/bin/usb_func_switch /data/air5-openwrt/backup-oem/usb_func_switch
fi
if [ "\$cur_mode" = "\$orig_mode_sha" ] && [ ! -e /data/air5-openwrt/backup-oem/usb_mode_switch.sh ]; then
	cp -a /usr/lib/oppo/usb_mode_switch.sh /data/air5-openwrt/backup-oem/usb_mode_switch.sh
fi

gzip -t /tmp/air5-rw.img.gz
avail_now=\$(df -Pm /data | awk 'NR==2 {print \$4}')
if [ "\$avail_now" -ge $((sq_bytes / 1048576 + 16)) ]; then
	gunzip -c /tmp/air5-rw.img.gz >/data/air5-openwrt/air5-rw.img.new
	[ "\$(sha256sum /data/air5-openwrt/air5-rw.img.new | awk '{print \$1}')" = "\$expected_rw" ]
	mv -f /data/air5-openwrt/air5-rw.img.new /data/air5-openwrt/air5-rw.img
else
	echo 'Insufficient space to stage new system; existing air5-rw.img retained' >&2
	exit 1
fi
rm -f /tmp/air5-rw.img.gz

cp -f /tmp/sdx_mode.conf /data/air5-openwrt/mode.conf
chmod 0644 /data/air5-openwrt/mode.conf

if [ "\$cur_func" != "\$expected_func" ] || [ "\$cur_mode" != "\$expected_mode" ]; then
	mount -o remount,rw /
	trap 'mount -o remount,ro / >/dev/null 2>&1 || true' EXIT
	cp -f /tmp/sdx_usb_func_switch /usr/bin/usb_func_switch.air5-new
	cp -f /tmp/sdx_usb_mode_switch.sh /usr/lib/oppo/usb_mode_switch.sh.air5-new
	chmod 0755 /usr/bin/usb_func_switch.air5-new /usr/lib/oppo/usb_mode_switch.sh.air5-new
	[ "\$(sha256sum /usr/bin/usb_func_switch.air5-new | awk '{print \$1}')" = "\$expected_func" ]
	[ "\$(sha256sum /usr/lib/oppo/usb_mode_switch.sh.air5-new | awk '{print \$1}')" = "\$expected_mode" ]
	mv -f /usr/bin/usb_func_switch.air5-new /usr/bin/usb_func_switch
	mv -f /usr/lib/oppo/usb_mode_switch.sh.air5-new /usr/lib/oppo/usb_mode_switch.sh
	sync
	mount -o remount,ro / || mount -o remount,bind,ro /
	trap - EXIT
fi

rm -f /tmp/sdx_mode.conf /tmp/sdx_usb_func_switch /tmp/sdx_usb_mode_switch.sh
sync
awk '\$2=="/" && \$4 ~ /^ro,/ {ok=1} END {exit !ok}' /proc/mounts
echo "UPGRADE_VERIFIED_NO_REBOOT"
sha256sum /data/air5-openwrt/air5-rw.img /data/air5-openwrt/mode.conf /usr/bin/usb_func_switch /usr/lib/oppo/usb_mode_switch.sh
df -m /data
EOF

ckb01-oem push "$WORK/sdx_install_rw.sh" /tmp/sdx_install_rw.sh
ckb01-oem exec 'sh /tmp/sdx_install_rw.sh 2>&1; rc=$?; rm -f /tmp/sdx_install_rw.sh; exit $rc' | tee "$ipq_backup/upgrade.log"
grep -qx UPGRADE_VERIFIED_NO_REBOOT "$ipq_backup/upgrade.log" || fail 'Missing UPGRADE_VERIFIED_NO_REBOOT confirmation'

log "SDX55 upgrade complete. Logs saved in $ipq_backup."
log "You can now power off, unplug the USB stick, and power on to boot the upgraded NAND system."
