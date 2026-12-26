# Air Terminal 5 · CKB01 · upstream test build

This is a USB initramfs test build for the OPPO CKB01. Hardware validation
is pending. Settings are lost at power-off. Do not use sysupgrade or write
the image to internal flash.

The build uses the pinned baiyunquan/openwrt air5 commit, stock OpenWrt
packages and LuCI. The ipq-wifi-oppo_ckb01 package supplies board-2.bin from the local
OpenWrt checkout pending upstream board file inclusion. The builder
checks the file and does not inject a rootfs override.
Each unit must supply its own ART. No NSS extensions, custom access point
defaults, OEM binaries, dae or automatic cellular session are included.

On hook-capable U-Boot, use the single-partition MBR image on a spare
USB drive or place uImage-initramfs.itb in the root of its first FAT16
partition. The image is for the external hook path, not a whole-device
FAT volume. If necessary, use the serial console at 115200 8N1 for a
one-time boot without saving the environment.

    setenv hook_image uImage-initramfs.itb
    bootipq_usb

Use LAN2 for management at 192.168.1.1. LAN1 is WAN. Set the admin
password and configure the appropriate wireless country before enabling
the radios. Remove the USB drive and cold boot to return to the internal
system if that system was working before this test.

Check the artifact for UNVALIDATED-FIT.txt and read logs/verify.log
and usb-image-report.json. Verify the SDX55 supervision link on an
unmodified module, both Ethernet ports, unique MAC addresses, calibration
and both radios before testing QMI. The heartbeat service only opens
IP_SW0. IP_HW0 remains down until a separate data session is configured.
