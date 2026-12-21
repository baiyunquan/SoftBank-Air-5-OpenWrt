#!/bin/sh
# Called before procd, with the AIR5ROOT ext4 carrier mounted at $1.
ckb01_system_cleanup() {
	umount -l "$1/rom" 2>/dev/null || true
	umount -l "$1/overlay" 2>/dev/null || true
	umount "$1" 2>/dev/null || true
	umount "${CKB01_ROM:-/ckb01-rom}" 2>/dev/null || true
	umount "${CKB01_STORE:-/ckb01-storage}" 2>/dev/null || true
}

ckb01_system_mount() {
	local newroot="$1" store="${CKB01_STORE:-/ckb01-storage}" rom="${CKB01_ROM:-/ckb01-rom}"
	local format build_id expected hash actual device numbers name
	format=$(sed -n 's/^FORMAT=//p' "$newroot/ckb01-system.conf")
	build_id=$(sed -n 's/^BUILD_ID=//p' "$newroot/ckb01-system.conf")
	expected=$(cat "${CKB01_BOOT_ID_FILE:-/usr/share/ckb01-system/build-id}" 2>/dev/null)
	[ "$format" = ckb01-squashfs-v1 ] && [ -n "$expected" ] && [ "$build_id" = "$expected" ] || return 1
	[ "$(sed -n 's/^KERNEL_RELEASE=//p' "$newroot/ckb01-system.conf")" = "$(uname -r)" ] || return 1
	hash=$(sed -n 's/^SYSTEM_SHA256=//p' "$newroot/ckb01-system.conf")
	actual=$(sha256sum "$newroot/system.squashfs" | cut -d ' ' -f1) || return 1
	[ -n "$hash" ] && [ "$actual" = "$hash" ] || return 1
	[ -d "$newroot/upper" ] && [ ! -L "$newroot/upper" ] || return 1
	[ -d "$newroot/work" ] && [ ! -L "$newroot/work" ] || return 1
	mkdir -p "$store" "$rom"
	mount --move "$newroot" "$store" || return 1
	if [ -r /sys/class/misc/loop-control/dev ] && [ ! -c /dev/loop-control ]; then
		numbers=$(cat /sys/class/misc/loop-control/dev)
		mknod /dev/loop-control c "${numbers%:*}" "${numbers#*:}"
	fi
	for device in /sys/class/block/loop*; do
		[ -r "$device/dev" ] || continue
		name=${device##*/}
		numbers=$(cat "$device/dev")
		[ -b "/dev/$name" ] || mknod "/dev/$name" b "${numbers%:*}" "${numbers#*:}"
	done
	# loop is built into the CKB01 kernel; no late module-loading dependency.
	mount -t squashfs -o loop,ro "$store/system.squashfs" "$rom" || return 1
	[ -x "$rom/sbin/init" ] && [ -f "$rom/etc/openwrt_release" ] &&
		[ -d "$rom/lib/modules/$(uname -r)" ] &&
		[ "$(cat "$rom/usr/share/ckb01-system/build-id")" = "$expected" ] || return 1
	mount -t overlay overlay -o "lowerdir=$rom,upperdir=$store/upper,workdir=$store/work" "$newroot" || return 1
	mkdir -p "$newroot/rom" "$newroot/overlay"
	mount --move "$rom" "$newroot/rom" || return 1
	mount --move "$store" "$newroot/overlay" || return 1
}
