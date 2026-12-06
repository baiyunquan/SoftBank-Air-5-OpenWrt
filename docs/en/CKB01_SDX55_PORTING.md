# CKB01 SDX55 / China Unicom Adaptation

## Current Status

This is a driver and dial-up candidate build. Acceptance across the four items—build, OpenWrt control path, LTE data, and n78 data—is recorded separately; a successful build or the presence of n78 in the CU XML must not be used as a substitute for on-device network registration evidence.

- Pinned OpenWrt: `a0d3cabc052f9c3c19a0abe2b2633195f703bccc`.
- `ckb01-sdx55` is selected only when board model is `oppo,ckb01` + PCI `17cb:0306/17cb:010c`.
- DIAG 4/5, QMI 14/15, QMI1 16/17, IPCR 20/21, IP_SW0 46/47, IP_HW0 100/101.
- Uses the OEM 291 14-slot event layout with normal RX consumed by mainline core and continues to use `mhi_net`; software 64 elements, HW UL 512 / DL 1024, 32-bit DMA, 60-second control timeout. Fixed no-M3, automatic recovery/reset disabled for CKB01; does not download baseband/SBL from host and does not actively enter EDL. See [CKB01_MHI_MAINLINE.md](CKB01_MHI_MAINLINE.md) for configuration, provenance, and acceptance boundaries.
- Discovers interfaces by PCI parent device and channel with a 120-second asynchronous wait. IP_SW0 management address is 169.254.10.1/24; modem is 169.254.10.2.
- LAN1 is wired WAN (metric 20); LAN2 and Wi-Fi are LAN at 192.168.5.1. Cellular uses metric 10, APN `3gnet`, and no authentication.
- `network.cellular.auto=0` prevents premature dial-up; management ping/RPC, QMI14 DMS, and QRTR DMS are probed independently, and explicit `ifup` is run only after all three pass. Until then, IP_HW0 stays DOWN and unprepared.

## Queries and Data

```
ckb01-modem discover
ckb01-modem status
ckb01-modem probe > /tmp/baseline.json
ckb01-modem probe --transport-only
# QRTR dynamic discovery node, for cross-validation or OEM debug environment:
ckb01-modem --device qrtr probe
```

Default control channel is 14/15, coordinated via `qmi-proxy`; WDS is held by a foreground netifd child process, diagnostics use an independent client, and write operations use a mutex lock. Raw responses, libqmi decodes, and specific errors are saved to `/tmp/ckb01-modem.jsonl`; an unsupported message does not indicate overall modem failure. Collected together with `ckb01-diag`.

**PCIe endpoint type=3/interface=4** has been cross-confirmed on this device using OEM `MHI_UCI_EP_LOOKUP` and QMI14 WDA GET, and the raw response record is installed with the package at `/usr/share/ckb01-modem/endpoint-evidence.json`. Default configuration:

```
uci set network.cellular.endpoint='4'
uci commit network
ifup cellular
```

`ckb01_qmi` first checks the three-path pass record; the session helper performs a WDA GET with endpoint via QMI14 and accepts only raw-IP, no QoS header, and no aggregation in either direction. No other formats are tried, and if readback does not match, the data interface stays DOWN. IPv4/IPv6 use independent WDS clients; clients and data handles are held by the same process, which runs Stop Network, releases CIDs, and brings down IP_HW0 on exit. On IPv6 failure, fallback to IPv4 is permitted only upon an explicit IP-family-unsupported or 3GPP IPv4-only response. Other errors are logged and retried with backoff without triggering an MHI reset. The startup helper does not automatically switch MBNs, attempt SIM unlock, or modify NV.

## LuCI and Mainland China Package Mirrors

Uses official OpenWrt `luci-proto-modemmanager`, `modemmanager`, and `modemmanager-rpcd` to inspect the modem via "Status -> Cellular Network" and configure APN, authentication, and 4G/5G mode under "Network -> Interfaces" with the ModemManager protocol. The existing `cellular` interface continues to use the adapted `ckb01_qmi`; installing the official plugin does not mean the ModemManager data path has passed on-device verification, and both backends must not initiate data connections simultaneously.

As of 2026-12-02, the device has official `luci-proto-modemmanager` 26.335.43354~8a3611e and `modemmanager`/`modemmanager-rpcd` 1.24.0-r16 installed from the official signed index without custom LuCI pages. ModemManager's generic plugin detected the modem via `wwan0qmi0` and associated it with `mhi_hwip0`; reading baseband version, SBM config, SIM, and LTE/NR bands succeeded. The authenticated status page returned HTTP 200, and the modem list, modem details, SIM, and location CGI queries used by the page all returned JSON. This record does not cover ModemManager dial-up or reboot acceptance.

The device's `/etc/apk/repositories.d/customfeeds.list` pins the USTC OpenWrt mirror covering the `base`, `luci`, `packages`, `routing`, `telephony`, and `video` indexes for `qualcommax/ipq807x` and `aarch64_cortex-a53`. The auto-generated official `distfeeds.list` is kept as a fallback; custom CKB01 packages are built into the image and do not rely on public mirrors.

## CU Switching and Recovery

On-device OEM query (2026-10-20):

- MPSS.HI.2.0.3-00217-SDX55_CPEALL_PACK-1.576560.2.578897.2, 2023-03-31.
- Current SBM: `bff8740b8ba4a579e5c21499b9e4f88d0773cd6f`, Commercial-SBM, 0x0a011c0b.
- Preinstalled CU: `3b6df21a5b1e34bf2b66357780ba035bd65d1ea3`, OpenMkt-Commercial-CU, 0x0a011502, 26180 bytes.
- Under SBM, DMS reports only LTE B1/B8/B41/B42 and NR n3/n77; NAS is LTE only with manual network selection. SIM is present and USIM ready; this is not yet proof of successful registration or internet connectivity.
- CU XML includes n41/n78; whether they are actually usable requires post-switch queries and live testing.

First mount the USB drive at `/mnt/usb` and save the device's MBN backup and its SHA256 to USB. Reference digests are recorded with the tool from a previous read-only extraction on this device. After stopping data:

```
ifdown cellular
CKB01_BACKUP_DIR=/mnt/usb/air5-backup/cu ckb01-modem profile cu
```

The tool first verifies CU ID/description/version/size and saves active/pending profiles, NAS preferences, DMS version and capabilities, and reference MBN digests; original backups are never overwritten. Both PDC selection and activation wait for an indication matching CID, message, and token, then read back the active ID. A successful response alone does not count as successful activation. If communication breaks or an indication is missing, perform a full power-off cold boot before reading status; do not run MHI debugfs reset.

```
ifdown cellular
CKB01_BACKUP_DIR=/mnt/usb/air5-backup/cu ckb01-modem profile restore
```

Restores the saved original PDC ID and NAS preferences and reads them back to confirm. On the OEM IPQ system, the packaged standalone ARM recovery tools can be used (`ckb01-oem-recover-aarch64-linux-gnu` for IPQ or `ckb01-oem-recover-arm-linux-gnueabi` for the modem, plus `original-profile.json` on USB); the tool only allows restoring the original PDC ID from the backup and does not write NV or baseband. Usage: `./ckb01-oem-recover-aarch64-linux-gnu /mnt/usb/air5-backup/cu/original-profile.json`. The QRTR service must already be available; NAS preferences are restored by the full OpenWrt tool, whereas the standalone tool only restores PDC and checks the active ID.

## n78 and Acceptance

After CU works normally, first record DMS/NAS/UIM/PDC. Run the following only if DMS reports n78:

```
ckb01-n78-test 300 > /mnt/usb/air5-backup/cu/n78-test.log 2>&1
```

Temporarily restricts NR SA/NSA to n78 while retaining LTE to support the NSA anchor; restores the original band mask and LTE/NR automatic selection when the test ends. Both the actual NR serving cell/band and traffic in the same session must be recorded. Any LTE fallback must be marked separately.

On-device checklist: 3 cold boots, 3 warm boots; management ping and read-only queries; cellular IP, DNS, and HTTPS; Wi-Fi client internet access over cellular; wired fallback; at least 30 minutes of connectivity plus reset/MHI/AP/port checks. Items lacking coverage or evidence must be marked as pending acceptance.

## OEM Modem Commands and ADB Management

The image includes an isolated OEM command/file proxy client and its dependencies by default. Use `ckb01-oem exec 'id; uname -a'` to run modem commands, `ckb01-adb shell` to enable TCP ADB in modem RAM on demand, and `ckb01-adb disable` to restore the original adbd service and GPIO92. This path depends on the IP_SW0 management network and does not depend on DIAG or cellular dial-up. See [CKB01_OEM_MANAGEMENT.md](CKB01_OEM_MANAGEMENT.md) for full operations, recovery, and acceptance boundaries.

## Build

Local packages use `libqmi`, `libqrtr-glib`, `libjson-c`, and the full QMI message set. Download and ccache caches are reused; driver changes still require recompiling the kernel. FIT verification checks the actual tools, protocols, modules, and dependencies embedded in initramfs, as well as existing hashes and memory boundaries; all verification failures emit warnings only and retain raw ITB, available IMG, and log uploads. Actual compile errors fail separately.
