#!/bin/bash
# Private mount namespace only. Never bind host /sys, /proc or a service socket.
set -euo pipefail
root=$1 installer=$2 feed=$3 sdk=$4 qemu=$5
[[ $root == /* && $root != / && -x $root/usr/bin/apk && -f $installer ]]
mount --make-rprivate /
mkdir -p "$root/dev" "$root/tmp"
mount -t tmpfs -o mode=755 tmpfs "$root/dev"
mount -t tmpfs -o mode=1777 tmpfs "$root/tmp"
trap 'umount -R "$root/tmp"; umount -R "$root/dev"' EXIT
for device in null zero random urandom; do
  touch "$root/dev/$device"
  mount --bind "/dev/$device" "$root/dev/$device"
done
mkdir -p "$root/tmp/ckb01-build/bin"
cp "$qemu" "$root/tmp/ckb01-build/qemu-aarch64-static"
cp "$installer" "$root/tmp/ckb01-build/install.sh"
# Child executables need the CI host's aarch64 binfmt interpreter. The
# workflow enables it before the image hook; its absence is a hard install
# error, not an excuse to bypass the ARM64 installation test.
cat > "$root/tmp/ckb01-build/bin/apk" <<'EOF'
#!/bin/sh
if [ "$1" = add ]; then
  shift
  set -- add --no-scripts "$@"
fi
exec /usr/bin/apk --no-network --repositories-file /dev/null "$@"
EOF
chmod 755 "$root/tmp/ckb01-build/bin/apk"
# A resolver file is not required: every download is from the loopback cache.
chroot "$root" /tmp/ckb01-build/qemu-aarch64-static /bin/ash -ec '
 export PATH=/tmp/ckb01-build/bin:/usr/sbin:/usr/bin:/sbin:/bin
 export IPKG_INSTROOT=/ DAEDE_CORE=dae GITHUB_PROXY_PREFIX=""
 export DAEDE_BUILD_FEED="$1" DAEDE_BUILD_SDK="$2"
 # /var points into /tmp on OpenWrt. The private tmpfs hides directories
 # normally created at boot, including the procd service lock directory.
 mkdir -p /var/lock /var/run
 /bin/ash /tmp/ckb01-build/install.sh
 apk info --exists dae luci-app-daede v2ray-geoip v2ray-geosite
 if apk info --exists daed; then exit 1; fi
 test ! -e /usr/bin/daed
 if [ -f /etc/uci-defaults/90-luci-app-daede-init ]; then
   /etc/uci-defaults/90-luci-app-daede-init
   rm /etc/uci-defaults/90-luci-app-daede-init
 fi
 uci set daede.config.active_backend=dae
 uci set dae.config.enabled=0
 uci commit daede
 uci commit dae
 /etc/init.d/dae enable
 /usr/bin/dae --version || /usr/bin/dae version
 DAE_LOCATION_ASSET=/usr/share/v2ray /usr/bin/dae validate -c /etc/dae/example.dae
 apk info > /usr/share/ckb01-daede-packages.txt
' ckb01-daede "$feed" "$sdk"
