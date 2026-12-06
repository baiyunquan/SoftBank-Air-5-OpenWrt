#!/bin/sh
# Runs on OpenWrt (IPQ807x) to deploy air5-rw.img.gz + SDX55 Route-A scripts over ckb01-oem.
# Usage: ./deploy-from-openwrt.sh <path-to-air5-rw.img.gz> <dir-with-scripts> [expected-raw-img-sha256]
set -eu

IMG_GZ=${1:?usage: $0 <air5-rw.img.gz> <scripts-dir> [expected-raw-sha256]}
SCRIPTS_DIR=${2:?usage: $0 <air5-rw.img.gz> <scripts-dir> [expected-raw-sha256]}
EXPECTED_RAW_SHA=${3:-}

[ -r "$IMG_GZ" ] || { echo "missing $IMG_GZ" >&2; exit 1; }
for f in mode.conf usb_func_switch usb_mode_switch.sh install-on-sdx55.sh; do
    [ -r "$SCRIPTS_DIR/$f" ] || { echo "missing $SCRIPTS_DIR/$f" >&2; exit 1; }
done
command -v ckb01-oem >/dev/null 2>&1 || { echo 'ckb01-oem not found (run on OpenWrt router)' >&2; exit 1; }

echo '[1/4] Checking SDX55 MHI/OEM reachability and /data free space...'
ckb01-oem exec 'uname -a; df -m /data /tmp'

echo '[2/4] Pushing compressed AIR5ROOT disk image to SDX55 /tmp and unpacking into /data/air5-openwrt/...'
ckb01-oem push "$IMG_GZ" /tmp/air5-rw.img.gz
ckb01-oem exec "mkdir -p /data/air5-openwrt && gunzip -c /tmp/air5-rw.img.gz > /data/air5-openwrt/air5-rw.img && rm -f /tmp/air5-rw.img.gz && sync && sha256sum /data/air5-openwrt/air5-rw.img"

if [ -n "$EXPECTED_RAW_SHA" ]; then
    actual_sha=$(ckb01-oem exec 'sha256sum /data/air5-openwrt/air5-rw.img | awk "{print \$1}"' | tr -d '\r\n')
    [ "$actual_sha" = "$EXPECTED_RAW_SHA" ] || {
        echo "air5-rw.img SHA256 mismatch: got $actual_sha expected $EXPECTED_RAW_SHA" >&2
        exit 1
    }
fi

echo '[3/4] Pushing mode.conf, USB scripts, and installer to SDX55...'
ckb01-oem push "$SCRIPTS_DIR/mode.conf" /tmp/sdx_mode.conf
ckb01-oem push "$SCRIPTS_DIR/usb_func_switch" /tmp/sdx_usb_func_switch
ckb01-oem push "$SCRIPTS_DIR/usb_mode_switch.sh" /tmp/sdx_usb_mode_switch.sh
ckb01-oem push "$SCRIPTS_DIR/install-on-sdx55.sh" /tmp/sdx_install.sh

echo '[4/4] Installing atomically on SDX55...'
ckb01-oem exec 'sh /tmp/sdx_install.sh; rc=$?; rm -f /tmp/sdx_install.sh; exit $rc'
echo 'Done. Power-cycle the Air 5 without external USB to verify persistent /dev/sd*2 AIR5ROOT boot.'
