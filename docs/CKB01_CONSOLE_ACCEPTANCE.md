# Air 5 console hardware acceptance — 2026-12-14

| Item | Observed result |
|---|---|
| Native QMI14 NAS/DMS/UIM/WMS | Live queries and cached ubus/HTTP RPC pass |
| Original SMS preservation | All 14 logical messages complete; exact text match against MM backup |
| Chinese long SMS | Two parts accepted by modem; corrected user-specified recipient retested successfully; handset delivery/reply not yet confirmed |
| Native n41 scan | Five cells returned; exact original configuration and serving 504990 / PCI928 / SCS30 restored |
| Clear / lock | Clear acknowledged with measured empty-query quirk retained; lock exact readback and serving verification pass |
| Cancellation | Host transaction test restores and verifies serving; live scan finished before cancellation could be issued, so live cancellation remains pending |
| Explicit same-boot recovery | Native transaction tests pass, stale boot rejected; forced hardware interruption not performed |
| MM replacement | MM monitor/service and D-Bus activation disabled with backups; native console persistent service running; C WDS PID retained |
| Stability | 31 samples across 1800 seconds: control ready, cellular up, rmnet_data0 ping successful in every sample; WDS PID 5367 retained |
| Web routing | Authenticated HTTP ubus calls pass; four JS resources HTTP200; dedicated top-bar Modem category, old Network URLs alias to it |
| Signal charts | Initial single-point invisibility reproduced; SVG markers, numeric/unit Y axes and ten-minute X axes added; actual render/RPC regression test passes |
| Browser visual acceptance | Not performed: no browser surface available; earlier DOM tests did not cover plotting visibility and were insufficient. New tests cover initial marker and labelled axes |
| Boot cycles | Three cold / three warm boot acceptance not performed in this run |

Local private evidence is in `research/air5-console-20261214/` in the parent
workspace; SMS text, phone numbers, ICCID and IMEI are not copied into this repo.
Formal build hashes are supplied by Actions artifacts, not by bench binaries.

The requested independent review could not run: the reviewer returned an
account usage-limit error without a verdict. Author review and regression
tests are completed, but are not represented as independent approval.
