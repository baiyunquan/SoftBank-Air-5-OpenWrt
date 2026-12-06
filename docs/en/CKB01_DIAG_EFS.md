# CKB01 Cellular Management and DIAG EFS

## Established Communication Paths

- PCIe0 uses the existing SoC GICv2m to receive MSI; source fix commit `afc8fcf3`. Same-kernel DWC/GICv2m A/B switching proved this restores OEM IPA completion interrupts; see [MSI experiment](CKB01_MHI_GICV2M_20261023.md). Software event consumption is off by default.
- `ckb01-modem` queries the modem over QMI14 / QRTR; `ckb01-oem` operates SDX55 Linux via the IP_SW0 command/file proxy. DIAG is independent of these entry points.
- `ckb01-modem discover` adds a `diag` field to discover the `qcdm` port by matching the CKB01 PCI parent device rather than hardcoding `wwan0`. Missing DIAG does not fail existing management discovery.

## Default Boot-Time PCIe DIAG Enablement

`ckb01-oem-tools` installs `S97ckb01-diag-route`. The service runs asynchronously on IPQ and attempts to connect to the modem every 30 seconds:

1. Checks the device matching `oppo,ckb01` and `17cb:0306 / 17cb:010c`.
2. Verifies via the existing command proxy that the modem is root / ARMv7 / SDXPRAIRIE.
3. Deploys the routing control script in SDX55 `/tmp` and verifies the validated SHA256 of the OEM `test_diag`.
4. Starts OEM `/usr/bin/test_diag -p 7` and maintains its `/dev/diag` session; this is the mechanism used by the OEM `pcie-diag` script.
5. Only after IPQ succeeds in performing EFS HELLO against the actual DIAG node does it write the `ready` state to `/tmp/ckb01-diag-efs.status`.

Node discovery alone or process presence alone is not marked as success. Failures preserve wired and Wi-Fi management, log the error, and retry; no MHI reset, NV write, or PDC switch is executed.

Modem `/data/debug_transport.conf`, startup services, GPIOs, and baseband remain untouched. After the routing process exits, the kernel restores the OEM default route; default USB -> temporary PCIe -> USB was verified on this device. Recovery after process exit or management link failure must be verified by live device query rather than relying on a local status file.

### Commands

```sh
ckb01-modem status
ckb01-modem --device qrtr probe --transport-only
ckb01-oem exec 'id; ls -la /data /usr/lib/oppo'

ckb01-diag-efs status
ckb01-diag-efs hello
ckb01-diag-efs ls /
ckb01-diag-efs ls /policyman
ckb01-diag-efs ls /nv/item_files
ckb01-diag-efs stat /policyman/hardware_band_filtering.xml
ckb01-diag-efs pull /policyman/hardware_band_filtering.xml /tmp/hardware_band_filtering.xml
```

The local destination for `pull` must not already exist; the reader will not overwrite an existing final file or `.partial`. `backup PATH LOCAL` exports the accessible logical EFS file tree and must not be treated as a raw NAND image or atomic snapshot. Denied protected paths are recorded as errors.

```sh
# Disable for the current boot cycle; both background retries and service restart preserve this state
ckb01-diag-efs disable

# Explicitly re-enable
ckb01-diag-efs enable

# Do not auto-enable on subsequent boots either
/etc/init.d/ckb01-diag-route disable
/etc/init.d/ckb01-diag-route stop

# Restore default boot behavior; if manually disabled in this session, also run enable
/etc/init.d/ckb01-diag-route enable
/etc/init.d/ckb01-diag-route start
ckb01-diag-efs enable
```

A local lock serializes reads, start/stop, and background HELLO in this tool; repeated `enable` reuses the same modem PID. PID, start time, and command line are checked together so PID reuse cannot kill another process by mistake. OEM process command lines may lack a trailing NUL, which has been verified on-device and covered by regression tests. If the modem binary digest does not match or an unmanaged `test_diag` is already running, takeover is refused.

Stopping requires the management proxy to be reachable. Service stop first sets a stop marker, waits up to 30 seconds for any in-flight background step to release the lock, and then stops its modem process. If unreachable or lock wait times out, stop reports unconfirmed rather than masking the error by resetting the modem. Directly reading the same DIAG node in parallel with another program bypasses this tool's lock, so existing sessions should be coordinated and closed first.

## Packages and Verification

- `/usr/sbin/ckb01-diag-efs`: Host enable/disable, query, and EFS client.
- `/usr/libexec/ckb01-diag-reader`: C reader compiled for the OpenWrt target, supporting HDLC CRC, response matching, directory, and file read checks. Protocol implementation is derived from existing `tools/diag_efs_read.c` in this project, referencing `qcdm-efs2` commit `309997a175f895f44908b6d2878c9c4813044f89`.
- `/usr/lib/ckb01-oem/diag-route-control.sh`: Routing process controller sent to modem RAM.
- `/etc/init.d/ckb01-diag-route`: procd service; attempts to stop the modem process before network teardown on shutdown.

The reader implements only DIAG version, HELLO, STAT, READLINK, OPENDIR/READDIR/CLOSEDIR, and read-only OPEN/READ/CLOSE. There are no EFS/NV writes, reboots, or EDL operations.

FIT verify checks actual installed paths and compares script contents, with fixtures updated in sync. Verification remains advisory and does not block uploading the raw ITB, available IMG, and logs. The existing `ckb01-diag` only collects local DIAG status and does not enable routing or change management network interfaces.

## 2026-10-23 On-Device Test

Completed over SSH `root@192.168.5.1` without serial console, software consumption, or MHI reset:

- All 10 cellular manager query categories succeeded: DMS version/bands, UIM, NAS preference/registration/RF/system/signal, PDC active config and list.
- OEM proxy returned SDX55 uid0 / ARMv7 / 4.14.206-perf and could list Linux files.
- Modem local `/dev/diag`: EFS HELLO, 35 root directory entries, 39 frames, 0 CRC errors.
- IPQ MHI DIAG: after enabling PCIe routing, listed 35 root entries, 8 policyman entries, and 15 nv/item_files entries with 0 CRC errors; DIAG RX ER3 interrupts increased from 0 to 39.
- Actually read 741-byte `hardware_band_filtering.xml`, SHA256: `8213e7d173cebf44feda35da3d251b06c66743366a59092a2d7e759a2a260f00`.
- After stopping the temporary OEM routing process, MHI EFS HELLO reverted to timeout, proving the routing requirement; the persistent configuration digest did not change.
- Newly packaged scripts were verified on the current system for enable, repeated enable, ls, disable, and procd operation; cold-boot acceptance of a new complete image is still required.

Full raw field data is saved in the local project under `research/ckb01-control-diag-20261023/`. Successful cellular control communication does not equal successful network registration; this round did not change SBM/CU, SIM lock, bands, or dial-up configuration, and did not mark n78 or cellular data as passing.

An interruption of the OEM command/file service occurred earlier while reading modem diagnostic debugfs files; the exact cause is unproven and it recovered after a cold boot. The new service does not read that set of files.

Also verified before commit: manual `disable` persists across `restart`; explicit `enable` restores operation; repeated `enable` reuses the same PID; `_step` does not restart after disabling; the procd service is running with S97/K10 links present; the 741-byte file read by the new client matches the digest above. The modem persistent configuration digest remained `aa58088040b7de83054e3dcc50b4770fa4bd3af58dafc44835d812acab910edc`. The service on the device has been re-enabled. All 101 pre-commit automated tests passed, covering lock contention by an in-flight background step during stop, controller upgrade, manual disable, PID reuse, HDLC HELLO, and actual installed paths. A new full firmware image has not yet been rebuilt or cold-boot acceptance tested.
