#!/usr/bin/env bash
# Build real host ubus libraries and console for integration tests.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
cache=${AIR5_HOST_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/air5-console-host}
mkdir -p "$cache"
prefix=$cache/native
log=$cache/build.log
if [[ ! -f "$prefix/include/libubus.h" ]]; then
  for item in 'libubox 2026.11.27~18441876 b15dc54edfd8451eae3cc64f17b58c0a534d02fcf0fdc40b885a92b86cc36702' 'ubus 2026.10.28~db20eff5 6c877039f5e57429c964848332636439ed1b34b2e9445e51c5ec8e290dab8d0a'; do
    read -r name version sha <<< "$item"
    archive=$cache/$name.tar.zst
    [[ -f "$archive" ]] || curl -fsSL --retry 2 --max-time 60 "https://sources.openwrt.org/$name-$version.tar.zst" -o "$archive"
    printf '%s  %s\n' "$sha" "$archive" | sha256sum -c - >&2
    tar -xf "$archive" -C "$cache"
    cmake -S "$cache/$name-$version" -B "$cache/$name-build" -DBUILD_LUA=OFF -DBUILD_EXAMPLES=OFF -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_PREFIX_PATH="$prefix" >> "$log" 2>&1
    cmake --build "$cache/$name-build" -j4 >> "$log" 2>&1
    # This pinned libubox's relative INSTALL expects its generated pc in source.
    if [[ "$name" = libubox ]]; then cp "$cache/libubox-build/libubox.pc" "$cache/$name-$version/libubox.pc"; fi
    cmake --install "$cache/$name-build" >> "$log" 2>&1
  done
fi
src=$repo/packages/ckb01-modem
read -r -a flags <<< "$(pkg-config --cflags --libs qmi-glib qrtr-glib gio-unix-2.0 json-c sqlite3)"
cc -std=c11 -D_GNU_SOURCE -O1 -g -Wall -Wextra -Werror \
  -I"$prefix/include" -I"$src/console" -I"$src/src" \
  "$src/console/daemon.c" "$src/console/qmi.c" \
  "$src/console/sms.c" "$src/console/store.c" "$src/console/wire.c" "$src/console/metrics.c" \
  "$src/console/vendor/pdu.c" "$src/console/vendor/ucs2_to_utf8.c" \
  "$src/src/codec.c" "$src/src/discovery.c" "$src/src/transport.c" \
  "${flags[@]}" -L"$prefix/lib" -Wl,-rpath,"$prefix/lib" -lubus -lubox -lblobmsg_json \
  -o "$cache/ckb01-modemd"
printf '%s\n' "$cache/ckb01-modemd"
