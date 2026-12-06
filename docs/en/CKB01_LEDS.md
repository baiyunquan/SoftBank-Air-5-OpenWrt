# CKB01 Front-Panel LED Control

## Display Rules

| LED | Rule |
|---|---|
| Three blue signal bars | Lit only when registered with a valid LTE/NR RSRP; all off when unregistered, registration denied, query failed, no signal, or invalid reading |
| Signal bar count | RSRP < −110 dBm: 1 bar; −110 to < −95: 2 bars; ≥ −95: 3 bars |
| 4G/5G | Red when no usable service; green for LTE; blue when NR has valid RSRP and RF query reports an active NR interface |
| SIM | Green when the local PCIe QMI port is found and the current round's DMS version query succeeds, otherwise red; not determined by SIM unlock or registration state |
| Status | Solid green when LAN interface is ready; slow green blink while waiting for LAN |
| Wi-Fi | Solid green when at least one hostapd AP reports `ENABLED`, otherwise off |
| Power | Retains SDX55 OEM standalone power self-test policy; currently green on and red off during normal modem operation. Independent of cellular registration and host network state |

`ckb01-leds` is started as an independent procd service at S98. Each round clears previous sample results, discovers the control port by PCIe parent device, and runs read-only DMS/NAS GET via `qmi-proxy`; requests are bounded to 5 seconds by the installed GNU `timeout`, with a 15-second interval after sampling finishes. Wi-Fi/LAN are checked every second. LEDs are written and logged only on state changes; slow blink is updated while waiting for LAN. Signal bars left on by U-Boot are cleared immediately at startup. LED control does not alter MHI, registration policy, SIM/PIN, PDC, or NV.

```sh
cat /tmp/ckb01-leds/status
logread -e ckb01-leds
/etc/init.d/ckb01-leds restart
```

## GPIO Provenance and Legacy DT Compatibility

Cross-checked against the project's OEM `extracted_kernel/fdt.dts`, live `ipq-live.dts`, and decrypted `ledmng.json`. The `SetLedOn` branch in OEM IPQ `gpio-led.ko` calls `gpiod_set_raw_value(..., 1)`, confirming all LEDs below are active-high.

| OEM ID | Physical LED | IPQ TLMM GPIO | New LED Class Name |
|---|---|---|---|
| 0x100 | Wi-Fi green | 3 | green:wlan |
| 0x200 / 0x201 | SIM red / green | 11 / 14 | red:sim / green:sim |
| 0x300 | Status green | 16 | green:status |
| 0x400 / 0x401 / 0x501 | 4G/5G red / green / blue | 42 / 43 / 18 | red:mobile / green:mobile / blue:mobile |
| 0x600 / 0x601 / 0x602 | Blue signal 1 / 2 / 3 | 0 / 19 / 20 | blue:signal1 / blue:signal2 / blue:signal3 |
| 0x603 | Signal red | 51 | red:signal (kept off by this policy) |

Power does not belong to IPQ GPIOs: in the OEM SDX55 DT, GPIO78 corresponds to green LED ID0 and GPIO77 corresponds to red LED ID1. This policy keeps the modem's `ledmng` running without pausing or replacing it.

Early OpenWrt DTs mistakenly declared GPIO42/43 as `red:status`/`green:status`. Patch `0009` corrects the names and adds the real Status GPIO16 and the remaining front-panel LEDs to `gpio-leds`. Already-booted older kernels do not need a reboot: LED control detects the layout by checking whether the new `mobile` node exists, uses the existing LED class for 42/43, and temporarily acquires the other verified LED GPIOs via sysfs; the GPIO base is looked up dynamically by `1000000.pinctrl` and arbitrary pins cannot be passed. Subsequent kernels with the corrected DT use the LED classes directly.

## 2026-12-02 Device Verification

- Deployed over SSH to a USB persistent ext4 root; the procd service is running and enabled at boot.
- Fresh DMS query succeeded and NAS was `not-registered-searching`: `communication=1 bars=0 mobile=red lan=1 wifi=1`.
- GPIO0/19/20 all 0; GPIO42=1, 43/18=0; SIM GPIO14=1, 11=0; Status GPIO16=1; Wi-Fi GPIO3=1.
- Read-only OEM `led_dft 2 0/1` read back Power green=1, red=0.
- All 7 policy regression tests and 17 FIT checks passed. The LED subtree was recompiled on the existing CKB01 DT and all 11 pins matched on readback.
- A complete new kernel has not yet been compiled/booted; physical LED behavior under registered LTE/NR and power-cycle reboot acceptance await verification under the corresponding field conditions.
