# CKB01: MSI and Event Ring Consumption Comparison

This is an explicitly triggered diagnostic toolset. By default it does not enable software polling, publish `modem-ready`, bring up `IP_HW0`, or modify MSI, channel, PM, MBN, or SIM settings. Detailed output can be searched via the `CKB01-MHI` prefix.

## Usage

Boot the ITB/rootfs from the same build containing this patch and wait for the boot-time modem probe to finish (up to 120 seconds):

```sh
# Read-only snapshot: does not query the module or consume events
ckb01-mhi-debug snapshot

# One baseline / software consumption / post-stop comparison
ckb01-mhi-debug compare
```

You can also specify a non-existent result directory as the second argument. The command outputs stages, raw responses, exit codes, and relevant kernel logs to stdout, while also saving them in the result directory. Save the complete stdout via SSH:

```sh
ssh root@192.168.5.1 ckb01-mhi-debug compare | tee mhi-compare.txt
```

Each stage executes the same management ping, QMI14 `probe --transport-only`, and QRTR `probe --transport-only` in parallel, with each query process group limited to 15 seconds, and then saves IRQ, event, and network counters. After stopping polling, a new set of queries is executed to distinguish temporary draining from normal interrupt recovery. Query failures are preserved as evidence and do not indicate a collector failure.

`ckb01-diag` automatically includes a read-only snapshot. It does not start software consumption or ADB.

## Interfaces, Limits, and Lifecycle

- `/sys/kernel/debug/mhi/mhi*/ckb01_diag`: read-only contexts, four pending raw events, and boundary counters. Ring 0 pointers are an instantaneous observation, and its raw events are not copied; ordinary data rings share a lock with the mainline consumer.
- `ckb01_poll`: writing `trace` enables rate-limited logging without consuming, `start` begins one consumption run, and `stop` stops it. A new `start` returns `EBUSY` if polling is already running.
- Fixed 30-second window, 20ms interval, up to 64 raw events per ring per round on ER1/2/4/5, and up to 4096 events total. Stale events also count against the budget; unknown types, invalid pointers, link loss, or non-M0/AMSS states stop the experiment. A held PM lock does not block polling work.
- Reuses mainline completion parsing, client callbacks, and recycling; normal IRQs remain active. Software consumption uses the same event lock and distinguishes its event/completion records with `src=poll`.
- Errors and window-end events are always logged. Ordinary logs are capped at 256 per window and 16 per stage; counters are not subject to sampling limits.
- Synchronously stops work before power-down, `remove`, or context release; fault callbacks only set the termination flag and do not wait, reset, or read BARs.
- `/sys/kernel/debug/ckb01-pcie/*/msi` provides the DWC target address, per-bank status/mask/enable, parent IRQ/hwirq, and dispatch/failure counts. Writing `start` / `stop` to `trace` enables or stops rate-limited output for up to 30 seconds. Snapshots only read `STATUS` without W1C clearing; DBI is not read after link loss. Preserves pinned OpenWrt's `generic_handle_demux_domain_irq` and IRQ-work affinity redirection; `dw_dispatch rc=0` only indicates that mapped dispatch was accepted and cannot substitute for evidence of subsequent MHI handler entry.

Diagnostics are enabled only for the whole board `oppo,ckb01` and endpoints matching PCI/subsystem `17cb:0306 / 17cb:010c`. DWC creates the observer directory on this board, but only vectors allocated to the matching endpoint are tracked.

## How to Read Results

`vector` is the endpoint-relative MSI index; `expected_data` is the current PCI configuration's data base plus `index`. The `hwirq` at each IRQ domain level and the Linux IRQ are printed separately and are not interchangeable. The cached message for multi-vector MSI is usually the shared base value rather than a separate message per index.

One previously measured on-device mapping is shown below as an example only; the program does not hardcode these constants:

| Event Ring | Purpose | MSI index | Linux IRQ | data (base 0x10) |
|---|---|---:|---:|---:|
| ER1 | QMI TX | 2 | 85 | 0x12 |
| ER2 | QMI RX / QRTR | 3 | 86 | 0x13 |
| ER4 | IP_SW0 TX | 5 | 88 | 0x15 |
| ER5 | IP_SW0 RX | 6 | 89 | 0x16 |

Log stages include `queue`, `channel_db`, `dw_dispatch`, `irq`, `schedule`, `task`, `event`, `complete`, `event_db`, `net_rx`, `qmi_rx`, and `refill`. For `queue` / `event`, `a` is the data pointer, and the upper 32 bits of `b` are `dword0` while the lower 32 bits are `dword1`; for doorbell, `a` is the written value and `b` is the burst/DB mode. Each `*.rc` stores the exit status of the corresponding command.

- Events are DMAed, normal IRQs do not increment, and recovery occurs during polling: the interrupt notification path needs further localization.
- DWC receives the target `hwirq`, but the MHI handler is not entered: check domain dispatch and masking.
- The handler is entered, but `task`/consumer does not advance: check scheduling and consumption.
- Events trigger callbacks, but IP/QMI fails: check client RX, buffers, and module protocol services.
- No new events: check channel state, TREs, doorbell, and module processing.

Polling success alone does not prove the module sent no MSI. DWC not seeing an interrupt is also insufficient by itself to prove a transmit-side fault.

## SDX55 OEM Transmit-Path Evidence

On-device OEM SDX55 `vmlinux` SHA256: `f94ac2f435a0388db04bcd153593b84800fdf0467fa22ecb893988fc26ab3a89`.

Disassembly confirms the normal event entry `mhi_dev_send_event` (`0xc0963f04`), asynchronous completion entry `mhi_dev_send_completion_event_async` (`0xc0966e40`), completion batching `mhi_dev_flush_transfer_completion_events` (`0xc0962384`), and EDMA MSI entry `mhi_trigger_msi_edma` (`0xc09644d4`). The latter calls `ep_pcie_get_msi_config` when the cache is empty to cache the address and data base; `0xc09645cc` adds `vector` to the base value and then submits a 4-byte EDMA write request. There is also an `ep_pcie_trigger_msi` transmit branch.

This proves two transmit mechanisms and caching exist, but does not yet prove which one the current run hits, nor that the cache has gone stale. A software reboot cannot substitute for a true module power-down. After the management path is restored, read the module's existing MHI/PCIe/EDMA debugfs, logs, and exported cache information, and compare against the address/data from the same session; fields that cannot be obtained must be explicitly recorded as unobserved rather than substituting host configuration values for what the module actually transmitted.

## Build and Acceptance Status

Diagnostics require rebuilding the kernel and MHI/network modules; the FIT and rootfs from the same build must be used together. CI checks that the collector script in the actual initramfs matches the source file. All verify checks remain advisory, preserving raw ITB, available IMG, and logs.

This document describes the interfaces and interpretation methodology. Whether on-device experiments are complete and whether control queries and the management network are restored are documented in the measurement reports following the corresponding commits, and cannot be substituted by build success.
