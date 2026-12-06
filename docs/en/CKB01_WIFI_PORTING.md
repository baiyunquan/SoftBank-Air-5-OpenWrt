# CKB01 / SoftBank Air 5 Dual-Band ath11k Porting

## 2026-10-21 Persistent Rootfs Fix

Confirmed on hardware: extracting rootfs as a regular CI user and directly running `mkfs.ext4` sets ACL file ownership to `1001:1001`. `ubusd` skips these ACLs, so `hostapd`/`wpa_supplicant` processes exist but cannot register ubus objects, causing `netifd` to wait repeatedly. Restoring ownership, reloading ACLs, and restarting `wpad` made the objects appear. After re-validating on-device ART and restoring `/tmp/ckb01-caldata.status`, both 2.4GHz channel 1 and 5GHz channel 149/80MHz reached `AP-ENABLED`. The source was updated to preserve packaging ownership within the same `fakeroot` session and verify ART at stage S09 on every boot to avoid inconsistencies between persistent files and transient state. These results cover AP bring-up; client association and reboot acceptance of the new startup services are recorded separately.

## Delivery Status and Default Configuration

This is the initial USB FIT/initramfs wireless porting release. On 2026-10-20, ART calibration readback, dual-band AP, AX211 association, and repeated local link tests were verified on one CKB01 unit. The user decided not to run the additional 30-minute stability test; at sampling time, device uptime was 1 hour 44 minutes and the current AX211 association duration was about 12 minutes. Results cover only this unit and the 30 cm test point, and are not equivalent to mass-production or long-range validation. Keeping OEM U-Boot intact, write the Actions artifact `air5-ckb01-usb.img` to the entire USB drive, insert it into the powered-off device, and power on. The image provides an MBR, primary partition 1 formatted FAT16, and `uimage-initramfs.itb` in the root directory for automatic loading by the OEM USB boot flow without entering U-Boot. Automatic boot with the new partition layout still awaits on-device confirmation. Configuration resides in RAM and resets to image defaults on reboot.

| Item | 2.4GHz | 5GHz |
|---|---|---|
| SSID | Air5-2G | Air5-5G |
| Encryption / Password | WPA2 AES / Air5-OpenWrt | WPA2 AES / Air5-OpenWrt |
| Region / Bandwidth | CN / HE20 | CN / HE80 |
| Preferred Channel | 1 | 149, with 36 as availability fallback |
| Attached Network | lan, 192.168.5.1/24 | lan, 192.168.5.1/24 |

Wireless runs over the standard ath11k data path. Actual spatial streams and antenna capabilities are reported by BDF, calibration, and firmware. These wireless measurements are not used to determine physical Ethernet port mapping.

## OEM Evidence

- `lib/read_caldata_to_fs.sh` in local `extracted_root` and `extracted_kernel/rootfs` uses `0:ART`, `skip=4096`, `count=131072` for `ap-hk*` to generate `/tmp/IPQ8074/caldata.bin`.
- Both OEM `lib/firmware/IPQ8074/WIFI_FW/bdwlan.bin` files are 131072 bytes with SHA256 `9fdaff50396c03e097f713067df149be3c9b1d36689e4d20eff455f00c886944`, identical in content to OEM `bdwlan.b290`. OEM version text is `WLAN.HK.2.4-02142-QCAHKSWPL_SILICONZ-1.395212.1 v2`.
- Hardware article logs show `chip_id=0`, `board_id=0xff`, loading `IPQ8074/bdwlan.bin`, with BDF address `0x4b0c0000` and per-device calibration address `0x4b0e0000`. The `offset 0x20000` in the log is their target memory offset; the ART source offset confirmed by the script is `0x1000`.
- OEM FDT WCSS reserved memory is `0x4b000000 + 0x3700000`, with ETR/M3 at `0x4e700000` / `0x4e800000`. Therefore OpenWrt `ipq8074-512m.dtsi` and `qcom,ath11k-fw-memory-mode = <1>` are used.
- On-device `0:art` was read twice and matched the local raw backup; the 131072-byte calibration slice extracted at `0x1000` has SHA256 `6d177df460b50e8dbe24cfbefddef9d1f58e9d2c61a3d5d888fa8b70d3e7372a` and XOR16 checksum `0xffff`. Full ART and per-device calibration data are not committed to the repository.
- On-device ath11k accepted `board_id` `0xff` and the OEM BDF in the repository; wireless firmware booted cleanly and both 2.4/5 GHz PHYs reported four configurable chains. BDF is board-level data and cannot substitute for per-device calibration.

Factory calibration, factory mode, and flash-writing scripts in the sources are kept strictly as investigative references.

## BDF and Firmware

Uses a pinned version of Qualcomm `ath11k-bdencoder`:
`qca/qca-swiss-army-knife@6209ad4248f73a3d4ba6a9647ce062a1f8aecde2`.
The original tool and copyright notice are in `tools/ath11k-bdencoder`.

```sh
python3 scripts/ckb01-bdf.py          # Regenerate
python3 scripts/ckb01-bdf.py --check  # Verify reproducibility
```

The mapping contains only `bus=ahb,qmi-chip-id=0,qmi-board-id=255,variant=OPPO-CKB01`, generating `board-2.bin` in `QCA-ATH11K-BOARD` format. Raw BDF, mapping, provenance, and all digests are in `devices/oppo_ckb01/firmware/`. Board data is installed to `/lib/firmware/ath11k/IPQ8074/hw2.0/board-2.bin`.

Runtime firmware uses `ath11k-firmware-ipq8074` (`linux-firmware 20260910`) from the pinned OpenWrt source, installed under `/lib/firmware/IPQ8074/` for loading by secure WCSS remoteproc. OEM QSDK runtime firmware is not mixed with modern ath11k.

## Boot Data Flow and Failure Handling

1. ath11k requests `ath11k/IPQ8074/hw2.0/cal-ahb-c000000.wifi.bin`.
2. `10-ckb01-caldata` locates the MTD character device by label `0:ART` / `ART` / `0:art` / `art`, requiring a 262144-byte partition; reads the full partition twice and compares them, extracts `0x1000 + 0x20000`, and verifies `XOR16=0xffff`.
3. Once calibration passes, it is published verbatim and atomically to the firmware request path. ART is read-only throughout, and temporary copies are deleted on exit. Source, offset, size, and ART/caldata SHA256 are written to `/tmp/ckb01-caldata.status`. On failure, the reason is preserved and the calibration file is not published.
4. `S95ckb01-wifi` starts a one-shot helper via procd, bounded to 120 seconds by BusyBox `timeout`. The helper waits for valid calibration and upstream UCI detection results for both bands, matching devices by band.
5. After confirming HE AP capability and available channels, it writes `ckb01_2g` / `ckb01_5g` APs, disables the upstream-generated default VIFs, and requests a `netifd` reload. 2.4GHz prefers channel 1 before other available channels; 5GHz prefers 149 then 36, provided all four channels in the corresponding 80MHz block allow AP and have no DFS/no-IR/no-80MHz restrictions.
6. Wireless MACs prefer preserving valid driver addresses; sample, invalid, or duplicate addresses fall back to stable locally administered addresses derived per band from the device ART digest. Calibration bytes are never modified for MAC or regulatory region changes.
7. A device-initialized flag ensures repeated runs do not overwrite configurations modified in LuCI during the current boot.

`configured` in `/tmp/ckb01-wifi.status` only indicates that AP config and reload request were submitted; check actual bring-up results via `hostapd` / `ubus call network.wireless status`. Missing calibration, single-band only, or no available channels are logged as failures while wired networking operates independently.

## Diagnostics and Follow-Up Hardware Acceptance

```sh
cat /tmp/ckb01-caldata.status /tmp/ckb01-wifi.status
ubus call network.wireless status
iw phy
iw dev
ckb01-diag
ckb01-art-backup /tmp/air5-art.bin
```

After resolving issues, run `/etc/init.d/ckb01-wifi restart` to retry. `ckb01-diag` collects wireless config, PHY/channel/region, station associations, hostapd, remoteproc, firmware logs, and BDF/caldata digests; full ART is still exported using the standalone backup command.

2026-10-20 on-device test summary: AX211 ~30 cm from the device, 2.4 GHz channel 1 / HE20, 5 GHz channel 149 / HE80; across three rounds each of 250 Mbps UDP uplink and downlink comparisons on 5 GHz, median p99 latency was 12.4 ms upload, 11.3 ms download, and 5.8 ms idle, with no Wi-Fi ping packet loss observed. Full methodology, per-round data, temperatures, and final device state are in the workspace under `research/CKB01_WIFI_20261020.md` and `raw/`. The originally planned additional 30-minute soak was canceled at the user's request; `soak-*` subdirectories contain partial samples before cancellation and are not a full stability conclusion. AX211 showed roughly a 20 dB difference between its two receive chains on 5 GHz channel 36; after switching to channel 149, repeated measurements showed a 7–11 dB difference, aggregate RSSI around -46 to -51 dBm, and a current reading of -50 dBm. Although channel 36 had stronger RSSI, its p99 latency under the same load was worse in this test; therefore channel 149 was chosen based on measured latency and retransmission performance rather than signal strength. This single-point result cannot distinguish client antenna orientation, near-field placement, or device chain characteristics, and must not be used to alter ART.

Follow-up verification is still needed for calibration consistency after cold boots and link performance across multiple locations and clients. Users can export ART via `ckb01-art-backup`, but exported content must stay local to the device and be kept safe.

## Build Checks

Pinned source remains `JuliusBairaktaris/openwrt-ppe-nss@a0d3cabc052f9c3c19a0abe2b2633195f703bccc`. Patches apply in order `0001` board then `0002` wireless; CI checks resolved wireless/MHI package selection. `ckb01-fit.py --wireless` validates wireless modules, firmware, helpers, startup links, and the exact BDF digest against the actual embedded initramfs, and checks DT variant, memory mode, and the 512MB reserved memory region. Retains FIT hash, CPIO embedding, and boundary checks from the `0x41000000` kernel to the `0x44000000` FIT buffer. Artifacts include provenance records and this note, with on-device status uniformly marked pending verification.

References:

- [Linux ath11k board name and variant matching](https://github.com/torvalds/linux/blob/v6.18/drivers/net/wireless/ath/ath11k/core.c)
- [Linux ath11k BDF/caldata loading](https://github.com/torvalds/linux/blob/v6.18/drivers/net/wireless/ath/ath11k/qmi.c)
- [Qualcomm ath11k-bdencoder pinned commit](https://github.com/qca/qca-swiss-army-knife/blob/6209ad4248f73a3d4ba6a9647ce062a1f8aecde2/tools/scripts/ath11k/ath11k-bdencoder)
- [Hardware teardown/article](https://memo205.hatenablog.jp/entry/2025/07/31/234645)
