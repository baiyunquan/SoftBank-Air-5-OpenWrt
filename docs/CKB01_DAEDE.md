# Air 5 dae + LuCI

ITB/initramfs and the persistent USB IMG are populated from the same rootfs.
The backend is **dae only**. LuCI is under Services → daede. The service is
installed but disabled until the user imports nodes/subscriptions and enables
it. No subscription, unit configuration or account secret is embedded.

Each build resolves kenzok8/openwrt-daede main afresh, downloads that revision,
checks the current ARM64 dae against its upstream manifest and fetches the
latest GeoIP and GeoSite APKs. The generated daede/lock.json artifact records
the revision, URLs and hashes. Source and geodata hashes are recorded on
download. The upstream install.sh runs with DAEDE_CORE=dae through ARM64
QEMU/chroot at Kernel/CompileImage before OpenWrt creates targz and initramfs.
OpenWrt builds the small LuCI APK as a module; its runtime dependency is dae,
not daed, and it never selects the Go core for source compilation.

The installer has only two compatibility changes: a build-local feed URL and
an explicit userspace SDK selector for SNAPSHOT images. A loopback HTTP cache
serves checksummed, pinned packages plus the locally built LuCI APK. apk uses
no network repositories, so all kmods, shared libraries and LuCI dependencies
must already be supplied by this exact OpenWrt build. System release identity
and final repositories are not rewritten. The package database includes the
installed external packages.

The compiled kernel must really contain BTF and the required BPF/socket/XDP
options. ckb01-kernel-btf provides the vmlinux-btf package capability through
the kernel's /sys/kernel/btf/vmlinux, rather than shipping another kernel's
detached BTF. No host /sys, /proc, service socket or BPF filesystem enters the
chroot. QEMU proves userspace install/version/configuration validation only;
eBPF attachment, NSS interaction and proxy traffic require real Air 5 tests.

Installation is transactional: a disposable root copy is promoted only after
success. Failure leaves the original rootfs and writes INSTALL-FAILED.txt;
CI warns and uploads available firmware without claiming dae was installed.
The successful stamp contains hashes of actual installed files. FIT validation
checks embedded contents; IMG validation reads ext4 contents and ACL ownership.
FIT load addresses and memory bounds are retained. Validators remain advisory
and never suppress raw ITB/IMG/log uploads.

LuCI updates from a third-party binary feed can reintroduce its daed
dependency; use the dae-only LuCI APK shipped with this build when upgrading.

On the spuashfs-system branch the complete dae installation is carried in
persistent SquashFS. The ITB uses a separate rescue copy without dae/geodata
payloads so it fits the verified U-Boot memory and internal FAT budgets.
The complete root tarball is preserved. Both roots carry the same build ID.
See CKB01_COMPRESSED_SYSTEM.md for disk layout and upgrade details.
