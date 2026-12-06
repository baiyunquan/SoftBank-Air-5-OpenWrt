# CKB01 SDX55: 14-Slot Mainline MHI Version

2026-10-22. Pinned OpenWrt `a0d3cabc052f9c3c19a0abe2b2633195f703bccc`, Linux 6.18.55.
The exit criterion for this round is Actions entering compilation, **without flashing or rebooting the device**. The driver behavior below has undergone source review and build verification; on-device communication and stability of the new firmware remain pending acceptance testing.

## Reception, Startup, and Fault Handling

- Only `oppo,ckb01` + `17cb:0306 / 17cb:010c` select this configuration; other devices keep their existing matching.
- Retains the mainline core event parser, `mhi_net`, WWAN QMI, QRTR, and `libqmi`. `client_managed=false` for ordinary RX; the QSDK NAPI consumer is not loaded.
- All 14 slots from OEM 291 are preserved intact; slots 8/12/13 are zero-element offload placeholders, and mainline skips ordinary buffer and IRQ requests for them. Slots 4/6 share MSI5, and 5/7 share MSI6; existing IRQ allocation, `IRQF_SHARED`, and rounding up of the vector count are retained.
- Ring 0 uses the mainline control event parser. Software channels use 64 elements, IP_HW0 uses UL512/DL1024; 32-bit DMA, 60-second control timeout, MRU16384.
- `mhi_net` does not prepare when registering the interface; `ndo_open` prepares and starts RX refill; stop cancels refill, unprepares, and cleans up fragments, paired with failure rollback and `remove`. `IP_SW0` opens first, `IP_HW0` opens second.
- Fixed no-M3; `MISSION_MODE` no longer re-enables runtime suspend; system-wide suspend/hibernate returns `EBUSY`.
- Startup logs the actual EE, MHI state, and READY. `AMSS` has been observed, and the upstream genuine READY handshake is preserved; `SBL`/`EDL`/`RDDM` etc. are not treated as normal boot, SBL is not downloaded, and states are not spoofed. **There is no measured evidence showing that an SBL-specific READY entry is required, so this exception is not enabled in this version**. SSR GPIO is not touched.
- Health checks, PCI recovery, AER, reset callbacks, and runtime resume failures all funnel into the same first-fault handler; core `SYS_ERR` and SoC reset requests are also restricted. The first fault saves PCI config readback, cached EE/PM, ring pointers, and up to 4 raw events per ring, then blocks further doorbells; it does not automatically request an SoC/PCI functional reset. External forced PCI resets are beyond what the driver can block.
- Fault snapshots do not read BARs, avoiding re-accessing unavailable MMIO during diagnostics after link loss. Normal stop/shutdown still reclaims resources; do not use debugfs reset for recovery—preserve logs and cold-boot. This restriction does not disable the module's own watchdog; if the management link fails, it is still necessary to separately confirm whether the OEM heartbeat recovers.

| Channel | Event Ring |
| --- | --- |
| DIAG4/5 | 1/3 |
| QMI14/15 | 1/2 |
| QMI1 16/17 | 3/3 |
| IPCR20/21 | 2/2 |
| IP_SW0 46/47 | 4/5 |
| IP_HW0 100/101 | 6/7 |

## Software-First 120-Second Window

`discover.ok` only indicates a valid board model, PCI, and software interface enumeration; `data_present` separately records whether `IP_HW0` appeared. Neither means communication is already working.

The startup helper executes in parallel, each with a time limit:

1. `IP_SW0` configured with `169.254.10.1/24`, management ping and `ckb01-oem exec 'uname -r'`.
2. QMI14 `probe --transport-only` querying DMS revision and UIM.
3. QRTR dynamic service discovery, independently performing the same read-only queries.

SIM errors preserve the raw response without masking DMS success. `/tmp/ckb01-modem-ready.json` is published only when all three paths pass; after the data interface appears, `netifd` brings it up. The full worker (including netdev open) runs inside a `timeout` process group, and the supervisor process only polls with a deadline and rechecks remaining time before publishing readiness; on expiration, it terminates the probe process group. On timeout, per-path JSON, stderr, exit codes of completed tasks, management ping, and RPC results are preserved, wired/Wi-Fi management is maintained, and no rescan or reset is performed. `netifd` also checks this gate to prevent an early `ifup` from bypassing the ordering. Repeated starts do not create duplicate sessions.

On-device measurements on 2026-10-20 showed endpoint `type3/interface4`. Before dialing, WDA GET is issued again over QMI14, requiring raw-IP, no QoS header, and no aggregation in either direction; if it does not match, dialing stops without format probing/fallback trials. Preserves APN `3gnet`, cellular metric 10, wired WAN metric 20, and existing LAN/Wi-Fi. No automatic MBN switching, SIM unlock, or NV modification.

Diagnostics: `ckb01-diag` collects independent transport probes, management logs, host contexts (when debugfs is available), PCI attributes, logs, and interface counters. Full `ckb01-modem probe` queries can still be invoked manually.

## Sources

- DTB extracted from the on-device 291 FIT: SHA256 `11055f414882a74df936cc9559b6d6414bfe182c7b282fa95ed15369fa4f41d6`. The MHI subtree matches the 43 nodes in the OEM live DTB. Element counts, moderation, MSI, doorbell, and hardware/offload flags for all 14 slots come from this DTB.
- [QSDK5.4 QTI controller](https://github.com/felix-fly/qsdk-12/blob/01a4f08eea799d81f1af9c1eceb9a1e4c20d9f51/qca/src/linux-5.4/drivers/bus/mhi/controllers/mhi_qti.c): reference for shared MSI, PM, and startup mechanisms; local SHA256 `1300842bedb7c0315e9a4000bfc3b401b1d01f33502b9ceda450ee65cf7f337f`.
- [QSDK5.4 network client](https://github.com/felix-fly/qsdk-12/blob/01a4f08eea799d81f1af9c1eceb9a1e4c20d9f51/qca/src/linux-5.4/drivers/bus/mhi/clients/netdev.c): reference for interface open/stop and RX buffer lifecycle; local SHA256 `97d8bf86842c76c1c5c8354c840473adedefcd21a7f9eccd128346fa2f7bdadd`. Uses mainline's existing refill rather than duplicating another parser or NAPI.
- Raw endpoint responses and tool summary: [endpoint-evidence.json](../../packages/ckb01-modem/files/endpoint-evidence.json). These are pre-existing OEM evidence, not proof of successful OpenWrt communication in this version.

## Checks and Acceptance Records

- On-device OEM read-only baseline: 4.4.60, `AMSS`/`M0`, M3 count 0; management ping succeeded twice. No flashing, no reboot, and no modification to module configuration.
- Local: OEM channel/14-slot config checks, partial enumeration, independent probes, SIM error isolation, duplicate initialization, `netifd` gate, WDA format rejection, and actual FIT content fixtures; MHI core/PCI, `mhi_net`, and WWAN objects on Linux 6.18.55 completed ARM64 clang compilation.
- Actions uses existing downloads, host tools, external toolchain, and ccache to actually rebuild the modified kernel and firmware. FIT verification checks the actually embedded tools, dependencies, scripts, and endpoint evidence; verify failure remains warning-only and uploads raw ITB, available rootfs/IMG, and logs. Build failures are reported separately.
- **Pending on-device acceptance**: three cold boots and three warm boots of the same build, responses on all three control paths, `IP_HW0` TX/RX, 30-minute run, and cellular IP/DNS/HTTPS/client connectivity after SIM authorization. Wired and dual-band AP are recorded alongside. Enumeration, control, cellular registration, LTE, and n78 are evaluated separately; do not pass off SIM lock or lack of coverage as a driver conclusion.
