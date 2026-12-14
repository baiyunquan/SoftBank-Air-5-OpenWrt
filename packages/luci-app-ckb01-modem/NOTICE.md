# Frontend provenance

QModem Next, repository `FUjr/QModem`, local reference commit
`cf4185da37e4b4c55d91508b359baaccb0ed8a86`.
- `ckb01/widgets.js`: LuciTable component adapted from
  `view/qmodem/overview.js`; table rows, titles and progress handling retained.
- `ckb01/console.css`: QModem Next additional styles retained, with Air 5
  responsive inbox, chart and card additions.
- Inbox/conversation layout follows QModem Next `sms.js` and
  `sms_conversation.js`; API, paging, timestamps and events use our native backend.

The reference LuCI package Makefile explicitly declares GPLv3. Its repository
root license separately states MPL-2.0 with an upstream noncommercial addition,
retained verbatim in LICENSE.QModem. Preserve its original notices and this
attribution. No QModem AT backend or multi-modem configuration is installed.
