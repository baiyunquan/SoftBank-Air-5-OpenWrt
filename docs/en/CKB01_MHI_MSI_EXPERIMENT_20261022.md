# CKB01 On-Device MSI Comparison, 2026-10-22

## Conclusion

Reproduced and isolated that **completion events for QMI/IP_SW0 exist, while the corresponding MSIs do not enter DWC dispatch**.
After actively consuming events using the same mainline parser, management ping, module root RPC, and QMI14 DMS/UIM all recovered; after stopping consumption, management ping and QMI14 failed again. QRTR remained normal across all three stages.

This proves that the event contents, DMA data, and mainline completion parser for the tested channels can work together, so the failure can no longer be attributed overall to incompatible QMI messages, a wrong management address, or an unstarted netdev. Nor does it mean the `IP_HW0` data path is verified.

The fault boundary currently lies before the target vectors are captured/dispatched by DWC, rather than entering the MHI handler and failing to schedule the tasklet. It still cannot be equated with "the module never sent an MSI": whether the module sent to a wrong address/data, the transmit path, or host capture conditions still need to be distinguished.

## Environment and Boundaries

- The user flashed the revised build themselves; this round was debugged over SSH `192.168.5.1` with serial logs recorded.
- Firmware source: `dd30146bae08790c81c9fe91a812c187673faa27`, Linux 6.18.55.
- `/boot/uimage-initramfs.itb` SHA256: `6080451297442871ff8132b86ef340d65fab5360f3101c310c34de3cdb7cbfe0`.
- Root filesystem `/dev/sda2`; diagnostic entries present; installed collector script byte-identical to that commit.
- boot ID: `4e64cdab-6fad-4cc9-964b-bc0607e8a470`, unchanged before and after the experiment.
- Module self-booted to `AMSS`/`M0`; no MHI reset, reboot, PDC, NV, SIM unlock, or dialing was executed.
- Only one software consumption window was executed. Baseline `id1` was trace-only, `id2` was poll; `ER1/2/4/5`, normal IRQs remained enabled.
- `IP_HW0` remained DOWN; `modem-ready` was not spoofed, and startup readiness conditions were not bypassed.

## Three-Stage Results

| Operation | Baseline, no software consumption | Software consumption window | New requests after stopping |
| --- | --- | --- | --- |
| Host ping 169.254.10.2 | 0/3 | 3/3 | 0/3 |
| QMI14 DMS/UIM | CTL CID timeout, exit 124 | Succeeded, exit 0 | CTL CID timeout, exit 124 |
| QRTR DMS/UIM | Succeeded, exit 0 | Succeeded, exit 0 | Succeeded, exit 0 |
| OEM root RPC | Not additionally invoked in this round's baseline | Successfully executed read-only module log query | Not retried with a new window |

QMI and QRTR read the same baseband version:

```text
MPSS.HI.2.0.3-00217-SDX55_CPEALL_PACK-1.576560.2.578897.2  1  [Mar 31 2023 10:00:00]
```

The primary USIM under UIM showed `state=ready` and `personalization_state=ready`. No unlock operation was performed in this round; a permanent lock cannot be inferred from the zero personalization-retry fields here.

The window ran from host uptime 300.38s to 330.38s and terminated on its own, with `consumed=1055 rounds=916 rc=0`, not reaching the 4096 total budget. 20ms is the request scheduling interval, not a hard real-time period. Initial management ping latencies of 1228ms/228ms/22ms include clearing backlog, diagnostic output, and concurrent RPC overhead, and are not taken as a network performance conclusion.

## Interrupt and Event Evidence

Host-configured MSI address `0x44d79000`, data base `0x10`. Parent `bank0` is Linux IRQ17 / GIC hwirq84. Endpoint-relative vectors and DWC hardware numbers must not be conflated:

| Event / Purpose | Relative Vector | DWC hwirq | Linux IRQ | Pre-experiment DWC received | Post-experiment DWC received |
| --- | --- | --- | --- | --- | --- |
| ER1 / QMI TX | 2 | 18 | 85 | 0 | 0 |
| ER2 / QRTR, control RX | 3 | 19 | 86 | 77 | 83 |
| ER4 / IP_SW TX | 5 | 21 | 88 | 0 | 0 |
| ER5 / IP_SW RX | 6 | 22 | 89 | 0 | 0 |

- `bank0` `enable=0xffffffff`, `mask=0xfc00fffe`, targets 18/21/22 unmasked; endpoint MSI `mask=0xfffffc00`, relative 2/5/6 unmasked.
- Snapshots before and after the experiment showed `bank0 status=0`, and DWC observer `received`/`dispatch_failed` for 18/21/22 remained 0 throughout.
- Normal QRTR `hwirq19` continuously passed through DWC and the MHI handler; the same parent IRQ works.
- During software consumption, ER1 `event`/`complete` went from 0 to 22; ER4 went to 504; ER5 went to 515, while `irq`/`schedule`/`task` for these three rings remained 0 throughout.
- `net_rx` went from 0 to 515; after stopping, the event device RP continued advancing while the host RP stayed stopped, and new management/QMI requests timed out again.
- `M0`/`AMSS` throughout, `dead=0`, with no diagnostic errors, automatic device recovery, or resets.

This evidence supports fixing **interrupt transmit/target-capture compatibility**; it does not support continuing to swap completion event parsing formats. The current data are insufficient to directly determine whether the EP sent to the wrong address, sent the wrong data, or the host side failed to capture a valid write.

## Module-Side Evidence and Next Steps

Within the same window, module Linux 4.14.206-perf logs were read via the recovered OEM root RPC. The RAM parameter `/sys/module/mhi/parameters/mhi_msg_lvl` was temporarily set from 4 to 0 and restored to 4 after about 4 seconds. The logs contained consecutive entries:

```text
[mhi_dev_event_rd_offset_completion_cb] Rd offset dma completed for flush req ...
[mhi_dev_event_msi_cb] MSI completed for flush req ...
```

This is evidence that the module's asynchronous transfer callbacks executed, not evidence that the host received the correct MSI. Module reverse pings to the host received no reply, which was recorded separately from the 3/3 host-side success within the window; the firewall was not modified on this basis.

This filter mainly captured completion callbacks and did not retain the transmit address/data. Further verification against the OEM `vmlinux` showed that the batching path actually uses another log line:

```text
[mhi_dev_schedule_msi_ipa] Sending MSI %d to 0x%llx as data = 0x%x for ch %d ...
```

The next step should prioritize capturing this log, aligning it with host address `0x44d79000` and data `0x12/0x15/0x16`, and then checking eDMA/IPA target address translation and DWC capture. The local module collection template has been corrected to retain transmit records separately so they are not crowded out by the large volume of completion records. **No second software consumption window was opened in this round.**

There is another important caveat: `mhi_trigger_msi_edma` has a path that caches the MSI target, but the OEM batch flush branch calls `ep_pcie_get_msi_config` at `0xc0962a2c` and uses the configured address and `base+msivec` at `0xc0962ab8..0xc0962ae4`. One cannot declare this fault to be caused by a stale cached address merely based on caching in a different function.

## Collector Script Fix and Current Status

BusyBox on the device does not support `dmesg -w`, so the raw `kernel-stream` file contained only a usage error. Full `dmesg` before and after and per-stage snapshots still preserved the key logs. The collector now auto-detects `follow` support and falls back to `logread -f` when missing; the corresponding regression test failed first and then passed, and all 86 checks passed. This userspace script was updated on the device, with the original script saved at `/root/ckb01-mhi-debug-dd30146b`; the new script ran only a read-only `snapshot` without repeating the window. A `logread` follow smoke test returned 124 on a 1-second timeout with no option error.

The dual-band AP was running, and Wi-Fi SSH remained up throughout the experiment; WAN was `192.168.1.130`, with gateway `192.168.1.1` ping 2/2. Full dual-band traffic stability testing was not performed; the HTTPS probe did not complete because `curl` was not installed, and is not recorded as a connectivity failure. Cellular data and LTE/n78 remain unaccepted.

## Raw Evidence

Stored under `research/mhi-msi-diagnostics-20261022/` in the local project root directory:

- `new-firmware-preflight.txt`: post-update boot, network, interrupts, and logs.
- `experiment-stdout.txt`, `experiment-result.json`: three-stage output and exit statuses.
- `experiment-evidence.tar.gz` and the extracted directory of the same name: full per-stage snapshots, QMI responses, and command exit codes.
- `module-msi-stdout.txt`, `module-msi-full-filtered.txt`: module callbacks and parameter restoration evidence.
- `sdx55-msi-path.disasm`, `sdx55-async-msi.disasm`: OEM module transmit paths.
- `post-experiment-health.txt`, `firmware-and-logreader.txt`, `collector-fixed-snapshot.txt`.
- `uart-experiment/serial.raw`, `events.jsonl`; serial logs contain no active control commands.
- `collector-busybox-red.log` and `collector-busybox-green.log`; log digests are in `evidence-sha256.json`.
