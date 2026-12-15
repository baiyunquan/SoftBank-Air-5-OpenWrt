# Air 5 dedicated cellular console

The firmware uses two separate C programs. `ckb01-modem` / `ckb01-session`
retain the hardware-tested WDS/raw-IP/QMAPv5/rmnet path. `ckb01-modemd` is an
asynchronous GLib/libqmi management service with ubus and SQLite, owning only
its NAS/DMS/UIM/WMS clients through the existing qmi-proxy. It never resets MHI,
changes MBN or replaces the data-session owner. QRTR/management/QMI14 still
must pass the existing boot gate. No ModemManager, wwand daemon or AT adapter
is needed in the normal image.

## Pages

Under the independent LuCI top-bar **Modem** category:

- **Air 5 蜂窝概览**: actual module/SIM, LTE/NR service identity, IPv4/IPv6/DNS.
- **Air 5 制式与频段**: dedicated LTE/NR mode, SA/NSA strategy, search priority
  and band cards through native `ckb01.radio`. See [radio policy](CKB01_RADIO_POLICY.md).
- **Air 5 信号与天线**: RSRP/RSRQ/SINR, bandwidth/ARFCN, NAS RX0/RX1 and TX,
  with a browser-local ten-minute chart. Unknown is distinct from zero.
  RX indices have no measured mapping to physical connectors. CQI/MCS/BLER
  remain unknown when the firmware does not report them.
- **Air 5 小区扫描与锁定**: automatic LTE/NR-SA selection, cell measurements/scanning, measured NR SCS,
  exact configuration/serving verification, cancel-and-restore and explicit
  interrupted-operation recovery. LTE uses PCI/EARFCN; NR uses PCI/NR-ARFCN,
  the actual band and identity-scoped SCS. There are no disabled RAT placeholders.
- **Air 5 短信信箱**: ICCID-scoped receive/send/reply, GSM7 and Chinese UTF-16
  multipart, unread, global history search, conversation/message pagination,
  local archive deletion and separately confirmed module-source deletion.

The old `/admin/network/ckb01-*` URLs redirect to `/admin/modem/*`. Only native ubus objects
serve it. Frontend table/CSS and conversation patterns reference QModem Next;
source/license notices are retained under the LuCI package.

## API and persistence

`ckb01.modem`: status / metrics / capabilities (cached, no scan side effects).
`ckb01.cell`: status / job / start. Actions scan, lock, clear, recover; LTE or NR SA follows current serving.
`ckb01.job`: get / cancel by UUID. Cancellation allows the CLI 70 seconds to
restore; procd termination allows 90 seconds. Raw QMI evidence is retained.
`ckb01.sms`: status / conversations / list / sync / send / mark_read / delete.
IDs are strings in RPC calls. send requires a stable `request_id`; repeat IDs
with a different recipient/text are rejected. A module ACK means submitted,
not delivered. Unknown/partial sends are never silently retried.

SQLite `/etc/ckb01-modem/sms.db` is durable on AIR5ROOT. WAL/FULL, raw PDU,
source store/index, concat metadata and tombstones are retained. Same PDU in
ME/SM is one logical message. EF_ICCID is re-read before sends/deletion/sync;
UIM card-status indications invalidate in-flight card operations. Empty WMS
list tags require explicit MT_READ/MT_NOT_READ on this MPSS; unsupported SM
storage errors do not discard imported NV messages. Raw-transfer ACK follows
successful persistence. The module's SMS storage route is not reconfigured.

Use `ckb01-sms-backup /root/my-sms-backup` for a consistent hot snapshot.
The maintained `scripts/update-air5-firmware.py` and manual
`ckb01-sdx55-upgrade` use the backup API during live-root migration. Upgrade
keep lists include the database and recovery folder. For other backup tools,
stop the console or use its backup helper; copying only an active sms.db is
insufficient. RAM-root operation is explicitly shown as volatile history.

Cell recovery records the original exact 74-byte identity before clearing a
lock. `CKB01_CELL_RECOVERY_FILE` tells the CLI to persist a journal; inability
to save prevents scanning. Recovery is explicit, verifies host boot ID,
checks the module-reported band and verifies exact readback plus serving identity.
Whole-board reboot never replays a saved target.

## Live delta and rollback

The read-only baseline (14 original messages, MM JSON, network configuration)
and previous CLI/MM activation files are at
`/root/backup-air5-console-20261214/` on the test unit. MM is disabled and its
D-Bus/menu activation files are retained there; current C WDS PID was not
restarted. Restore those files and enable/start modemmanager only after
stopping ckb01-console if a rollback is required. No SDX55 partition, firmware,
NV, MBN, SIM lock or band setting is modified by this console work.

Formal firmware builds use actual OpenWrt staging libraries. The optional
local bench cross-build helper links against ABI stubs only at build time;
those stubs must NEVER be deployed. Live bench binary embeds SQLite to avoid
upgrading libraries under an active connection. The firmware package uses
OpenWrt libsqlite3 instead.

## Validation

Run the native Python suites and both JavaScript DOM/RPC tests. CI checks
actual compiled initramfs paths and libraries, FIT content/hash/memory limits,
USB filesystem contents and root ownership. Validator mismatches warn and
retain raw ITB, available IMG and logs; actual compilation errors are separate.
Hardware evidence and unperformed acceptance are recorded in
`docs/CKB01_CONSOLE_ACCEPTANCE.md`.
