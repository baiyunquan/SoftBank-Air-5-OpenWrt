# Reused source

`vendor/pdu.c`, `vendor/ucs2_to_utf8.c`, and `vendor/qmodem-sms/pdu.h` are
copied from FUjr/QModem commit cf4185d, application/libqmodem-sms/src.
Their original copyright and per-file provenance are retained. The package
identifies the shared codec as Apache-2.0; consult each file for its origins.

The bounded SMS-DELIVER decoder follows the GSM7/UDH/SCTS model in
ddimension/wwand 56ca19ad1dde78985a9cf0922c02d221fd1360c4
(`src-ucode/sms_pdu.uc`, GPL-2.0-only). No wwand daemon is installed.
The store follows QModem's source/segment/logical-message separation and
adds ICCID-scoped history and durable send idempotency.

The Air 5 daemon/UI are separate programs from the existing GPL-2.0-only
cell/WDS CLI, communicating through process invocation and QMI/ubus.
