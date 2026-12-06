#include "modem.h"
#include <stdio.h>
#include <string.h>
extern json_object *probe_transport(Modem *) __attribute__((weak));
extern bool confirm_data_format(Modem *, guint32) __attribute__((weak));
extern bool bind_wds(Modem *, guint32, unsigned) __attribute__((weak));
static const char *format_mode;
static unsigned format_queries;
static bool bind_mode;
static unsigned bind_calls;
static guint32 read_le32(const guint8 *p) {
  return (guint32)p[0] | ((guint32)p[1] << 8) | ((guint32)p[2] << 16) |
         ((guint32)p[3] << 24);
}
QmiMessage *__wrap_request(Modem *m, guint8 svc, guint16 msg, GError **e) {
  (void)m; (void)e;
  return qmi_message_new(svc, 1, 1, msg);
}
json_object *__wrap_execute(Modem *m, QmiMessage *q, bool pdc, GError **e) {
  (void)m; (void)pdc; (void)e;
  if (format_mode) {
    guint8 svc = qmi_message_get_service(q);
    guint16 msg = qmi_message_get_message_id(q);
    guint16 length = 0;
    if (format_queries == 0) {
      if (svc != 26 || msg != 0x20)
        return failure("expected WDA SET first");
      const guint8 *qos = qmi_message_get_raw_tlv(q, 0x10, &length);
      if (!qos || length != 1 || qos[0] != 0)
        return failure("bad WDA SET qos");
      const guint8 *ll = qmi_message_get_raw_tlv(q, 0x11, &length);
      if (!ll || length != 4 || read_le32(ll) != 2)
        return failure("bad WDA SET link layer");
      const guint8 *ul = qmi_message_get_raw_tlv(q, 0x12, &length);
      if (!ul || length != 4 || read_le32(ul) != 9)
        return failure("bad WDA SET ul protocol");
      const guint8 *dl = qmi_message_get_raw_tlv(q, 0x13, &length);
      if (!dl || length != 4 || read_le32(dl) != 9)
        return failure("bad WDA SET dl protocol");
      const guint8 *dmd = qmi_message_get_raw_tlv(q, 0x15, &length);
      if (!dmd || length != 4 || read_le32(dmd) != 20)
        return failure("bad WDA SET dl max datagrams");
      const guint8 *dms = qmi_message_get_raw_tlv(q, 0x16, &length);
      if (!dms || length != 4 || read_le32(dms) != 16384)
        return failure("bad WDA SET dl max size");
      const guint8 *ep = qmi_message_get_raw_tlv(q, 0x17, &length);
      if (!ep || length != 8 || read_le32(ep) != 3 || read_le32(ep + 4) != 4)
        return failure("wrong WDA SET endpoint");
      format_queries++;
      if (!strcmp(format_mode, "raw"))
        return json_tokener_parse("{\"ok\":true,\"qos_header\":0,\"link_layer\":2,\"uplink_aggregation\":0,\"downlink_aggregation\":0,\"downlink_max_datagrams\":0,\"downlink_max_size\":0}");
      if (!strcmp(format_mode, "qmapv1"))
        return json_tokener_parse("{\"ok\":true,\"qos_header\":0,\"link_layer\":2,\"uplink_aggregation\":5,\"downlink_aggregation\":5,\"downlink_max_datagrams\":20,\"downlink_max_size\":16384}");
      return json_tokener_parse("{\"ok\":true,\"qos_header\":0,\"link_layer\":2,\"uplink_aggregation\":9,\"downlink_aggregation\":9,\"downlink_max_datagrams\":20,\"downlink_max_size\":16384}");
    }
    if (format_queries == 1) {
      if (svc != 26 || msg != 0x21)
        return failure("expected WDA GET second");
      const guint8 *ep = qmi_message_get_raw_tlv(q, 0x10, &length);
      if (!ep || length != 8 || read_le32(ep) != 3 || read_le32(ep + 4) != 4)
        return failure("wrong WDA GET endpoint");
      format_queries++;
      if (!strcmp(format_mode, "get_mismatch"))
        return json_tokener_parse("{\"ok\":true,\"qos_header\":0,\"link_layer\":2,\"uplink_aggregation\":0,\"downlink_aggregation\":0,\"downlink_max_datagrams\":0,\"downlink_max_size\":0}");
      return json_tokener_parse("{\"ok\":true,\"qos_header\":0,\"link_layer\":2,\"uplink_aggregation\":9,\"downlink_aggregation\":9,\"downlink_max_datagrams\":20,\"downlink_max_size\":16384}");
    }
    return failure("unexpected extra format query");
  }
  if (bind_mode) {
    guint8 svc = qmi_message_get_service(q);
    guint16 msg = qmi_message_get_message_id(q);
    guint16 length = 0;
    if (svc != 1)
      return failure("expected WDS service");
    if (bind_calls % 2 == 0) {
      if (msg != 0xa2)
        return failure("expected WDS BIND MUX");
      const guint8 *ep = qmi_message_get_raw_tlv(q, 0x10, &length);
      if (!ep || length != 8 || read_le32(ep) != 3 || read_le32(ep + 4) != 4)
        return failure("wrong WDS BIND endpoint");
      const guint8 *mux = qmi_message_get_raw_tlv(q, 0x11, &length);
      if (!mux || length != 1 || mux[0] != 128)
        return failure("wrong WDS BIND mux_id");
      const guint8 *ctype = qmi_message_get_raw_tlv(q, 0x13, &length);
      if (!ctype || length != 4 || read_le32(ctype) != 1)
        return failure("wrong WDS BIND client_type");
    } else {
      if (msg != 0x4d)
        return failure("expected WDS SET IP FAMILY");
      const guint8 *fam = qmi_message_get_raw_tlv(q, 0x01, &length);
      guint8 expected_fam = bind_calls == 1 ? 4 : 6;
      if (!fam || length != 1 || fam[0] != expected_fam)
        return failure("wrong WDS IP family");
    }
    bind_calls++;
    return json_tokener_parse("{\"ok\":true,\"protocol_error\":0}");
  }
  if (qmi_message_get_service(q) == 2 && qmi_message_get_message_id(q) == 0x23)
    return json_tokener_parse("{\"ok\":true,\"raw_hex\":\"revision-response\"}");
  if (qmi_message_get_service(q) == 11 && qmi_message_get_message_id(q) == 0x2f)
    return failure("SIM personalization locked");
  return failure("unexpected query: transport probe must be read-only");
}
int main(int argc, char **argv) {
  if (argc == 3 && !strcmp(argv[1], "format")) {
    if (!confirm_data_format) { puts("format confirmation not implemented"); return 1; }
    format_mode=argv[2]; Modem m={0};
    bool ok=confirm_data_format(&m,!strcmp(format_mode,"wrong_endpoint") ? 5 : 4);
    bool expected_ok = !strcmp(format_mode, "qmapv5");
    unsigned expected_queries = !strcmp(format_mode, "wrong_endpoint") ? 0U
      : (!strcmp(format_mode, "raw") || !strcmp(format_mode, "qmapv1")) ? 1U : 2U;
    return ok == expected_ok && format_queries == expected_queries ? 0 : 1;
  }
  if (argc == 2 && !strcmp(argv[1], "bind")) {
    if (!bind_wds) { puts("bind_wds not implemented"); return 1; }
    bind_mode = true;
    Modem m = {0};
    if (!bind_wds(&m, 4, 4) || !bind_wds(&m, 4, 6) || bind_calls != 4)
      return 1;
    return 0;
  }
  if (argc == 2 && !strcmp(argv[1], "transport")) {
    if (!probe_transport) { puts("transport probe not implemented"); return 1; }
    Modem m = {0};
    json_object *o = probe_transport(&m);
    puts(json_object_to_json_string(o));
    int rc = good(o) ? 0 : 1;
    json_object_put(o);
    return rc;
  }
  if (argc == 3 && !strcmp(argv[1], "discover")) {
    json_object *o = discover_at(argv[2]);
    puts(json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN));
    json_object_put(o);
    return 0;
  }
  if (argc == 2 && !strcmp(argv[1], "pdc")) {
    GByteArray *b = hex_decode("04010022000c0001020000001004002a000000", NULL);
    QmiMessage *r = qmi_message_new_from_data(36, 7, b, NULL);
    g_byte_array_unref(b);
    QmiMessage *q = qmi_message_new(36, 7, 9, 0x22);
    if (!r || !pdc_matches(r, q, 42) || pdc_matches(r, q, 43))
      return 1;
    qmi_message_unref(q);
    q = qmi_message_new(36, 8, 9, 0x22);
    if (pdc_matches(r, q, 42))
      return 2;
    qmi_message_unref(q);
    q = qmi_message_new(36, 7, 9, 0x27);
    if (pdc_matches(r, q, 42))
      return 3;
    qmi_message_unref(q);
    qmi_message_unref(r);
    return 0;
  }
  return 2;
}
