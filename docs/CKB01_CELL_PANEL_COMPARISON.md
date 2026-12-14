# Air 5 scan/lock panel comparison (2026-12-14)

Compared actual local source, not screenshots or feature names:

- QModem cf4185da37e4b4c55d91508b359baaccb0ed8a86:
  `vendor/quectel.sh` get_neighborcell_qualcomm / lockcell_qualcomm,
  `qmodem.js` get_neighborcell / set_neighborcell. Qualcomm Quectel locking
  wraps AT+QNWLOCK; neighbour data comes from the vendor's AT implementation.
  Its boot-hook persistence is a policy, not evidence Air 5 implements that AT.
- wwand `src-ucode/cell_lock.uc`, `codec/schema/nas.uc` and
  `docs/qmi-beyond-libqmi.md`: separate read-verified dialects; QMI NAS NR
  SET/GET 0x010e/0x010f, LTE u16 frequency pair 0x00af/0x00d7 and u32 pair
  0x00d8/0x015a. A successful read does not prove a write moves the serving cell.
- Air 5 current hardware: NR SA PLMN46000, n41, ARFCN504990/PCI928/SCS30.
  Existing active scan returned five cells. Four neighbouring cells have no
  reported RSRP or SCS; do not synthesize values or copy serving SCS to them.

| Capability | QMI interface | Air 5 evidence / implementation |
|---|---|---|
| Serving identity and radio state | NAS0x0043 /0x004d, RF0x0031, signal0x004f | Live reads; PCI, NCI, ARFCN, SCS, PLMN, RSRP/RSRQ/SINR |
| Operator/PLMN scan | NAS0x0021, incremental0x0085 | Exists in QMI; operator list is not a PCI cell scan |
| Active NR PCI scan | NAS0x0085 type5, indication TLV0x17 | n41 hardware verified, five cells; temporaries preserve original lock |
| One NR-SA cell lock / clear | NAS0x010e type0 /type2; GET0x010f | n41 verified: ACK, exact readback and consecutive serving checks |
| LTE cell whitelist | 0x00af/0x00d7 or0x00d8/0x015a | Reference-device evidence only; disabled on Air 5 pending read/write/rollback test |
| NR frequency list / multiple PCI | NR type1 /type3 in reference IDL | Air 5 payload/support not verified; current reference encoder itself only implements type0/type2; no speculative writes |
| Band/network preference | NAS0x0033/0x0034 | Different control from cell lock; requires its own snapshot/restore and data-session validation |
| NSA/CA target control | LTE anchor plus NR/CA state | Not equivalent to a single SA lock; not claimed implemented |
| Lock physical tower / NCI | Not a field in the verified74-byte NR identity | PCI+ARFCN selection can be reused; NCI/PLMN verify identity but are not lock inputs |

## Implemented panel improvements

The native cell status now returns `last_scan` independently of the latest
radio job, chosen only from completed evidence-bearing scan jobs. This survives
console service restarts during the same boot and a subsequent lock/clear job.
It does not persist/replay a target at boot. Raw task evidence remains available.

The panel retains the scan list, filters PCI/ARFCN/PLMN/NCI, sorts by signal,
ARFCN or PCI, marks serving and configured target separately and states where
SCS came from. Selection only fills the form. A neighbour without reported SCS
requires explicit confirmation; no automatic lock or active scan polling is
introduced. Status refresh failure is visible. Unsupported modes remain disabled.

## Further implementation sequence

1. Read-only LTE GET generation probes (0x00d7,0x015a), retaining raw errors and
   distinguishing unsupported/empty/transport failure.
2. Against a known live LTE cell: snapshot, one explicit SET, exact GET,
   observed serving and clear/restore; only then expose LTE writes.
3. Obtain Air 5 MPSS's own type1/type3 encoder/layout and candidate-list limits
   before frequency-list/multiple-PCI writes. Do not copy a newer RIL layout.
4. Expand active scanning bands only after per-band support and radio coverage
   tests; keep scan scope separate from band preference / NV unlock.
5. Optional saved targets can be user favourites without applying on reboot;
   automatic persistence would be a separate explicit policy change.

Sources:
- https://github.com/ddimension/wwand/blob/main/docs/qmi-beyond-libqmi.md
- https://www.freedesktop.org/software/libqmi/man/latest/qmicli.1.html
- Local reports `docs/station-lock/` in the parent workspace. Historical
  investigation text predating the successful n41 SET is superseded by the
  completed/live acceptance report, not used as proof of current failure.
