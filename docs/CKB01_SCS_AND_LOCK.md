# Target SCS and verified n41 locking

2026-12-14. Scope: CKB01 MPSS 2.0.3-00217, n41 NR SA.

## What can determine SCS

1. Actual stable serving-cell NAS0x004d/TLV0x5d samples, bound to PLMN, NCI,
   PCI and ARFCN. Require three consecutive matching observations, outside an
   active scan/lock job; a scan-time transient must not become a target default.
2. A previous successful lock report with ACK, exact 74-byte configuration
   readback, matching serving identity/SCS and raw NAS SCS enumeration. The
   importer verifies these fields and records the report SHA256. It does not
   trust a table of invented PCI defaults or an arbitrary manually typed value.
3. For never-visited neighbours, actual SSB/PHY measurement or appropriate RRC
   context can establish the relevant numerology. This requires a separate,
   narrow decoder/collection implementation; it is not currently implemented.
   MIB subCarrierSpacingCommon must not simply be equated to every SSB/lock SCS.

TS38.101-1 Table5.4.3.3-1 allows n41 SS Block SCS15kHz and30kHz. Their GSCN
ranges overlap. Band/ARFCN alone therefore does not establish a unique SCS.
Current type5 NR scan records do not contain per-neighbour SCS. RSRP=-255 is
also not evidence for either SCS or inability to camp.

Source: https://www.etsi.org/deliver/etsi_ts/138100_138199/13810101/16.18.00_60/ts_13810101v161800p.pdf

## Runtime implementation

`ckb01.cell status.scs_evidence` exposes at most64 identity-scoped records.
`scs_observation_samples` reports the current consecutive-observation count.
Records persist in `/etc/ckb01-modem/scs-evidence.json`, covered by the backup
helper/upgrade folder. Unchanged observations write at most every five minutes.
No unit-specific historical record is embedded in a generic firmware image.

The UI fills from confirmed evidence only. Backend lock submission requires a
matching SCS record, current PLMN and either matching serving identity or a
matching fresh scan's PLMN/NCI/PCI/ARFCN. Evidence older than7days or a scan
older than30minutes is rejected; stale history is not silently refreshed by
reading it. Unknown/mismatching SCS returns SCS_UNCONFIRMED before a child job
or NAS SET. No automatic15/30 brute-force attempts are made.

Read-only history import by root:

```
ckb01-modemd --import-scs-proof /path/to/verified-lock-report.json
```

The report may be a native result or its enclosing job. Invalid/incomplete
readback, unsuccessful serving verification or inconsistent raw SCS is refused.

The selected evidence is retained with the job. The CLI verifies expected NCI
as well as PCI/ARFCN/SCS/PLMN. Three consecutive matching serving samples are
required; a successful SET alone is insufficient. Wrong NCI causes failure and
rollback. The original configuration is journaled before changing it. Active
original locks are restored with exact readback and serving verification;
original empty configurations are cleared with the known empty-query quirk
retained. Pending recovery is explicit and restricted to the same host boot.
CLI n41 controls reject SCS60/120/240 before sending SET; the generic wire
encoder is not being declared incapable of other NR bands' numerologies.

## Crash evidence and limits

The historical reproduction in docs/station-lock/crash-investigation-20261212.md
(parent workspace) used broad QSH masks and a GET, with NO lock SET. It hung
shared communication after DIAG shutdown; no new microdump was captured and
SDX55 Linux kept running. This is not evidence that choosing a wrong SCS caused
a baseband crash. Old RF/NR2L assertion dumps cannot be attributed to that test.

A wrong numerology can prevent acquiring a target. There is no demonstrated
universal crash-free guarantee for malformed/unsupported combinations in this
vendor MPSS. This implementation rejects unsupported or unconfirmed inputs;
it does not intentionally exercise bad-SCS RF writes to manufacture such a
claim, and normal locking enables no QSH/DIAG masks or MHI runtime resets.

## This unit's measured acceptance

- Imported actual historical reports for533070/PCI447/NCI21496274948,
  533070/PCI84/NCI21965684747 and504990/PCI928/NCI21794766949, all SCS30.
- After fresh scan, native guarded lock toPCI84 succeeded with actual SCS30
  and matching NCI; restoredPCI928 with matching serving/readback.
- Deliberate software request forPCI928/SCS15 returned SCS_UNCONFIRMED with
  no job/SET. This is validation of the guard, NOT a bad-SCS firmware test.
- Final exact-NCI guarded current-cell test is retained in private evidence.
- PCI400/89 still have no confirmed target SCS and remain blocked; this run
  does not claim automatic SCS acquisition for all visible neighbours.

Private raw evidence: parent workspace research/air5-scs-20261214/.
