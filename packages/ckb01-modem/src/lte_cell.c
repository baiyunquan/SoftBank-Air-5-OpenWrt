/* SPDX-License-Identifier: GPL-2.0-only */
#include "modem.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#ifndef CKB01_CELL_LOCK
#define CKB01_CELL_LOCK "/var/lock/ckb01-radio.lock"
#endif
#ifndef CKB01_LOCK_OBSERVE_US
#define CKB01_LOCK_OBSERVE_US 90000000
#endif
static unsigned u16(const guint8 *p) { return p[0] | p[1] << 8; }
static guint32 u32(const guint8 *p) {
  return u16(p) | (guint32)u16(p + 2) << 16;
}
static void num(json_object *o, const char *k, int64_t v) {
  json_object_object_add(o, k, json_object_new_int64(v));
}
static void text(json_object *o, const char *k, const char *v) {
  json_object_object_add(o, k, json_object_new_string(v));
}
static void flag(json_object *o, const char *k, bool v) {
  json_object_object_add(o, k, json_object_new_boolean(v));
}
static json_object *call(Modem *m, QmiMessage *q) {
  GError *e = NULL;
  json_object *o = q ? execute(m, q, false, &e) : NULL;
  if (q)
    qmi_message_unref(q);
  if (!o)
    o = failure(e ? e->message : "NAS unavailable");
  g_clear_error(&e);
  return o;
}
static GByteArray *field(json_object *o, const char *key) {
  json_object *t = NULL;
  json_object_object_get_ex(o, "tlvs", &t);
  return hex_decode(jstr(t, key), NULL);
}
static void plmn(char out[8], const guint8 *p) {
  unsigned d[] = {p[0] & 15, p[0] >> 4, p[1] & 15,
                  p[2] & 15, p[2] >> 4, p[1] >> 4};
  for (unsigned i = 0; i < 5; i++)
    out[i] = d[i] < 10 ? '0' + d[i] : '?';
  out[5] = 0;
  if (d[5] < 10) {
    out[5] = '0' + d[5];
    out[6] = 0;
  }
}
json_object *cell_lte_decode(const guint8 *p, size_t n) {
  if (n < 19 || n != 19 + 10U * p[18])
    return failure("Invalid LTE measurement length");
  json_object *o = json_object_new_object(), *s = json_object_new_object(),
              *cells = json_object_new_array();
  char net[8], eci[32];
  plmn(net, p + 1);
  snprintf(eci, sizeof(eci), "%u", u32(p + 6));
  flag(o, "ok", true);
  flag(s, "ok", u16(p + 12) <= 503);
  flag(s, "sa", false);
  text(s, "rat", "lte");
  text(s, "plmn", net);
  text(s, "eci", eci);
  num(s, "pci", u16(p + 12));
  num(s, "arfcn", u16(p + 10));
  num(s, "tac", u16(p + 4));
  for (unsigned i = 0; i < p[18]; i++) {
    const guint8 *v = p + 19 + 10 * i;
    if (u16(v) > 503) {
      json_object_put(o);
      json_object_put(s);
      json_object_put(cells);
      return failure("Invalid LTE PCI");
    }
    json_object *c = json_object_new_object(), *nets = json_object_new_array(),
                *ids = json_object_new_array();
    text(c, "rat", "lte");
    num(c, "pci", u16(v));
    num(c, "arfcn", u16(p + 10));
    json_object_array_add(nets, json_object_new_string(net));
    if (u16(v) == u16(p + 12))
      json_object_array_add(ids, json_object_new_string(eci));
    json_object_object_add(c, "plmns", nets);
    json_object_object_add(c, "ncis", ids);
    json_object_object_add(
        c, "rsrp",
        (gint16)u16(v + 4) == G_MAXINT16
            ? NULL
            : json_object_new_double((gint16)u16(v + 4) * .1));
    json_object_object_add(c, "rsrq",
                           json_object_new_double((gint16)u16(v + 2) * .1));
    if (u16(v) == u16(p + 12)) {
      json_object_object_add(s, "rsrp",
                             json_object_new_double((gint16)u16(v + 4) * .1));
      json_object_object_add(s, "rsrq",
                             json_object_new_double((gint16)u16(v + 2) * .1));
    }
    json_object_array_add(cells, c);
  }
  json_object_object_add(o, "serving", s);
  json_object_object_add(o, "cells", cells);
  return o;
}
json_object *cell_lte_query(Modem *m) {
  json_object *o = call(m, request(m, 3, 0xd7, NULL));
  GByteArray *b = field(o, "10");
  json_object *list = json_object_new_array();
  if (good(o) && (!b || b->len < 1 || b->len != 1U + 4 * b->data[0])) {
    flag(o, "ok", false);
    text(o, "error", "Invalid LTE lock list");
  }
  if (good(o)) {
    text(o, "rat", "lte");
    text(o, "lock_state", b->data[0] ? "cell" : "unlocked");
    for (unsigned i = 0; i < b->data[0]; i++) {
      json_object *t = json_object_new_object();
      num(t, "pci", u16(b->data + 1 + 4 * i));
      num(t, "arfcn", u16(b->data + 3 + 4 * i));
      if (i == 0)
        json_object_object_add(o, "target", json_object_get(t));
      json_object_array_add(list, t);
    }
  }
  json_object_object_add(o, "targets", list);
  if (b)
    g_byte_array_unref(b);
  return o;
}
static json_object *set_list(Modem *m, GByteArray *b) {
  QmiMessage *q = request(m, 3, 0xaf, NULL);
  if (q) {
    qmi_message_add_raw_tlv(q, 1, b->data, b->len, NULL);
    add8(q, 0x10, 1);
  }
  return call(m, q);
}
static json_object *apply(Modem *m, GByteArray *b, json_object *expected,
                          unsigned timeout) {
  json_object *o = json_object_new_object(), *ack = set_list(m, b),
              *back = cell_lte_query(m);
  GByteArray *actual = field(back, "10");
  bool exact = good(ack) && good(back) && actual && actual->len == b->len &&
               !memcmp(actual->data, b->data, b->len);
  if (actual)
    g_byte_array_unref(actual);
  json_object_object_add(o, "response", ack);
  json_object_object_add(o, "readback", back);
  flag(o, "readback_matches", exact);
  unsigned count = 0;
  json_object *s = NULL;
  if (expected && b->data[0]) {
    gint64 until = g_get_monotonic_time() + (gint64)timeout;
    while (exact && g_get_monotonic_time() < until &&
           (m->shutting_down || !modem_stopping)) {
      if (s) {
        json_object_put(s);
      }
      s = cell_serving(m);
      bool same = good(s) && !strcmp(jstr(s, "rat"), "lte") &&
                  jint(s, "pci") == jint(expected, "pci") &&
                  jint(s, "arfcn") == jint(expected, "arfcn") &&
                  (!*jstr(expected, "plmn") ||
                   !strcmp(jstr(s, "plmn"), jstr(expected, "plmn"))) &&
                  (!*jstr(expected, "eci") ||
                   !strcmp(jstr(s, "eci"), jstr(expected, "eci")));
      count = same ? count + 1 : 0;
      if (count >= 3)
        break;
      g_usleep(2000000);
    }
  }
  bool ok = exact && (!expected || !b->data[0] || count >= 3);
  flag(o, "ok", ok);
  flag(o, "serving_matches", count >= 3);
  if (s)
    json_object_object_add(o, "serving", s);
  return o;
}
json_object *cell_lte_recover(Modem *m, json_object *saved) {
  json_object *before = NULL, *s = NULL;
  json_object_object_get_ex(saved, "before", &before);
  json_object_object_get_ex(saved, "serving_before", &s);
  GByteArray *b = field(before, "10");
  if (!good(before) || !b || b->len < 1 || b->len != 1U + 4 * b->data[0]) {
    if (b)
      g_byte_array_unref(b);
    return failure("Invalid saved LTE baseline");
  }
  bool old = m->shutting_down;
  m->shutting_down = true;
  g_cancellable_reset(m->cancel);
  json_object *o = apply(m, b, s, 60000000);
  m->shutting_down = old;
  g_byte_array_unref(b);
  return o;
}
json_object *cell_lte_control(Modem *m, int argc, char **argv) {
  bool scan = argc == 1 && !strcmp(argv[0], "lte-scan"),
       clear = argc == 1 && !strcmp(argv[0], "lte-clear"),
       lock = argc == 3 && !strcmp(argv[0], "lte-lock");
  if (!scan && !clear && !lock)
    return failure("Invalid LTE cell command");
  int fd = modem_radio_lock(CKB01_CELL_LOCK, 0);
  if (fd < 0)
    return failure("Radio operation already running");
  json_object *s = cell_serving(m), *o = NULL;
  if (!good(s) || strcmp(jstr(s, "rat"), "lte")) {
    o = failure("Connection changed; refresh cell status");
    goto done;
  }
  if (scan) {
    json_object *raw = call(m, request(m, 3, 0x43, NULL));
    GByteArray *b = field(raw, "13");
    o = b ? cell_lte_decode(b->data, b->len)
          : failure("LTE measurements unavailable");
    if (b)
      g_byte_array_unref(b);
    json_object *rows = NULL;
    json_object_object_get_ex(o, "cells", &rows);
    for (size_t i = 0; i < json_object_array_length(rows); i++)
      num(json_object_array_get_idx(rows, i), "band", jint(s, "band"));
    json_object_object_add(o, "response", raw);
    text(o, "operation", "scan");
    text(o, "rat", "lte");
    goto done;
  }
  unsigned pci = 0, earfcn = 0;
  if (lock) {
    char *end = NULL;
    unsigned long v = strtoul(argv[1], &end, 10);
    if (!*argv[1] || *end || v > 503) {
      o = failure("Invalid LTE PCI");
      goto done;
    }
    pci = v;
    v = strtoul(argv[2], &end, 10);
    if (!*argv[2] || *end || v > 65535) {
      o = failure("Invalid LTE EARFCN");
      goto done;
    }
    earfcn = v;
  }
  json_object *before = cell_lte_query(m);
  GByteArray *old = field(before, "10");
  if (!good(before) || !old || old->len < 1) {
    o = failure("Cannot read LTE baseline");
    if (old)
      g_byte_array_unref(old);
    json_object_put(before);
    goto done;
  }
  json_object *baseline = json_object_new_object();
  text(baseline, "rat", "lte");
  text(baseline, "operation", lock ? "lock" : "clear");
  flag(baseline, "restoration_pending", true);
  json_object_object_add(baseline, "before", json_object_get(before));
  json_object_object_add(baseline, "serving_before", json_object_get(s));
  if (!cell_write_journal(baseline)) {
    o = failure("Cannot save LTE baseline");
    json_object_put(baseline);
    json_object_put(before);
    g_byte_array_unref(old);
    goto done;
  }
  guint8 wire[] = {clear ? 0 : 1, pci & 255, pci >> 8, earfcn & 255,
                   earfcn >> 8};
  GByteArray *b = g_byte_array_new();
  g_byte_array_append(b, wire, clear ? 1 : 5);
  json_object *target = json_object_new_object();
  num(target, "pci", pci);
  num(target, "arfcn", earfcn);
  text(target, "plmn", jstr(s, "plmn"));
  const char *eci = getenv("CKB01_EXPECTED_ECI");
  if (eci)
    text(target, "eci", eci);
  o = apply(m, b, lock ? target : NULL, CKB01_LOCK_OBSERVE_US);
  text(o, "rat", "lte");
  text(o, "operation", lock ? "lock" : "clear");
  json_object_object_add(o, "target", target);
  json_object_object_add(o, "baseline", json_object_get(baseline));
  if (!good(o)) {
    bool shut = m->shutting_down;
    m->shutting_down = true;
    g_cancellable_reset(m->cancel);
    json_object *rollback = apply(m, old, s, 60000000);
    m->shutting_down = shut;
    flag(o, "restoration_pending", !good(rollback));
    json_object_object_add(o, "rollback", rollback);
    text(o, "error",
         "LTE lock verification failed; previous configuration restored when "
         "available");
  } else
    flag(o, "restoration_pending", false);
  cell_write_journal(o);
  json_object_put(baseline);
  json_object_put(before);
  g_byte_array_unref(b);
  g_byte_array_unref(old);
done:
  json_object_put(s);
  close(fd);
  return o;
}
