# Air 5 radio policy

The dedicated LuCI page is `/admin/modem/radio`. It uses the existing native
C/libqmi daemon and QMI14, without ModemManager, vendor AT commands, RF/NV edits,
DMS power cycling or MHI resets. `ckb01-session` remains the sole WDS owner.

## Page and API

The page contains actual serving/operator/band/bandwidth/signal/data status,
auto / LTE-only / NR-SA-only modes, advanced SA+NSA / SA / NSA strategy and
RAT search order, and capability-filtered LTE / NR-SA / NR-NSA band cards with
Air 5 frequency ranges. All-supported and custom selection are explicit.

`ckb01.radio read` (also `status`) returns cached current and saved policy,
capabilities, raw NAS, serving/data status, current job and transaction journal.
`apply`, `restore`, `defaults` return asynchronous job IDs; use `ckb01.job get`.
The write ACL is separate from the read ACL. `defaults` expands only the band
lists and preserves current RAT, NR strategy and acquisition priority.

An apply request has this form:

```json
{
  "config": {
    "mode": "auto",
    "nr_mode": "sa",
    "order": ["nr", "lte"],
    "lte_bands": "all",
    "nr_sa_bands": [3, 41, 77],
    "nr_nsa_bands": "all"
  },
  "clear_cell_lock": false
}
```

`mode`: `auto`, `lte`, `sa`. `nr_mode`: `both`, `sa`, `nsa`; NR-only requires SA.
Each band group accepts `"all"` or a nonempty unique array from live DMS band
capabilities. An empty list never means an empty hardware mask or an implicit
all. NAS preference masks are not evidence of hardware capability.

A conflicting active LTE/NR cell lock returns `CELL_LOCK_CONFLICT` before any
NAS write or netifd down. The page then offers **清除小区锁并应用** for that exact
request, carrying `clear_cell_lock: true`. No cell lock is implicitly removed.

## Persistence, transactions and WDS

The sole committed policy is `/etc/ckb01-modem/radio.json` (version1, normalized
configuration and its verified raw NAS). `radio-previous.json` holds the previous
actual NAS snapshot. Files are mode0600, atomically renamed and file/directory
fsynced. They are preserved by sysupgrade and the existing hot-backup helper;
no unit-specific policy is installed into generic images.

`radio-transaction.json` holds a durable before/candidate/requested snapshot,
original cell locks, host boot ID, worker PID/start-time, completion stages and
recovery state. The normal path is:

1. Serialize with radio-policy.lock, snapshot NAS and both cell lock types under
   radio.lock, validate capabilities and conflicts, persist baseline/journal.
2. Ask netifd to stop cellular; wait for the WDS owner's writer lock to release.
3. Under radio.lock, explicitly clear conflicting locks if authorized, send NAS
   SET, and compare all owned fields on GET. Bounded GET polling accommodates
   propagation; it never repeats a SET after a timeout.
4. Publish the verified candidate in the pending journal before netifd up. The
   new WDS owner reads this live candidate, not a hardcoded RAT0x50.
5. Require actual registration in an allowed RAT/band and a netifd data address
   if cellular was running. Then commit policy and finish the transaction.

The displayed stages are **正在应用 → 配置已读回 → 已驻网 → 数据已恢复**.
A disabled cellular interface is left disabled. Data recovery means the WDS /
netifd bearer and IP address; external DNS/HTTPS reachability is a separate test.

Failure/cancellation restores exact original NAS and any cell locks changed by
this transaction, then restores the original interface state. During rollback,
the pending candidate must first become the baseline so the restarting WDS owner
cannot reapply the failed target. A failed rollback stays explicitly pending.
The Restore action recovers an interrupted transaction before another edit.

S98 `ckb01-radio` and every WDS connection call the same policy boot path. An
identical readback causes no new SET. A dead-worker journal restores the original
policy before the next dial. Original cell locks are replayed only within the
same host boot, never after a whole-board reboot. WDS, OEM heartbeat, management,
DIAG and the board/PCI/subsystem guard retain their existing behavior.

## CKB01 wire details

NAS SET0x0033 / GET0x0034:

| Setting | SET TLV | GET TLV |
|---|---|---|
| RAT mask | 0x11 | 0x11 |
| Extended LTE mask (256 bits) | 0x24 | 0x23 |
| NR-SA mask (512 bits) | 0x2f | 0x2c |
| NR-NSA mask (512 bits) | 0x30 | 0x2d |
| NR strategy (u32:0 both,1 NSA,2 SA) | 0x2e | 0x2b |
| Acquisition order | 0x1e | 0x1c |
| Duration (0 until power cycle) | 0x17 | — |

Host persistence deliberately reapplies duration0 preferences. LTE's legacy
0x15 is not sent alongside its extended mask. Unrelated PLMN, roaming and usage
preferences are preserved. CKB01 normalizes LTE-only acquisition order to the
two-entry `[LTE,NR]`, and SA-only to `[NR,LTE]`; preserve this hardware behavior
in the encoder and mock, rather than weakening readback validation.

Offline tests execute the actual C worker with mocked QMI/netifd, covering masks,
invalid input, explicit lock clearing, exact readback, data failure, cancellation,
rollback, previous-policy restore, no-op reconnect and same/different-boot crash
recovery. DOM/RPC tests execute the actual LuCI module, including the exact
conflicted-request confirmation. FIT installed-path checks and fixtures include
the new page and S98 service; validation failures remain advisory for uploads.

## Device acceptance — 2026-12-15

Source and native binaries were exercised on `192.168.3.131`. Original binaries,
NAS, cell status and SQLite backup are in `/root/backup-radio-20261215/`.
Full raw task results are in project-root `research/radio-policy-20261215/`.

| Scenario | Actual result |
|---|---|
| Auto / SA strategy / custom SA list | Exact readback, n41/PCI928, data restored |
| LTE conflicting with original NR cell lock | Rejected before netifd down/SET |
| Clear lock and apply LTE | LTE B3/PCI135; exact readback and data restored |
| Explicit WDS down/up after LTE selection | LTE mode retained on reconnect |
| SA-only | NR n41/PCI928 and data restored |
| Restore previous LTE configuration | LTE B8/PCI91 and data restored |
| Auto / SA+NSA / LTE-first search | NR mode0 and full LTE-first order read back; n41/data restored |
| Restore all-supported bands | Preserved mode, NR strategy and search priority |
| NSA strategy | NR mode1 read back; actual LTE B3 fallback/data restored; an NSA bearer was not observed |
| Restore original NAS | Original six owned fields restored; NR n41/data restored |

Initial LTE-only tests intentionally remained failures because GET normalized a
single-entry order into `[LTE,NR]`. Both failures rolled back NAS, original NR
cell lock and data. Their rejected GET is retained. The CKB01-specific encoder
and fixture were corrected to the observed two-entry order, then LTE-only was
retested successfully. Readback checks were retained in full.

After testing, the original NR target 504990/PCI928/SCS30/NCI21794766949 was
restored and independently verified. Temporary test policy history was replaced
with the original snapshot, so the Restore button does not select a bench-only
mode. Unit-specific policy and evidence remain outside generic firmware sources.
