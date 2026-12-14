# Air 5 LTE cell-lock validation — 2026-12-14

Scope: explore and validate **one LTE cell at a time**. NR frequency lists and
NR multiple-PCI modes are excluded. This report does not enable the normal
LuCI LTE placeholder or claim a production LTE integration is complete.

## Hardware result

**The CKB01 SDX55 supports LTE locking through NAS SET0x00af / GET0x00d7.**
Both the configuration and actual serving cell were observed, not just an ACK.

| Stage | Measured result |
|---|---|
| QRTR discovery | NAS instance0x1, node3/port47 on this boot; discovered dynamically, not hardcoded |
| GET0x00d7, QRTR and QMI14 | Success, TLV0x10=`00` (empty LTE lock list) |
| GET0x015a | InvalidQmiCommand71; do not choose the newer u32-frequency generation |
| LTE service | PLMN46000, B3, EARFCN1300, initial PCI135 |
| Lock PCI135 | SET ACK; exact GET=`0187001405`; three consecutive serving reads135/1300, ECI260938880 |
| Steer to PCI136 | SET ACK; exact GET=`0188001405`; three consecutive serving reads136/1300, ECI260938881 |
| Clear | SET ACK; GET list=`00` |
| Configuration restore | Original NR74-byte identity restored exactly; original RAT0x50 and LTE/NR band masks read back unchanged |
| Final serving | n41, ARFCN504990, PCI928, SCS30, original NCI21794766949 |
| Final data | cellular up; rmnet_data0 ping2/2 successful |

The u16 list is count u8 + entries `{pci:u16le,earfcn:u16le}`. SET also includes
TLV0x10 `enforce=1`, including the empty-list clear. It does not need NR SCS.
PCI range0..503 and EARFCN0..65535 are enforced by the lab CLI. Higher EARFCNs
must be rejected on this generation; the u32 generation was not supported.

The available LTE measurements included PCI135/136/134 on EARFCN1300. Other
frequencies40936/1350/3590 were listed, but some had no measured cell entries;
none of them is claimed as an inter-frequency locking success here.

## Transaction and restoration details

The test saved the complete NAS preference, current NR lock, LTE lock, cell
location/system/RF information and network configuration before changing radio
state. The initial LTE lock list was empty. The test only accepted a readable
NR single-cell baseline and refused to overwrite an existing baseline file.

An independent procd timer was armed before changes to invoke restoration after
420s even if the SSH/controller disconnected. Native management was stopped
for the experiment. Only the existing C data supervisor was SIGSTOP'd so its
reconnect logic could not overwrite LTE-only with LTE/NR automatic. The WDS
child was not replaced with a different dialer. After the test the supervisor
was SIGCONT'd and native management restarted; the recovery timer was removed
only after verified restoration.

Important observation: restoring RAT0x50 (LTE/NR automatic) and the original NR
lock did **not** immediately move the module back from LTE. It remained on a
valid LTE cell for the60s observation. A temporary5G-NR-only preference moved
it to504990/928; the original automatic0x50 was then restored again and actual
NR service plus data connectivity verified. Configuration readback alone is
not proof of restored serving state. No power-cycle/MHI runtime reset was used.

No baseband image, MBN, direct NV/EFS, SPI or NAND partition was modified.
No DIAG/QSH logging mask was enabled. Standard NAS mode preference was changed
for the experiment and read back to its original value afterward.

LTE data throughput and a separate LTE-only WDS reconnection acceptance were
not measured. The normal C supervisor always sets LTE/NR auto on connection;
a production LTE-only mode needs explicit netifd/dialer policy so a retry does
not silently undo the user's selected RAT. That integration is separate from
the verified LTE cell-lock primitive.

## Reproducible tooling and tests

`tools/ckb01-lte-lab.c` is an explicit **bench-only** helper. It uses the existing
board/PCI guard, qmi-proxy and radio-operation lock. It is not packaged into the
normal image. Commands:

```
ckb01-lte-lab probe
ckb01-lte-lab enter NEW_BASELINE.json
ckb01-lte-lab set PCI EARFCN
ckb01-lte-lab clear
ckb01-lte-lab restore BASELINE.json
```

Before `enter`, arrange the independent recovery worker and supervise/pause the
existing reconnect owner as described above. Keep baseline files on persistent
storage. Current tooling includes host-boot-ID validation before restoration:
a baseline from another/unknown boot is rejected before RF writes. Original
raw evidence from the first experiment predates this added metadata and is
retained as evidence, not silently edited into a reusable restore file.

Build through `tools/build-ckb01-lte-lab.py` after the existing bench cross-build.
Only transfer the actual executable: ABI link stubs must NEVER be deployed.
Formal firmware builds continue to use actual OpenWrt staging libraries.

`scripts/tests/test_ckb01_lte_lab.py` executes the actual C SET encoder with a
host transport adapter and checks AF message selection, u16 field widths and
required enforce1 for both SET and CLEAR. These tests do not access a modem.

Private raw evidence in the parent workspace:
`research/lte-cell-lock-20261214/` (QMI14/QRTR reads, SET/readback, each serving
sample, mode restore and final network state). On the device the persistent
baseline/config backup is `/root/backup-lte-cell-20261214/`. No device identity,
SIM contents or private SMS is embedded into generic firmware.

Reference: https://github.com/ddimension/wwand/blob/main/docs/qmi-beyond-libqmi.md
The reference suggests the wire interface; the Air 5 measurements above are
what establish local support. NR frequency lists/multiple PCI remain excluded.

## Production integration update (2026-12-14)

The page now routes automatically to the verified LTE primitive when LTE is the
current serving RAT. It does not force LTE-only or alter reconnect policy.
The same native ubus scan/lock/clear path was additionally verified on B8
EARFCN3590/PCI91; see [automatic cell control](CKB01_CELL_AUTO_RAT.md).
