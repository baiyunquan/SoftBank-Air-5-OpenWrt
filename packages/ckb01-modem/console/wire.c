/* SPDX-License-Identifier: GPL-2.0-or-later
 * WMS layout: libqmi 1.38 qmi-service-wms.json and wwand 56ca19ad.
 */
#include "console.h"
#include <string.h>
static unsigned u16(const guint8 *p) { return p[0] | (p[1] << 8); }
static guint32 u32(const guint8 *p) {
  guint32 v;
  memcpy(&v, p, 4);
  return GUINT32_FROM_LE(v);
}
json_object *air_iccid_decode(const char *hex) {
  GByteArray *b = air_unhex(hex);
  json_object *o = NULL;
  if (b && b->len >= 3 && b->len <= 24 && u16(b->data) == b->len - 2) {
    GString *id = g_string_new(NULL);
    static const char h[] = "0123456789abcdef";
    for (unsigned i = 2; i < b->len; i++) {
      g_string_append_c(id, h[b->data[i] & 15]);
      g_string_append_c(id, h[b->data[i] >> 4]);
    }
    while (id->len && id->str[id->len - 1] == 'f')
      g_string_truncate(id, id->len - 1);
    if (id->len) {
      o = air_ok();
      air_text(o, "iccid", id->str);
    }
    g_string_free(id, TRUE);
  }
  if (b)
    g_byte_array_unref(b);
  return o ? o : air_error("INVALID_ICCID", "Malformed UIM ICCID read result");
}
char *air_wms_list_input(unsigned storage, int tag) {
  return tag < 0
             ? g_strdup_printf("010100%02x12010001", storage)
             : g_strdup_printf("010100%02x110100%02x12010001", storage, tag);
}
json_object *air_wms_list_decode(const char *hex) {
  GByteArray *b = air_unhex(hex);
  json_object *o = NULL;
  if (b && b->len >= 4 && u32(b->data) <= 4096 &&
      4 + (uint64_t)u32(b->data) * 5 == b->len) {
    o = air_ok();
    json_object *a = json_object_new_array();
    for (unsigned i = 4; i < b->len; i += 5) {
      json_object *e = json_object_new_object();
      air_num(e, "index", u32(b->data + i));
      air_num(e, "tag", b->data[i + 4]);
      json_object_array_add(a, e);
    }
    json_object_object_add(o, "entries", a);
  }
  if (b)
    g_byte_array_unref(b);
  return o ? o : air_error("INVALID_WMS", "Truncated WMS list/count");
}
json_object *air_wms_raw_decode(const char *hex) {
  GByteArray *b = air_unhex(hex);
  json_object *o = NULL;
  if (b && b->len >= 4 && u16(b->data + 2) <= 256 &&
      4 + u16(b->data + 2) == b->len) {
    o = air_ok();
    air_num(o, "tag", b->data[0]);
    air_num(o, "format", b->data[1]);
    char *h = air_hex(b->data + 4, b->len - 4);
    air_text(o, "pdu", h);
    g_free(h);
  }
  if (b)
    g_byte_array_unref(b);
  return o ? o : air_error("INVALID_WMS", "Truncated WMS raw message");
}
json_object *air_wms_event_decode(const char *hex) {
  GByteArray *b = air_unhex(hex);
  json_object *o = NULL;
  if (!b)
    return air_error("INVALID_WMS", "Malformed WMS event");
  for (unsigned i = 0; i < b->len;) {
    if (i + 3 > b->len)
      goto bad;
    unsigned type = b->data[i], n = u16(b->data + i + 1);
    i += 3;
    if (i + n > b->len)
      goto bad;
    const guint8 *p = b->data + i;
    if (type == 0x10) {
      if (n != 5)
        goto bad;
      if (o)
        json_object_put(o);
      o = air_ok();
      air_text(o, "kind", "stored");
      air_num(o, "storage", p[0]);
      air_num(o, "index", u32(p + 1));
    }
    if (type == 0x11) {
      if (n < 8 || u16(p + 6) > 256 || 8 + u16(p + 6) != n)
        goto bad;
      if (o)
        json_object_put(o);
      o = air_ok();
      air_text(o, "kind", "transfer");
      air_bool(o, "ack_required", p[0] == 0);
      air_num(o, "transaction", u32(p + 1));
      air_num(o, "format", p[5]);
      char *h = air_hex(p + 8, n - 8);
      air_text(o, "pdu", h);
      g_free(h);
    }
    i += n;
  }
  g_byte_array_unref(b);
  return o ? o
           : air_error("IGNORED_EVENT",
                       "WMS event carries no point-to-point message");
bad:
  g_byte_array_unref(b);
  if (o)
    json_object_put(o);
  return air_error("INVALID_WMS", "Truncated WMS event");
}
