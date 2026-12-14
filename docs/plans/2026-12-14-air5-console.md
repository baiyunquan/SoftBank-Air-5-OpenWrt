# Air 5 dedicated console implementation

Approved conversational plan, 2026-12-14. Keep the existing C WDS owner and
kernel/OEM/heartbeat/network fixes. Add a C management daemon using libqmi,
QRTR, ubus and SQLite. Reuse QModem Next UI/components and SMS codecs; use
wwand's WMS patterns, not its daemon. Only n41 SA scan/lock is enabled;
other lock modes are explicit NOT_IMPLEMENTED placeholders. Provide complete
SMS receive/send/reply/multipart/history and actual reported antenna metrics.
Remove MM from the normal image only after replacement validation. Never send
test SMS without a user-selected recipient. Preserve the existing 14 messages.
All firmware validators are advisory and must retain ITB/IMG/log uploads.

### Task 1: SMS and telemetry foundations

Write failing host tests for persisted SMS deduplication, ICCID isolation,
multipart handling, deletion/index reuse, send idempotency, timestamps and
typed TX/RX metrics. Adapt the reference PDU codec and implement tested
SQLite storage plus metrics decoding. Preserve source attribution.

Expected: host tests exercise real code and pass; existing modem/cell tests pass.
Commit: feat(ckb01): add SMS storage, PDU codec and radio telemetry

### Task 2: Native management daemon and jobs

Implement an asynchronous GLib/libqmi daemon with ubus objects ckb01.modem,
ckb01.cell, ckb01.sms and ckb01.job. Keep netifd/ckb01-session WDS ownership.
Use QMI14/proxy after the ready gate, bounded subscriptions/polling and explicit
cleanup. Run cell CLI as a separate cancellable task with restoration grace.
Implement WMS stored/transfer notifications, persistence before ACK, list/read,
mark-read/delete and idempotent multipart sends. No reset/reconfiguration loops.

Expected: cross-build and host contracts pass; actual read-only QMI and SMS
import on hardware work before any write operation is enabled.
Commit: feat(ckb01): add native QMI management daemon and asynchronous jobs

### Task 3: Air 5 LuCI UI

Adapt QModem Next overview/CSS/SMS conversation components under Air 5 names.
Create overview, antenna/signal, n41 cells and SMS inbox/conversation views.
Typed Air 5 RPC adapter translates into UI display models, never QModem/AT/MM.
Preserve old cell route/API; disabled LTE/other NR placeholders never send QMI.
Test real view RPC arguments, unknown metrics, paging, replies and task states.

Expected: DOM/RPC tests and syntax checks pass; actual browser smoke passes.
Commit: feat(luci): add dedicated Air 5 signal, cell and SMS console

### Task 4: Packaging, persistence and migration

Install daemon/init/config/ACLs, preserve SQLite and recovery data across
firmware updates, remove duplicate libffi recipe and select MM-free normal
image. Synchronize actual FIT installed paths/fixtures and advisory CI checks.
Back up live files/messages/config, deploy reversible delta, disable MM without
changing the active WDS bearer, validate read-only operation before cell tests.

Expected: full tests pass, compiled artifacts upload even on validator mismatch.
Commit: build(ckb01): package dedicated console and preserve its persistent data

### Task 5: Hardware acceptance and delivery

Verify existing messages, controlled n41 scan/restore/lock/clear, UI and data
regression. Receive/send tests need actual incoming SMS/user-selected recipient;
cold boots need physical power. Record pending acceptance honestly. Run a
30-minute stability window where possible, final independent review, push the
complete branch, integrate the authorized master lineage and build Actions.

Expected: commits, build URLs, hashes and measured/pending acceptance documented.

## Shared interfaces and defaults

CLI stays usable independently. Daemon reads cached state every 5 seconds and
WMS notifications plus a 60-second resync. Database /etc/ckb01-modem/sms.db is
USB-root persistent; RAM fallback advertises volatile history. Jobs carry IDs,
phase, errors and restoration status. n41 current baseline 504990/928/SCS30.
No automatic target replay on whole-board reboot. Explicit local archive delete
and module source delete are separate. No unrelated NV/MBN/band unlock work.

## Verification

Run all scripts/tests/test_ckb01_*.py, real LuCI DOM tests, native cross-build,
compiled rootfs/FIT checks, and actual ubus/browser/hardware checks. Preserve
user changes outside this worktree. Existing branch base is 657e1733, four
commits ahead of master; do not lose those fixes during integration.
