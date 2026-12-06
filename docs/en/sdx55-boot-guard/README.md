# SDX55 USB Debug Boot Guard

[中文](../../cn/sdx55-boot-guard/README.md) | [日本語](../../jp/sdx55-boot-guard/README.md)

> 2026-12-04 update: This document records an experiment conducted on 2026-10-19. The script on the test unit was later replaced. When read back on December 4, the current script no longer checks the marker file and the hardware watchdog control register was `0`. The toggle procedure below applies to the October version of the script.

Status (as of the 2026-10-19 October version): installed, with script digests and the toggle file read back from the SDX55. After automatic USB boot on 2026-10-19, OpenWrt was observed running continuously for at least 781 seconds (original observation file: [`../USB_STABILITY_TEST_20261019.md`](../USB_STABILITY_TEST_20261019.md)).

## Watchdog and Reboot Policy

On the stock unit, `/usr/lib/oppo/platform_pet_dog.sh` configures the hardware watchdog with approximately 25 s bark / 29 s bite, pets it by writing `1` to `0x17817004` every 5 seconds, and runs only for about 120 seconds at boot.

On the stock unit, `/etc/sysdaemon/reglist/service_daemon_reg.json` also configures boot monitoring: `StartTime=90`, `MonitorMode=1`, with the remote peer at IPQ `169.254.10.1:19888`. OpenWrt does not include the stock IPQ service framework.

The presence of these two mechanisms alone does not prove every reset came from the same path; dedicated reset-reason registers or flags for earlier resets have not yet been captured. Temporary runtime-only watchdog petting did not eliminate OpenWrt resets. After persisting the debug guard toggle and modified watchdog script onto the SDX55, the system ran for over 11 minutes without resetting under that persisted configuration. This result supports that the guard switch helps, though it does not by itself prove the root cause of all historical resets.

## Minimal Persistent Modification

One stock script, `platform_pet_dog.sh` (patched copy: [`platform_pet_dog.sh`](../../sdx55-boot-guard/platform_pet_dog.sh)), is modified and a data-partition toggle file `/data/air5-usb-debug-guard.enabled` is added:

- When the toggle file does not exist: preserves the original ~120-second boot-time watchdog petting flow.
- When the toggle file exists: continues petting the watchdog every 5 seconds and pauses `service_daemon`, preventing stock service startup/heartbeat checks from triggering a reboot during debugging.
- Initial watchdog register values remain the stock values; this patch does not remove the hardware watchdog from the device.
- This is a debug toggle. Other service monitoring handled by `service_daemon` is also paused along with the process, so it cannot be treated as a production solution that disables only one specific heartbeat check.

Original file SHA256: `e4d254f1c1cdc90e3e2c2b3765a16b552626fc0a35588baef0746306a68e49e6`, 350 bytes.

Patched file SHA256: `83e04df461f1f629b6efc361515e13870c1b7ef60459cc9e243ad28c2d513b7a`, 631 bytes.

Before executing, [`install-on-sdx55.sh`](../../sdx55-boot-guard/install-on-sdx55.sh) verifies the on-device original file and patched digest, checks shell syntax, backs up the original file and monitor configuration to `/data/air5-usb-guard-backup`, replaces the script via an atomic rename in the same directory, and remounts the UBIFS root read-only. Installation may only be reported as successful after actually reading back the installation status and file digests.

## Rollback

From a stock IPQ root shell with access to the SDX55, remove the toggle file and sync, then power-cycle the entire device:

```sh
oatprsync -e 169.254.10.2 'rm -f /data/air5-usb-debug-guard.enabled; sync'
```

A paused `service_daemon` requires a full reboot to recover; after deleting the marker, do not assume the current running process state has already recovered.

To fully restore the original file, first verify that the backup SHA256 matches the original digest above before running the following commands in an SDX55 root shell:

```sh
sha256sum /data/air5-usb-guard-backup/platform_pet_dog.sh.original
mount -o remount,rw /
cp -p /data/air5-usb-guard-backup/platform_pet_dog.sh.original /usr/lib/oppo/platform_pet_dog.sh.air5-restore
mv /usr/lib/oppo/platform_pet_dog.sh.air5-restore /usr/lib/oppo/platform_pet_dog.sh
sync
mount -o remount,ro /
rm -f /data/air5-usb-debug-guard.enabled
sync
```

## Backup Limitations

A complete live raw MTD backup has not yet been completed. After reading `mtd0/sbl` and `mtd1/mibib`, communication with the SDX55 dropped when reading `mtd2/efs2` started. Existing files must not be described as a complete 27-partition backup, nor should EFS2 be repeatedly read live without investigating the cause first.

Copies of the stock watchdog script are also stored on the PC in [`docs/sdx55-boot-guard/platform_pet_dog.sh.original`](../../sdx55-boot-guard/platform_pet_dog.sh.original) and on the USB drive at `air5-backup/sdx55-boot-guard/platform_pet_dog.sh.original`.
