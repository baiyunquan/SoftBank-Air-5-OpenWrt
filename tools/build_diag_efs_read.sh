#!/bin/sh
# Local, reproducible cross-build using existing project/workstation toolchains.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
arm_tc=${ARM_TOOLCHAIN:-$root/uboot-qsdk12.5-build/staging_dir/toolchain-arm_cortex-a7_gcc-5.2.0_musl-1.1.16_eabi}
cc64=${AARCH64_CC:-/home/liaic/Documents/jetson/l4t-gcc/bin/aarch64-linux-gnu-gcc}
export STAGING_DIR="$root/uboot-qsdk12.5-build/staging_dir"
"$arm_tc/bin/arm-openwrt-linux-muslgnueabi-gcc" --sysroot="$arm_tc" \
    -static -s -O2 -Wall -Wextra -Werror -Wformat=2 -pthread \
    "$root/tools/diag_efs_read.c" -o "$root/tools/diag_efs_read-armv7"
"$cc64" -static -s -O2 -Wall -Wextra -Werror -Wformat=2 -pthread \
    "$root/tools/diag_efs_read.c" -o "$root/tools/diag_efs_read-aarch64"
file "$root/tools/diag_efs_read-armv7" "$root/tools/diag_efs_read-aarch64"
sha256sum "$root/tools/diag_efs_read.c" "$root/tools/diag_efs_read-armv7" "$root/tools/diag_efs_read-aarch64"
