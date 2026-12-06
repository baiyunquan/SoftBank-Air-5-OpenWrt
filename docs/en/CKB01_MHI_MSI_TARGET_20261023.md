# CKB01 Module MSI Target Comparison Experiment, 2026-10-23

## Conclusion

Captured the OEM IPA batch MSI transmit logs for management network channels 46/47 **within the current window**. The address and data that the software planned to send match the host hardware registers, while DWC receive counts for the corresponding vectors remain zero.

Therefore, investigation of the management network path should advance to **between SDX55 IPA asynchronous write / PCIe outbound address translation and DWC MSI capture**. A miscalculation of the MSI address or `base+vector` shown in the transmit logs in this sample has been ruled out; there is still no PCIe bus packet capture, so software-printed values cannot be treated as actual on-wire TLP fields, nor can the IPA high-address bit be declared necessarily erroneous.

No drivers, PCIe registers, PDC, NV, or SIM settings were changed in this round, and cellular data was not enabled. Only one new bounded diagnostic window was executed and closed afterward. Actual DIAG TX/RX remains unaccepted.

## Environment and Execution

- The user explicitly requested executing the target address/data comparison experiment proposed in the previous round.
- Same boot instance: boot ID `4e64cdab-6fad-4cc9-964b-bc0607e8a470`; uptime before the experiment was about 34974 seconds (~9.7 hours of continuous uptime).
- `M0`, `AMSS`, `dead=0`; software consumption was off upon entering the experiment, and bootstrap and other diagnostics were not running.
- Used the existing `ckb01-mhi-debug compare`; baseline was trace-only, followed by one poll, then disabled and new requests issued.
- Host `id3` was baseline and `id4` was poll; window was roughly uptime 35023.84–35053.84 seconds, with `consumed=1866 rounds=914 rc=0`.
- Limits remained 30 seconds, 20ms request interval, 64 per ring per round, 4096 total; normal IRQs remained enabled.
- Module RAM log level `mhi_msg_lvl` was temporarily changed 4→0 and restored to 4 after about 2 seconds; full `dmesg` was saved first in module `/tmp`, then transmit records and completion callbacks were filtered separately to avoid omissions from the previous round's filter.
- Full module logs and the debugfs directory were retrieved within the same window; no second poll window was added.

## Module Transmit Values vs. Host Configuration

New records from the module in this round (module and host uptime are not the same clock):

```text
[35035.470293] [mhi_dev_schedule_msi_ipa] Sending MSI 6 to 0x44d79000 as data = 0x16 for ch 47 msi_count 468, ereq flush_num 468
[35035.473530] [mhi_dev_schedule_msi_ipa] Sending MSI 5 to 0x44d79000 as data = 0x15 for ch 46 msi_count 509, ereq flush_num 509
```

The saved `dmesg` also contained old records from the previous round around uptime 315s; analysis explicitly selected new records from 35035–35037s, totaling 28 transmit logs covering channels 46/47. **Similar transmit prints were not obtained for channel 14 in this window, so the measured address from the management network cannot be treated directly as a QMI transmit capture result.**

| Item | Module software transmit log | Host expected value |
| --- | --- | --- |
| MSI address | `0x44d79000` | `0x44d79000` |
| `IP_SW0` TX relative vector 5 | data `0x15` | `base 0x10 + 5 = 0x15` |
| `IP_SW0` RX relative vector 6 | data `0x16` | `base 0x10 + 6 = 0x16` |

This time the **actual DWC DBI registers** were also read back instead of relying solely on kernel caches:

```text
0x820 MSI_ADDR_LO = 0x44d79000
0x824 MSI_ADDR_HI = 0x00000000
0x828 ENABLE      = 0xffffffff
0x82c MASK        = 0xfc00fffe
0x830 STATUS      = 0x00000000
```

The read method was the root port's PCI config sysfs, 20 bytes starting at offset `0x820`, read-only. Pinned kernel `dw_pcie_own_conf_map_bus()` maps root port config offsets to `dbi_base+where`, and the corresponding register definitions can be cross-checked in the repository's `ckb01-pinned-dwc` source fixture. No `/dev/mem` was created, and no registers were written.

## Host Event and Interrupt Results

| Path | baseline | During poll | New requests after stopping |
| --- | --- | --- | --- |
| Management ping | Failed, exit 1 | Succeeded, exit 0 | Failed, exit 1 |
| QMI14 read-only DMS/UIM | Timeout, exit 124 | Succeeded, exit 0 | Timeout, exit 124 |
| QRTR read-only DMS/UIM | Succeeded, exit 0 | Succeeded, exit 0 | Succeeded, exit 0 |
| Module root RPC | Not additionally retried | Successfully retrieved logs | Not additionally retried |

| DWC hwirq / Linux IRQ | baseline received | Final received |
| --- | --- | --- |
| 18 / 85, QMI TX corresponding vector | 0 | 0 |
| 19 / 86, QRTR / control RX | 83 | 91 |
| 21 / 88, IP_SW TX | 0 | 0 |
| 22 / 89, IP_SW RX | 0 | 0 |

- Relevant DWC bits 21/22 and endpoint relative vectors 5/6 were all unmasked; no `dispatch_failed`.
- Working vector 19 continued passing through the same parent IRQ17 / GIC hwirq84.
- The module had execution logs for `mhi_dev_event_rd_offset_completion_cb` and `mhi_dev_event_msi_cb`, which still does not equal the host receiving the correct MSI.
- Software consumption again restored QMI and the management network, and backlog recurred after disabling it. Software consumption cannot be retained as evidence that interrupts are fixed.
- The new collector's `logread -f` properly recorded the kernel stream in this round without the previous round's BusyBox `dmesg` option error.

## Newly Confirmed Actual Transmit Path

The full module log contains:

```text
[mhi_dev_write_to_host_ipa] device 0x8c4b8000 --> host 0x10044d79000, size 4
```

Management network MSIs currently take the batch asynchronous path `mhi_dev_schedule_msi_ipa` → `mhi_dev_write_to_host_ipa`.

Disassembly of `mhi_dev_write_to_host_ipa` in the OEM `vmlinux` ORs `0x100` into the upper 32 bits at `0xc0960f40`, i.e., adds bit 40 on the IPA side address. Normal events and RPs written successfully in this round also carry the same high bit, e.g., `0x100441a2710` and `0x1004530c0cc`. Therefore this high bit cannot simply be judged as "MSI sent to wrong address"; it needs to be explained together with the module's PCIe/IPA outbound mapping, and must not be removed without verification.

The next investigation items are fixed as:

1. Read the module's IPA/PCIe outbound mapping to explain how `0x10044d79000` translates to a PCIe target.
2. Compare against how working vector 19 is sent, checking differences between the batch IPA path and direct MSI path; transmit logs at the same granularity for vector 19 were not obtained in this round.
3. Check the actual target/attributes of the 4-byte write and DWC capture conditions, and decide where to fix based on concrete differences.

Module debugfs only showed `/sys/kernel/debug/pcie-ep/case` and IPA diagnostic files; no test commands were written to `case` in this round. The host has no `/dev/mem` or `devmem` command available, and DBI reads were completed through the confirmed root config mapping.

## Wrap-Up State and Evidence

The module log level was restored to 4; the host had `enabled=0 polling=0 dead=0`, with no reboot, MHI recovery, or diagnostic errors. `IP_HW0` remained DOWN, `modem-ready` was not generated, and the dual-band AP and WAN `192.168.1.130` remained online. This experiment was not recorded as cellular connectivity or DIAG success.

Local evidence is located under `research/mhi-msi-target-20261023/` in the project root directory:

- `preflight.txt`, `postflight.txt`
- `experiment-stdout.txt`, `experiment-result.json`, `experiment-evidence.tar.gz`, `evidence/`
- `module-msi-stdout.txt`, `module-dmesg-raw.txt`, `module-fresh-msi.txt`
- `module-debugfs-inventory.txt`, `module-write-to-host-ipa.disasm`
- `root-dbi-msi-registers.bin` and `.json`
- `uart/`, `evidence-sha256.json`

The one-shot runner and module query script from this run were retained for review, with a startup marker preventing accidental re-execution.
