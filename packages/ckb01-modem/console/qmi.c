/* SPDX-License-Identifier: GPL-2.0-or-later
 * Native asynchronous QMI14/WMS. No CTL SYNC, WDS, PDC, reset or AT fallback.
 */
#include "daemon.h"
#include "modem.h"
#include <string.h>
#include <time.h>
#include <unistd.h>
static const guint8 services[] = {3, 2, 5, 11};
static guint16 u16(const guint8 *p) { return p[0] | (p[1] << 8); }
GByteArray *air_field(json_object *o, const char *key) {
  json_object *t = NULL;
  return json_object_object_get_ex(o, "tlvs", &t) ? air_unhex(air_str(t, key))
                                                  : NULL;
}
QmiMessage *air_request(AirService *s, guint8 service, guint16 msg) {
  for (unsigned i = 0; i < G_N_ELEMENTS(services); i++)
    if (services[i] == service && s->clients[i])
      return qmi_message_new(service, qmi_client_get_cid(s->clients[i]),
                             ++s->tid, msg);
  return NULL;
}
typedef struct {
  AirService *s;
  AirQmiDone cb;
  gpointer data;
} Call;
static void command_done(GObject *object, GAsyncResult *result, gpointer user) {
  Call *c = user;
  AirService *s = c->s;
  GError *e = NULL;
  QmiMessage *m =
      qmi_device_command_full_finish(QMI_DEVICE(object), result, &e);
  json_object *o = m ? decode_message(m, &e) : NULL;
  if (!o) {
    o = air_error("QMI_TRANSPORT", e ? e->message : "Malformed QMI response");
    s->transport_errors++;
  } else
    s->transport_errors = 0;
  if (m)
    qmi_message_unref(m);
  g_clear_error(&e);
  s->qpending--;
  if (c->cb)
    c->cb(s, o, c->data);
  json_object_put(o);
  g_free(c);
}
void air_qcall(AirService *s, QmiMessage *q, unsigned timeout, AirQmiDone cb,
               gpointer data) {
  if (!q || !s->device || s->stopping) {
    if (q)
      qmi_message_unref(q);
    json_object *o = air_error("QMI_TRANSPORT", "QMI client unavailable");
    if (cb)
      cb(s, o, data);
    json_object_put(o);
    return;
  }
  Call *c = g_new0(Call, 1);
  c->s = s;
  c->cb = cb;
  c->data = data;
  s->qpending++;
  qmi_device_command_full(s->device, q, NULL, timeout, s->cancel, command_done,
                          c);
  qmi_message_unref(q);
}
static void stamp(json_object *o) {
  air_num(o, "observed_at", time(NULL));
  air_text(o, "source", "QMI14");
}
static void cache_raw(AirService *s, const char *name, json_object *o) {
  stamp(o);
  json_object_object_add(s->cache, name, json_object_get(o));
}
static void signal_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  json_object *sig = air_ok();
  air_bool(sig, "ok", air_int(o, "ok"));
  stamp(sig);
  GByteArray *b = air_field(o, "17"), *x = air_field(o, "18"),
             *l = air_field(o, "14");
  if (b && b->len == 4) {
    gint16 rsrp = (gint16)u16(b->data), snr = (gint16)u16(b->data + 2);
    air_text(sig, "rat", "nr");
    if (rsrp != G_MININT16 && rsrp != G_MAXINT16 && rsrp != -255)
      air_num(sig, "rsrp", rsrp);
    if (snr != G_MININT16 && snr != G_MAXINT16)
      json_object_object_add(sig, "sinr", json_object_new_double(snr * .1));
    if (x && x->len == 2 && (gint16)u16(x->data) != G_MININT16)
      air_num(sig, "rsrq", (gint16)u16(x->data));
  } else if (l && l->len == 6) {
    air_text(sig, "rat", "lte");
    air_num(sig, "rssi", (gint8)l->data[0]);
    air_num(sig, "rsrq", (gint8)l->data[1]);
    air_num(sig, "rsrp", (gint16)u16(l->data + 2));
    json_object_object_add(
        sig, "sinr", json_object_new_double((gint16)u16(l->data + 4) * .1));
  }
  if (b)
    g_byte_array_unref(b);
  if (x)
    g_byte_array_unref(x);
  if (l)
    g_byte_array_unref(l);
  json_object_object_add(s->cache, "signal", sig);
  cache_raw(s, "signal_raw", o);
}
static void rf_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  GByteArray *b = air_field(o, "11"), *w = air_field(o, "12");
  char *bh = b ? air_hex(b->data, b->len) : g_strdup(""),
       *wh = w ? air_hex(w->data, w->len) : g_strdup("");
  json_object *rf = air_rf_decode(bh, wh);
  stamp(rf);
  if (b)
    g_byte_array_unref(b);
  if (w)
    g_byte_array_unref(w);
  g_free(bh);
  g_free(wh);
  json_object_object_add(s->cache, "rf", rf);
  cache_raw(s, "rf_raw", o);
}
static void txrx_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  json_object *r = NULL;
  if (air_int(o, "ok")) {
    json_object *t = NULL;
    GString *hex = g_string_new(NULL);
    json_object_object_get_ex(o, "tlvs", &t);
    const char *keys[] = {"10", "11", "12", "15", "16"};
    for (unsigned i = 0; i < G_N_ELEMENTS(keys); i++) {
      const char *v = air_str(t, keys[i]);
      if (*v)
        g_string_append_printf(hex, "%s%02x%02x%s", keys[i],
                               (unsigned)(strlen(v) / 2) & 255,
                               (unsigned)(strlen(v) / 2) >> 8, v);
    }
    r = air_txrx_decode(hex->str);
    g_string_free(hex, TRUE);
  } else {
    r = air_error(air_int(o, "protocol_error") == 93 ? "INACTIVE_RADIO"
                                                     : "QMI_ERROR",
                  "TX/RX query unavailable");
    air_num(r, "protocol_error", air_int(o, "protocol_error"));
  }
  stamp(r);
  json_object_object_add(s->cache, "antenna", r);
  cache_raw(s, "antenna_raw", o);
}
static void identity_done(AirService *s, json_object *o, gpointer data) {
  const char *key = data;
  GByteArray *v = air_field(o, "01");
  if (air_int(o, "ok") && v && v->len < 256) {
    char *str = g_strndup((const char *)v->data, v->len);
    air_text(s->cache, key, str);
    g_free(str);
  }
  if (v)
    g_byte_array_unref(v);
  if (!strcmp(key, "revision")) {
    stamp(o);
    air_bool(s->cache, "dms_live", air_int(o, "ok"));
    cache_raw(s, "dms", o);
  }
}
static void band_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  cache_raw(s, "hardware_bands", o);
}
static void sim_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  cache_raw(s, "sim", o);
}
static void update_iccid(AirService *s, const char *iccid) {
  if (strcmp(s->iccid, iccid)) {
    s->sim_generation++;
    s->sync_pending = TRUE;
  }
  g_strlcpy(s->iccid, iccid, sizeof(s->iccid));
  s->sim_observed = g_get_monotonic_time();
}
static QmiMessage *read_iccid(AirService *s) {
  QmiMessage *q = air_request(s, 11, 0x20);
  if (q) {
    addhex(q, 1, "0600");
    addhex(q, 2, "e22f02003f");
    addhex(q, 3, "00000000");
  }
  return q;
}
static void uim_iccid_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  GByteArray *v = air_field(o, "11");
  char iccid[80] = {0};
  if (air_int(o, "ok") && v) {
    char *h = air_hex(v->data, v->len);
    json_object *decoded = air_iccid_decode(h);
    g_strlcpy(iccid, air_str(decoded, "iccid"), sizeof(iccid));
    json_object_put(decoded);
    g_free(h);
  }
  if (v)
    g_byte_array_unref(v);
  update_iccid(s, iccid);
  cache_raw(s, "iccid_read", o);
}
static void iccid_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  GByteArray *v = air_field(o, "01");
  gboolean valid =
      air_int(o, "ok") && v && v->len > 0 && v->len < sizeof(s->iccid);
  if (valid)
    for (unsigned i = 0; i < v->len; i++)
      if (!g_ascii_isdigit(v->data[i]))
        valid = FALSE;
  if (valid) {
    char iccid[80];
    memcpy(iccid, v->data, v->len);
    iccid[v->len] = 0;
    update_iccid(s, iccid);
  } else {
    air_qcall(s, read_iccid(s), 8, uim_iccid_done, NULL);
  }
  if (v)
    g_byte_array_unref(v);
}
typedef struct Sms {
  AirService *s;
  AirJob *job;
  char *iccid;
  json_object *entries, *sources, *pdus;
  unsigned position, storage, imported, errors, deleted;
  unsigned stores_seen;
  int query_tag;
  int64_t mid;
  char *first_error;
  json_object *first_error_response;
  guint generation;
  void (*verified_next)(struct Sms *);
  gboolean deleting;
} Sms;
static void sms_step(Sms *c);
static void sms_finish(Sms *c, json_object *result) {
  AirService *s = c->s;
  if (c->first_error_response)
    json_object_object_add(result, "first_error_response",
                           json_object_get(c->first_error_response));
  s->wms_busy = FALSE;
  stamp(result);
  json_object_put(s->sms_status);
  s->sms_status = json_object_get(result);
  if (c->job)
    air_job_finish(c->job, result);
  else
    json_object_put(result);
  air_publish(s, "ckb01.sms", s->sms_status);
  if (c->entries)
    json_object_put(c->entries);
  if (c->sources)
    json_object_put(c->sources);
  if (c->pdus)
    json_object_put(c->pdus);
  g_free(c->iccid);
  g_free(c->first_error);
  if (c->first_error_response)
    json_object_put(c->first_error_response);
  g_free(c);
}
static void sms_error(Sms *c, json_object *o) {
  c->errors++;
  if (!c->first_error) {
    c->first_error_response = json_object_get(o);
    c->first_error =
        g_strdup(strlen(air_str(o, "error")) ? air_str(o, "error")
                                             : "WMS command failed");
  }
}
static gboolean sms_sim_ok(Sms *c) {
  return !c->s->stopping && *c->s->iccid &&
         c->generation == c->s->sim_generation && !strcmp(c->s->iccid, c->iccid);
}
static Sms *sms_new(AirService *s, AirJob *job) {
  Sms *c = g_new0(Sms, 1);
  c->s = s;
  c->job = job;
  c->iccid = g_strdup(s->iccid);
  c->query_tag = -1;
  c->generation = s->sim_generation;
  s->wms_busy = TRUE;
  return c;
}
/* Each module operation re-reads EF_ICCID; a cached name must never authorize
 * a send/delete on a different card. UIM indications invalidate in-flight work. */
static void sms_verified(AirService *s, json_object *o, gpointer user) {
  Sms *c = user;
  uim_iccid_done(s, o, NULL);
  if (!sms_sim_ok(c)) {
    if (c->pdus) {
      json_object *saved = air_store_sent(&s->store, c->iccid, c->mid,
          c->position ? "partial" : "failed", c->position,
          json_object_array_length(c->pdus), "SIM identity could not be verified");
      json_object_put(saved);
    }
    sms_finish(c, air_error("SIM_CHANGED", "Fresh SIM identity mismatch; operation stopped"));
    return;
  }
  c->verified_next(c);
}
static void sms_verify(Sms *c, void (*next)(Sms *)) {
  c->verified_next = next;
  if (c->job) air_job_phase(c->job, "verifying_sim");
  air_qcall(c->s, read_iccid(c->s), 8, sms_verified, c);
}
static void read_done(AirService *s, json_object *o, gpointer user) {
  Sms *c = user;
  (void)s;
  GByteArray *v = air_field(o, "01");
  json_object *raw = NULL;
  if (air_int(o, "ok") && v) {
    char *h = air_hex(v->data, v->len);
    raw = air_wms_raw_decode(h);
    g_free(h);
  }
  if (v)
    g_byte_array_unref(v);
  if (!raw)
    raw = json_object_get(o);
  json_object *entry = json_object_array_get_idx(c->entries, c->position - 1);
  if (air_int(raw, "ok") && strlen(air_str(raw, "pdu")) && sms_sim_ok(c)) {
    json_object *saved =
        air_store_ingest(&c->s->store, c->iccid, c->storage == 0 ? "ME" : "SM",
                         air_int(entry, "index"), air_str(raw, "pdu"),
                         air_int(entry, "tag") == 1);
    if (air_int(saved, "ok"))
      c->imported++;
    else
      sms_error(c, saved);
    json_object_put(saved);
  } else
    sms_error(c, raw);
  json_object_put(raw);
  sms_step(c);
}
static void list_done(AirService *s, json_object *o, gpointer user) {
  (void)s;
  Sms *c = user;
  if (!air_int(o, "ok") && air_int(o, "protocol_error") == 17 &&
      c->query_tag < 0) {
    c->query_tag = 0;
    air_bool(s->cache, "wms_requires_explicit_tag", TRUE);
    sms_step(c);
    return;
  }
  GByteArray *v = air_field(o, "01");
  json_object *decoded = NULL;
  if (air_int(o, "ok") && v) {
    char *h = air_hex(v->data, v->len);
    decoded = air_wms_list_decode(h);
    g_free(h);
  }
  if (v)
    g_byte_array_unref(v);
  if (decoded && air_int(decoded, "ok")) {
    c->stores_seen++;
    json_object *entries = NULL;
    json_object_object_get_ex(decoded, "entries", &entries);
    c->entries = json_object_get(entries);
    c->position = 0;
  } else {
    sms_error(c, decoded ? decoded : o);
    if (c->query_tag == 0)
      c->query_tag = 1;
    else {
      c->storage++;
      c->query_tag = -1;
    }
  }
  if (decoded)
    json_object_put(decoded);
  sms_step(c);
}
static void sms_step(Sms *c) {
  if (!sms_sim_ok(c)) {
    sms_finish(c, air_error("SIM_CHANGED",
                            "SIM/transport changed during synchronization"));
    return;
  }
  if (c->entries) {
    while (c->position < json_object_array_length(c->entries)) {
      json_object *e = json_object_array_get_idx(c->entries, c->position++);
      if (air_int(e, "tag") > 1)
        continue;
      QmiMessage *q = air_request(c->s, 5, 0x22);
      guint8 source[5] = {c->storage == 0 ? 1 : 0};
      guint32 idx = GUINT32_TO_LE(air_int(e, "index"));
      memcpy(source + 1, &idx, 4);
      if (q) {
        qmi_message_add_raw_tlv(q, 1, source, 5, NULL);
        add8(q, 0x10, 1);
      }
      air_qcall(c->s, q, 10, read_done, c);
      return;
    }
    json_object_put(c->entries);
    c->entries = NULL;
    if (c->query_tag == 0)
      c->query_tag = 1;
    else {
      c->storage++;
      c->query_tag = -1;
    }
  }
  if (c->storage >= 2) {
    json_object *o = c->errors && !c->stores_seen
                         ? air_error("WMS_SYNC", c->first_error)
                         : air_ok();
    air_num(o, "imported", c->imported);
    air_num(o, "storage_errors", c->errors);
    if (c->first_error)
      air_text(o, "warning", c->first_error);
    sms_finish(c, o);
    return;
  }
  if (c->job)
    air_job_phase(c->job, c->storage == 0 ? "reading_modem_storage"
                                          : "reading_sim_storage");
  QmiMessage *q = air_request(c->s, 5, 0x31);
  if (q) {
    char *hex = air_wms_list_input(c->storage == 0 ? 1 : 0, c->query_tag);
    GByteArray *b = air_unhex(hex);
    g_free(hex);
    for (unsigned i = 0; i + 3 <= b->len;) {
      unsigned type = b->data[i], n = u16(b->data + i + 1);
      i += 3;
      qmi_message_add_raw_tlv(q, type, b->data + i, n, NULL);
      i += n;
    }
    g_byte_array_unref(b);
  }
  air_qcall(c->s, q, 10, list_done, c);
}
void air_sms_sync(AirService *s, AirJob *j) {
  Sms *c = sms_new(s, j);
  sms_verify(c, sms_step);
}
static void send_next(Sms *c);
static void send_done(AirService *s, json_object *o, gpointer user) {
  Sms *c = user;
  (void)s;
  if (!air_int(o, "ok")) {
    const char *state = c->position                    ? "partial"
                        : air_int(o, "protocol_error") ? "failed"
                                                       : "unknown";
    json_object *saved = air_store_sent(
        &c->s->store, c->iccid, c->mid, state, c->position,
        json_object_array_length(c->pdus),
        strlen(air_str(o, "error")) ? air_str(o, "error") : "WMS rejected SMS");
    json_object_put(saved);
    json_object *r =
        air_error("SMS_SEND",
                  !strcmp(state, "unknown")
                      ? "Submission outcome unknown; not automatically retried"
                      : "SMS rejected or only partly submitted");
    air_text(r, "state", state);
    air_num(r, "sent_parts", c->position);
    air_num(r, "parts", json_object_array_length(c->pdus));
    json_object_object_add(r, "response", json_object_get(o));
    sms_finish(c, r);
    return;
  }
  c->position++;
  json_object *saved =
      air_store_sent(&c->s->store, c->iccid, c->mid, "sending", c->position,
                     json_object_array_length(c->pdus), "");
  json_object_put(saved);
  sms_verify(c, send_next);
}
static void send_next(Sms *c) {
  if (!sms_sim_ok(c)) {
    json_object *saved = air_store_sent(
        &c->s->store, c->iccid, c->mid, c->position ? "partial" : "unknown",
        c->position, json_object_array_length(c->pdus),
        "SIM/transport changed");
    json_object_put(saved);
    sms_finish(c, air_error("SIM_CHANGED", "SIM/transport changed; no retry"));
    return;
  }
  if (c->position >= json_object_array_length(c->pdus)) {
    json_object *saved = air_store_sent(&c->s->store, c->iccid, c->mid, "sent",
                                        c->position, c->position, "");
    json_object_put(saved);
    json_object *r = air_ok();
    air_num(r, "sent_parts", c->position);
    air_num(r, "message_id", c->mid);
    air_text(r, "note",
             "Modem accepted all parts; this is not a delivery receipt");
    sms_finish(c, r);
    return;
  }
  if (c->job)
    air_job_phase(c->job, "submitting_sms_part");
  const char *hex =
      json_object_get_string(json_object_array_get_idx(c->pdus, c->position));
  GByteArray *p = air_unhex(hex);
  GByteArray *raw = g_byte_array_new();
  guint8 header[] = {6, p->len & 255, p->len >> 8};
  g_byte_array_append(raw, header, 3);
  g_byte_array_append(raw, p->data, p->len);
  QmiMessage *q = air_request(c->s, 5, 0x20);
  if (q)
    qmi_message_add_raw_tlv(q, 1, raw->data, raw->len, NULL);
  g_byte_array_unref(raw);
  g_byte_array_unref(p);
  air_qcall(c->s, q, 60, send_done, c);
}
void air_sms_send(AirService *s, AirJob *j, const char *recipient,
                  const char *text, int64_t mid) {
  json_object *encoded = air_sms_encode(recipient, text, g_random_int());
  json_object *pdus = NULL;
  if (!air_int(encoded, "ok")) {
    air_job_finish(j, encoded);
    return;
  }
  Sms *c = sms_new(s, j);
  c->mid = mid;
  json_object_object_get_ex(encoded, "pdus", &pdus);
  c->pdus = json_object_get(pdus);
  json_object_put(encoded);
  sms_verify(c, send_next);
}
static void remove_step(Sms *c);
static void remove_done(AirService *s, json_object *o, gpointer user) {
  Sms *c = user;
  (void)s;
  if (air_int(o, "ok"))
    c->deleted++;
  else
    sms_error(c, o);
  sms_verify(c, remove_step);
}
static void remove_read_done(AirService *s, json_object *o, gpointer user) {
  Sms *c = user;
  json_object *source = json_object_array_get_idx(c->sources, c->position - 1);
  GByteArray *v = air_field(o, "01");
  json_object *raw = NULL;
  if (air_int(o, "ok") && v) {
    char *h = air_hex(v->data, v->len);
    raw = air_wms_raw_decode(h);
    g_free(h);
  }
  if (v)
    g_byte_array_unref(v);
  if (!raw || !air_int(raw, "ok") ||
      strcmp(air_str(raw, "pdu"), air_str(source, "pdu")) || !sms_sim_ok(c)) {
    json_object *e =
        air_error("SOURCE_CHANGED", "Modem source/index changed; not deleted");
    sms_error(c, e);
    json_object_put(e);
    if (raw)
      json_object_put(raw);
    remove_step(c);
    return;
  }
  json_object_put(raw);
  QmiMessage *q = air_request(s, 5, 0x24);
  if (q) {
    add8(q, 1, !strcmp(air_str(source, "storage"), "ME") ? 1 : 0);
    add32(q, 0x10, air_int(source, "index"));
    add8(q, 0x12, 1);
  }
  air_qcall(s, q, 10, remove_done, c);
}
static void remove_step(Sms *c) {
  if (!sms_sim_ok(c)) {
    sms_finish(
        c, air_error("SIM_CHANGED", "SIM changed; source deletion stopped"));
    return;
  }
  while (c->position < json_object_array_length(c->sources)) {
    json_object *source = json_object_array_get_idx(c->sources, c->position++);
    if (strcmp(air_str(source, "storage"), "ME") &&
        strcmp(air_str(source, "storage"), "SM"))
      continue;
    guint8 b[5] = {!strcmp(air_str(source, "storage"), "ME") ? 1 : 0};
    guint32 idx = GUINT32_TO_LE(air_int(source, "index"));
    memcpy(b + 1, &idx, 4);
    QmiMessage *q = air_request(c->s, 5, 0x22);
    if (q) {
      qmi_message_add_raw_tlv(q, 1, b, 5, NULL);
      add8(q, 0x10, 1);
    }
    air_qcall(c->s, q, 10, remove_read_done, c);
    return;
  }
  json_object *r = c->errors ? air_error("SOURCE_DELETE", c->first_error)
                             : air_store_delete(&c->s->store, c->iccid, c->mid);
  air_num(r, "deleted_sources", c->deleted);
  sms_finish(c, r);
}
void air_sms_remove(AirService *s, AirJob *j, const char *iccid, int64_t mid) {
  Sms *c = sms_new(s, j);
  g_free(c->iccid);
  c->iccid = g_strdup(iccid);
  c->mid = mid;
  json_object *o = air_store_sources(&s->store, iccid, mid);
  json_object *a = NULL;
  json_object_object_get_ex(o, "sources", &a);
  c->sources = json_object_get(a);
  json_object_put(o);
  air_job_phase(j, "verifying_module_sources");
  sms_verify(c, remove_step);
}
static void event_report_done(AirService *s, json_object *o, gpointer data) {
  (void)data;
  cache_raw(s, "sms_event_report", o);
}
static void indication(QmiDevice *device, QmiMessage *m, gpointer data) {
  (void)device;
  AirService *s = data;
  if (s->stopping) return;
  if (s->clients[3] && qmi_message_get_service(m) == 11 &&
      qmi_message_get_client_id(m) == qmi_client_get_cid(s->clients[3]) &&
      qmi_message_get_message_id(m) == 0x32) {
    update_iccid(s, "");
    s->sim_generation++;
    air_qcall(s, read_iccid(s), 8, uim_iccid_done, NULL);
    return;
  }
  if (!s->clients[2] || qmi_message_get_service(m) != 5 ||
      qmi_message_get_client_id(m) != qmi_client_get_cid(s->clients[2]) ||
      qmi_message_get_message_id(m) != 1)
    return;
  gsize n = 0;
  const guint8 *raw = qmi_message_get_raw(m, &n, NULL);
  if (!raw || n < 13)
    return;
  char *h = air_hex(raw + 13, n - 13);
  json_object *event = air_wms_event_decode(h);
  g_free(h);
  if (air_int(event, "ok") && !strcmp(air_str(event, "kind"), "stored"))
    s->sync_pending = TRUE;
  if (air_int(event, "ok") && !strcmp(air_str(event, "kind"), "transfer") &&
      air_int(event, "format") == 6 && *s->iccid &&
      g_get_monotonic_time() - s->sim_observed < 65 * G_USEC_PER_SEC) {
    json_object *saved = air_store_ingest(&s->store, s->iccid, "TR",
                                          air_int(event, "transaction"),
                                          air_str(event, "pdu"), TRUE);
    if (air_int(saved, "ok")) {
      if (air_int(event, "ack_required")) {
        QmiMessage *q = air_request(s, 5, 0x37);
        guint8 b[6];
        guint32 id = GUINT32_TO_LE(air_int(event, "transaction"));
        memcpy(b, &id, 4);
        b[4] = 1;
        b[5] = 1;
        if (q)
          qmi_message_add_raw_tlv(q, 1, b, 6, NULL);
        air_qcall(s, q, 10, NULL, NULL);
      }
      air_publish(s, "ckb01.sms", saved);
    }
    json_object_put(saved);
  }
  json_object_put(event);
}
static void allocate_next(AirService *s);
static void allocated(GObject *obj, GAsyncResult *res, gpointer data) {
  AirService *s = data;
  GError *e = NULL;
  QmiClient *c = qmi_device_allocate_client_finish(QMI_DEVICE(obj), res, &e);
  s->qpending--;
  s->clients[s->allocation++] = c;
  if (e) {
    g_printerr("QMI service allocation: %s\n", e->message);
    g_clear_error(&e);
  }
  allocate_next(s);
}
static void allocate_next(AirService *s) {
  if (s->stopping) {
    s->opening = FALSE;
    return;
  }
  if (s->allocation < G_N_ELEMENTS(services)) {
    s->qpending++;
    qmi_device_allocate_client(s->device, services[s->allocation], QMI_CID_NONE,
                               10, s->cancel, allocated, s);
    return;
  }
  s->opening = FALSE;
  s->control_ready = s->clients[0] && s->clients[1];
  if (!s->control_ready)
    return;
  g_signal_connect(s->device, QMI_DEVICE_SIGNAL_INDICATION,
                   G_CALLBACK(indication), s);
  air_qcall(s, air_request(s, 2, 0x23), 8, identity_done, "revision");
  air_qcall(s, air_request(s, 2, 0x21), 8, identity_done, "manufacturer");
  air_qcall(s, air_request(s, 2, 0x22), 8, identity_done, "model");
  air_qcall(s, air_request(s, 2, 0x25), 8, identity_done, "imei");
  air_qcall(s, air_request(s, 2, 0x45), 8, band_done, NULL);
  air_qcall(s, air_request(s, 2, 0x3c), 8, iccid_done, NULL);
  if (s->clients[3]) {
    QmiMessage *u = air_request(s, 11, 0x2e);
    add32(u, 1, 1); /* Card-status indications. No change to the SIM. */
    air_qcall(s, u, 8, NULL, NULL);
  }
  if (s->clients[2]) {
    QmiMessage *q = air_request(s, 5, 1);
    add8(q, 0x10, 1);
    air_qcall(s, q, 8, event_report_done, NULL);
    s->sync_pending = TRUE;
  }
}
static void opened(GObject *obj, GAsyncResult *res, gpointer data) {
  AirService *s = data;
  GError *e = NULL;
  s->qpending--;
  if (!qmi_device_open_finish(QMI_DEVICE(obj), res, &e)) {
    g_printerr("QMI open: %s\n", e->message);
    g_clear_error(&e);
    g_clear_object(&s->device);
    s->opening = FALSE;
    return;
  }
  s->allocation = 0;
  allocate_next(s);
}
static void created(GObject *obj, GAsyncResult *res, gpointer data) {
  (void)obj;
  AirService *s = data;
  GError *e = NULL;
  s->qpending--;
  s->device = qmi_device_new_finish(res, &e);
  if (!s->device || s->stopping) {
    if (e) {
      g_printerr("QMI device: %s\n", e->message);
      g_clear_error(&e);
    }
    s->opening = FALSE;
    return;
  }
  s->qpending++;
  qmi_device_open(s->device, QMI_DEVICE_OPEN_FLAGS_PROXY, 10, s->cancel, opened,
                  s);
}
void air_qmi_shutdown(AirService *s) {
  s->control_ready = FALSE;
  g_cancellable_cancel(s->cancel);
  if (s->qpending || s->opening)
    return;
  if (s->device) {
    for (unsigned i = 0; i < G_N_ELEMENTS(s->clients); i++)
      if (s->clients[i]) {
        qmi_device_release_client(s->device, s->clients[i],
                                  QMI_DEVICE_RELEASE_CLIENT_FLAGS_RELEASE_CID,
                                  3, NULL, NULL, NULL);
        g_clear_object(&s->clients[i]);
      }
    qmi_device_close_async(s->device, 3, NULL, NULL, NULL);
    g_clear_object(&s->device);
  }
  g_cancellable_reset(s->cancel);
  s->transport_errors = 0;
}
void air_qmi_tick(AirService *s) {
  if (s->stopping)
    return;
  if (s->transport_errors >= 3 ||
      (s->device && !s->opening && !s->control_ready && !s->qpending)) {
    air_qmi_shutdown(s);
    return;
  }
  if (!s->device && !s->opening) {
    char *path = g_build_filename(s->state_dir, "ckb01-modem-ready.json", NULL);
    json_object *ready = json_object_from_file(path);
    g_free(path);
    gboolean gate = air_int(ready, "ok") && air_int(ready, "qmi") &&
                    air_int(ready, "qrtr") && air_int(ready, "management");
    if (ready)
      json_object_put(ready);
    if (!gate)
      return;
    json_object *found = discover();
    const char *control = jstr(found, "control");
    if (good(found) && *control) {
      GFile *f = g_file_new_for_path(control);
      s->opening = TRUE;
      s->qpending++;
      qmi_device_new(f, s->cancel, created, s);
      g_object_unref(f);
    }
    json_object_put(found);
    return;
  }
  if (!s->control_ready || s->qpending > 12)
    return;
  air_qcall(s, air_request(s, 3, 0x4f), 8, signal_done, NULL);
  air_qcall(s, air_request(s, 3, 0x31), 8, rf_done, NULL);
  QmiMessage *q = air_request(s, 3, 0x5a);
  json_object *signal = NULL;
  json_object_object_get_ex(s->cache, "signal", &signal);
  if (q)
    add8(q, 1, !strcmp(air_str(signal, "rat"), "lte") ? 8 : 12);
  air_qcall(s, q, 8, txrx_done, NULL);
  if (s->cycle % 3 == 0)
    air_qcall(s, air_request(s, 2, 0x23), 8, identity_done, "revision");
  if (s->cycle % 12 == 0) {
    air_qcall(s, air_request(s, 2, 0x3c), 8, iccid_done, NULL);
    air_qcall(s, air_request(s, 11, 0x2f), 8, sim_done, NULL);
    s->sync_pending = TRUE;
  }
  if (s->sync_pending && !s->wms_busy && *s->iccid && s->clients[2]) {
    s->sync_pending = FALSE;
    air_sms_sync(s, NULL);
  }
}
