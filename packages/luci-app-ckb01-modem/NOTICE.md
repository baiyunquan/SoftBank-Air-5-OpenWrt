# Frontend provenance

QModem Next, repository `FUjr/QModem`, local reference commit
`cf4185d` (full SHA recorded by `git -C reference/QModem rev-parse HEAD`).
- `ckb01/widgets.js`: LuciTable component adapted from
  `view/qmodem/overview.js`; table rows, titles and progress handling retained.
- `ckb01/console.css`: QModem Next additional styles retained, with Air 5
  responsive inbox, chart and card additions.
- Inbox/conversation layout follows QModem Next `sms.js` and
  `sms_conversation.js`; API, paging, timestamps and events use our native backend.

Reference license GPL-3.0-or-later. Preserve its original notices and this
attribution. No QModem AT backend or multi-modem configuration is installed.
