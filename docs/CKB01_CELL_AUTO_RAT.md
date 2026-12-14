# Automatic LTE / NR SA cell control

2026-12-14: `/admin/modem/cell` follows the current serving connection. There is
no technology selector and no disabled LTE/NSA/other-band placeholder.

| Connection | Target | Control / scan source |
|---|---|---|
| LTE (including an LTE anchor) | PCI 0–503 + u16 EARFCN | NAS0x00af/0x00d7; NAS0x0043 LTE cell measurements |
| NR SA | PCI 0–1007 + NR-ARFCN + band + observed SCS | NAS0x010e/0x010f; NAS0x0085 type5 on the actual band |

The page changes fields and bounds when the connection changes. NR band comes
from fresh NAS RF-band information or a selected scan row, rather than a fixed
n41 value. The backend also checks the current connection; a stale page cannot
silently submit an LTE target to the NR path. Cell actions do not change RAT
preferences, stop the dialer, or implement NR frequency lists/multiple-PCI locks.

LTE saves its original D7 list and serving identity before AF SET, checks exact
D7 readback, then requires three matching LTE serving samples. Failure restores
the original list; interrupted work retains explicit same-boot recovery. Clear
requires an empty readback. LTE scanning refreshes the available intrafrequency
measurements, including neighbors, without changing RAT or inventing SCS/NCI.

NR retains full-identity SCS evidence, expected NCI, exact readback, observed band
and serving verification, scan cancel/restore and durable recovery. Generalizing
the band encoder and scan mask does not replace these checks with guessed SCS.
The raw NR band mask must have exactly one bit for an accepted SCS proof.

## Device acceptance

Native CLI, daemon and LuCI assets were deployed to `192.168.3.131` with originals
in `/root/backup-auto-cell-20261214/`. No module firmware, NV or MBN was changed.

- NR: actual band41 / PCI928 / ARFCN504990 / SCS30 / NCI21794766949; new ubus lock
  task completed with exact readback and consecutive serving verification.
- Explicit temporary LTE bench transition: the daemon reported B8 / PCI91 /
  EARFCN3590 / ECI140859005. The same ubus API ran LTE scan, lock and clear.
  The lock passed exact readback and three serving samples; clear returned `00`.
- Original NAS preferences and NR identity were restored exactly. Serving returned
  to band41 / PCI928 / ARFCN504990; cellular remained up and two rmnet_data0 pings
  passed. The independent restoration timer was removed after successful restore.
- Raw device results are retained under project-root
  `research/cell-auto-rat-20261214/`; device baseline/restore evidence is in the
  backup directory above. This report distinguishes software coverage of n78
  encoding/dispatch/proofs from the actual radio sessions just listed.

Host coverage includes real LTE TLV decoding, AF/D7 SET/readback/clear and
rollback, wrong-RAT/invalid-target rejection, generic n78 encoding and scan mask,
SCS proof band matching, and the actual LuCI module switching LTE/NR fields and
RPC arguments. The DOM test uses an adapter; no visual browser test is claimed.
