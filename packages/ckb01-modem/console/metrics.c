/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "console.h"
#include <libqmi-glib.h>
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

json_object *air_rf_decode(const char *extended, const char *bandwidth) {
  GByteArray *b = air_unhex(extended), *w = air_unhex(bandwidth);
  json_object *o = air_ok();
  if (b && b->len >= 1 && b->data[0] && b->len == 1 + b->data[0] * 7U) {
    unsigned iface = b->data[1], band = b->data[2] | (b->data[3] << 8);
    const char *name = qmi_nas_active_band_get_string(band);
    air_text(o, "rat", iface == 12 ? "nr" : iface == 8 ? "lte" : "other");
    air_text(o, "band_name", name);
    air_num(o, "band_enum", band);
    if (name) {
      const char *dash = strrchr(name, '-');
      char *end = NULL;
      if (dash) {
        long n = strtol(dash + 1, &end, 10);
        if (end && !*end && n > 0)
          air_num(o, "band", n);
      }
    }
    air_num(o, "arfcn", u32(b->data + 4));
  } else {
    air_bool(o, "ok", FALSE);
    air_text(o, "error", "No valid extended RF band information");
  }
  if (w && w->len >= 6 && w->len == 1 + w->data[0] * 5U) {
    unsigned val = u32(w->data + 2);
    const char *name = qmi_nas_dl_bandwidth_get_string(val);
    air_num(o, "bandwidth_enum", val);
    air_text(o, "bandwidth_name", name);
    if (name && g_str_has_prefix(name, "5gnr-")) {
      char *end = NULL;
      long n = strtol(name + 5, &end, 10);
      if (end && !*end && n > 0)
        air_num(o, "bandwidth_mhz", n);
    }
  }
  if (b)
    g_byte_array_unref(b);
  if (w)
    g_byte_array_unref(w);
  return o;
}
