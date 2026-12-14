/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "console.h"
#include <string.h>
static guint32 u32(const guint8 *p) {
  guint32 v;
  memcpy(&v, p, 4);
  return GUINT32_FROM_LE(v);
}
static void value(json_object *o, const char *key, gint32 v, double scale,
                  gboolean valid) {
  json_object_object_add(o, key,
                         valid && v != G_MAXINT32 && v != G_MININT32
                             ? json_object_new_double(v * scale)
                             : NULL);
}
json_object *air_txrx_decode(const char *hex) {
  GByteArray *b = air_unhex(hex);
  if (!b)
    return air_error("INVALID_TLV", "Invalid TX/RX hex");
  json_object *o = air_ok(), *rx = json_object_new_array();
  json_object_object_add(o, "rx", rx);
  for (size_t i = 0; i < b->len;) {
    if (i + 3 > b->len)
      goto bad;
    unsigned type = b->data[i], n = b->data[i + 1] | (b->data[i + 2] << 8);
    i += 3;
    if (i + n > b->len)
      goto bad;
    const guint8 *p = b->data + i;
    if (type == 0x10 || type == 0x11 || type == 0x15 || type == 0x16) {
      if (n != 21)
        goto bad;
      json_object *r = json_object_new_object();
      air_num(r, "index", type <= 0x11 ? type - 0x10 : type - 0x13);
      air_bool(r, "tuned", p[0]);
      value(r, "power_dbm", (gint32)u32(p + 1), .1, p[0]);
      value(r, "ecio_db", (gint32)u32(p + 5), .1, p[0]);
      value(r, "rsrp_dbm", (gint32)u32(p + 13), .1, p[0]);
      json_object_object_add(r, "phase_degrees",
                             p[0] && u32(p + 17) != G_MAXUINT32
                                 ? json_object_new_double(u32(p + 17) * .01)
                                 : NULL);
      json_object_array_add(rx, r);
    } else if (type == 0x12) {
      if (n != 5)
        goto bad;
      json_object *t = json_object_new_object();
      air_bool(t, "in_traffic", p[0]);
      value(t, "power_dbm", (gint32)u32(p + 1), .1, p[0]);
      json_object_object_add(o, "tx", t);
    }
    i += n;
  }
  g_byte_array_unref(b);
  return o;
bad:
  g_byte_array_unref(b);
  json_object_put(o);
  return air_error("INVALID_TLV", "Truncated TX/RX response");
}
