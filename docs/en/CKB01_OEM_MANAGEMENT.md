# CKB01: Managing OEM SDX55 Linux from OpenWrt

This feature is provided by `ckb01-oem-tools` and installed by default in CKB01 images. SDX55 still runs its own OEM Linux; logging into OpenWrt via SSH gives you an IPQ root shell, while the tools below access modem root over the MHI management network.

## Modem Commands and File Transfer

```sh
ckb01-oem status
ckb01-oem network
ckb01-oem exec 'id; uname -a; cat /sys/devices/soc0/machine'
ckb01-oem exec 'uname -a > /tmp/air5-module-info.txt'
ckb01-oem pull /tmp/air5-module-info.txt /tmp/air5-module-info.txt
ckb01-oem push /tmp/air5-module-info.txt /tmp/air5-module-info-copy.txt
```

`exec` accepts **a single shell command string** and returns SDX55 stdout, stderr, and exit code. Commands execute in the modem root context. File operation argument order is `pull <remote> <local>` and `push <local> <remote>`.

The OEM-compatible interface is also retained:

```sh
oatprsync -e 169.254.10.2 'uname -a > /tmp/module.txt'
oatprsync -g 169.254.10.2 /tmp/module.txt /tmp/module.txt
```

Raw `-e` does not directly retrieve command output, so prefer `ckb01-oem exec` for daily use. Proxy commands use TCP21666/cmdagentd; file transfers use TCP20208/oatprsyncd.

The default timeout is 30 seconds per proxy call and can be explicitly adjusted:

```sh
CKB01_OEM_TIMEOUT=120 ckb01-oem exec '你的耗时命令'
```

Transfer timeouts or Ctrl-C do not guarantee that the remote command stops; the tool does not automatically replay commands. When no exit code is obtained, it reports the `/tmp/ckb01-oem.*` evidence location on the modem. Use `pull`/`push` directly for large files instead of generating another temporary output via `exec`.

## ADB: Enable, Shell Access, and Restore

```sh
ckb01-adb enable
ckb01-adb status
ckb01-adb shell
ckb01-adb shell 'id; uname -a'
ckb01-adb pull /tmp/air5-module-info.txt /tmp/adb-module-info.txt
ckb01-adb push /tmp/adb-module-info.txt /tmp/adb-module-info-copy.txt
ckb01-adb disable
```

`shell`/`pull`/`push` invoke `enable` on demand. OEM `adbd` listens on TCP at the modem management address `169.254.10.2:5555`, and the standard `adb` client on OpenWrt handles the connection. It provides a modem Linux shell without relying on USB enumeration or DIAG nodes.

`enable` behavior:

1. Discovers IP_SW0 by board model and PCI parent device and assigns 169.254.10.1/24; no need to wait for QMI, IP_HW0, or SIM data connectivity.
2. Verifies SDXPRAIRIE/ARMv7/root identity via the OEM command proxy.
3. Uploads the control script and ARMv7 property library to `/tmp/ckb01-adb` on the modem. Upload writes to a temporary file and renames it to avoid truncating a shared library currently mapped by `adbd`.
4. On first enable, records whether the original `adbd` service is running and the direction/value of GPIO92; pauses the original service and starts the **unmodified OEM** `/sbin/adbd` with `LD_PRELOAD`.
5. The property library only returns 5555 for `service.adb.tcp.port` while preserving OEM default behavior for all other `property_get` calls. OEM `property_set` is a no-op, so standard `adb tcpip` cannot enable TCP.
6. Connects and displays modem `id`/`uname`. Repeated `enable` reuses the same process and initial snapshot; if the running payload version differs from the new file, it requires running `disable` before `enable`.

`disable` only terminates the temporary `adbd` carrying this tool's `LD_PRELOAD` marker with matching PID/exe, then restores the original service and GPIO92 according to the snapshot. Since OEM `/etc/launch_adbd` itself sets GPIO92 to 1, the previously recorded GPIO state is restored after restarting the service. It does not alter GPIO104/105, does not automatically change USB composition, and does not modify systemd enable state.

ADB **does not auto-start when OpenWrt boots**. After a modem reboot or power cycle, `/tmp` is cleared and OEM startup services run as normal; simply run `enable` again. When OpenWrt reboots alone without the modem rebooting, the initial snapshot on the modem remains usable.

This feature does not automatically perform EDL, reboot, MHI reset, SIM unlock, NV, or flash modifications. Commands manually entered by the user in the root shell execute with normal shell semantics.

## Using from a Computer

Interactive shell:

```sh
ssh -t root@192.168.5.1 ckb01-adb shell
```

To use ADB from a computer, run `enable` on OpenWrt first, then set up an SSH tunnel:

```sh
ssh -N -L 127.0.0.1:15555:169.254.10.2:5555 root@192.168.5.1
# In another terminal on the computer
adb connect 127.0.0.1:15555
adb -s 127.0.0.1:15555 shell
```

## Runtime Libraries, Provenance, and Rebuilding

- OEM AArch64 clients and legacy musl/OpenSSL/C++/RPC dependencies reside in `/usr/lib/ckb01-oem/runtime`; `/usr/bin/oatprsync` explicitly invokes this private loader without replacing OpenWrt's global libraries.
- The closure includes all `DT_NEEDED` dependencies of the OEM ELFs, plus `libz.so` loaded via `dlopen` by `libconfigapi`.
- Contains no ART, SIM/NV, IMEI, passwords, or per-device configuration files.
- OpenWrt native package dependencies: `ckb01-modem`, `adb`, `coreutils-timeout`, `jsonfilter`, `ip-full`, and dependencies resolved by the build system. The actual binary path of `coreutils-timeout` is `/usr/libexec/timeout-coreutils`; see [upstream package definition](https://github.com/openwrt/packages/blob/master/utils/coreutils/Makefile).
- The OEM runtime library SHA256 manifest is installed at `/usr/share/ckb01-oem/runtime-provenance.json`; the ARMv7 payload manifest is in `adb-payload.json` in the same directory.
- The 13 OEM runtime files in this version were taken on 2026-10-21 from the current device's IPQ system (Linux 4.4.60, 2023-04-01 firmware) and verified file-by-file against on-device SHA256. Libraries from older local backups differ in version and are not mixed with the current client.

To re-collect dependencies from a local OEM IPQ backup:

```sh
python3 scripts/ckb01-oem-bundle.py --source-root /path/to/extracted_root \
  --source-label '固件版本与提取日期'
```

Recompiling the ARMv7 property library requires host `clang`/`lld`:

```sh
sh packages/ckb01-oem-tools/payload/build.sh
```

If the output changes, update both SHA256 and size in `payload/provenance.json` and re-record its hardware acceptance status. The ARMv7 library is for SDX55 loading only; it cannot be compiled with the IPQ AArch64 toolchain instead. The package disables automatic stripping to preserve OEM hashes and avoid running AArch64 strip on the ARMv7 payload.

## Status and Troubleshooting

```sh
ckb01-modem discover
ckb01-oem status
ckb01-adb status
ckb01-oem exec 'cat /tmp/ckb01-adb/adbd.log'
ckb01-diag /tmp/air5-diag.tar.gz
```

- `ok=false` in `discover` may simply mean QMI/data interfaces are not ready yet; as long as the management interface exists, this tool can establish the modem management path.
- When IP_SW0 does not exist, the tool exits with an error rather than triggering a reset or applying parameters for another board model.
- When the proxy service is unreachable, preserve logs and inspect the management link first; do not automatically reboot the modem.
- If an `adbd` process is found that is neither managed by this tool nor part of the original `adbd` service, it will not be forcibly killed.
- The remote staged recovery script can be invoked manually from an OEM IPQ environment: `oatprsync -e 169.254.10.2 '/bin/sh /tmp/ckb01-adb/control.sh stop'`. Once the modem reboots and `/tmp` is cleared, this script no longer exists and the OEM service is restored by normal startup.

`ckb01-diag` only collects local management discovery and payload info and does not automatically enable ADB.

## Installing the Userspace Overlay on Existing OpenWrt

A complete new image installs all dependencies automatically. If using a standalone `ckb01-oem-management-overlay.tar.gz`, it contains the OEM runtime, control scripts, and ARMv7 payload, and **does not include OpenWrt native packages such as adb/timeout**. Existing systems should already have `ckb01-modem`, then install the remaining packages from a feed matching the running firmware:

```sh
apk add adb coreutils-timeout jsonfilter ip-full
mkdir -p /tmp/ckb01-oem-install
tar -xzf /tmp/ckb01-oem-management-overlay.tar.gz -C /tmp/ckb01-oem-install
sh /tmp/ckb01-oem-install/install.sh
```

Firmware using `opkg` uses the corresponding `opkg install`. The install script first checks the CKB01 board model, dependencies, and archive file digests, exiting if dependencies are missing without writing a half-installed toolset into an incomplete environment. Installation itself does not enable modem ADB. An overlay installation on a RAM root is lost when the host reboots; persistent root or a new firmware containing this package preserves the tools.

To generate the overlay package on the build computer:

```sh
python3 scripts/ckb01-oem-bundle.py --overlay /path/to/ckb01-oem-management-overlay.tar.gz
```

## Acceptance Boundaries

The property library previously obtained a TCP ADB ARMv7 root shell on this device's SDX55; that record demonstrates the feasibility of the payload. Newly added firmware packages, command output wrappers, and the full enable/restore workflow still require acceptance testing after booting a new OpenWrt build containing this change on hardware; prior ad-hoc experiments cannot be treated as proof that the new firmware has passed. CI checks actual initramfs contents and immutable runtime hashes, emitting warnings only on failure while continuing to upload raw ITB, available IMG, and logs.

## PCIe DIAG and EFS

Added `ckb01-diag-efs`, which enables the modem's OEM PCIe routing by default via the S97 service; supports `status`, `enable`, `disable`, and read-only EFS `ls/stat/pull/backup`. See the [DIAG/EFS documentation](CKB01_DIAG_EFS.md) for specific commands, exit recovery, and on-device test records. The existing `ckb01-diag` remains a passive collection entry point and does not enable DIAG.
