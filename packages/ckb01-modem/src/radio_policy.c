/* SPDX-License-Identifier: GPL-2.0-only
 * CKB01 QMI14 radio policy. netifd/ckb01-session remains the only WDS owner.
 */
#include "modem.h"
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#ifndef CKB01_RADIO_LOCK
#define CKB01_RADIO_LOCK "/var/lock/ckb01-radio.lock"
#endif
#ifndef CKB01_POLICY_LOCK
#define CKB01_POLICY_LOCK "/var/lock/ckb01-radio-policy.lock"
#endif
#ifndef CKB01_WRITER_LOCK
#define CKB01_WRITER_LOCK "/var/lock/ckb01-modem.lock"
#endif
#ifndef CKB01_RADIO_WAIT_US
#define CKB01_RADIO_WAIT_US (120 * G_USEC_PER_SEC)
#endif
static json_object *at(json_object *o, const char *k) {
  json_object *v = NULL;
  json_object_object_get_ex(o, k, &v);
  return v;
}
static bool yes(json_object *o, const char *key) {
  return json_object_get_boolean(at(o, key));
}
static void text(json_object *o, const char *k, const char *v) {
  json_object_object_add(o, k, json_object_new_string(v));
}
static void num(json_object *o, const char *k, int64_t v) {
  json_object_object_add(o, k, json_object_new_int64(v));
}
static void flag(json_object *o, const char *k, bool v) {
  json_object_object_add(o, k, json_object_new_boolean(v));
}
static json_object *copy(json_object *o) {
  return o ? json_tokener_parse(json_object_to_json_string(o)) : NULL;
}
static json_object *ok(void) {
  json_object *o = json_object_new_object();
  flag(o, "ok", true);
  return o;
}
static json_object *error(const char *code, const char *msg) {
  json_object *o = failure(msg);
  text(o, "code", code);
  return o;
}
static const char *dir(void) {
  const char *p = getenv("CKB01_RADIO_DIR");
  return p && *p ? p : "/etc/ckb01-modem";
}
static char *path(const char *name) {
  return g_build_filename(dir(), name, NULL);
}
static json_object *load(const char *name) {
  char *p = path(name);
  json_object *o = json_object_from_file(p);
  g_free(p);
  return o;
}
static bool save(const char *name, json_object *o) {
  if (g_mkdir_with_parents(dir(), 0700))
    return false;
  char *p = path(name), *next = g_strconcat(p, ".next", NULL);
  const char *raw = json_object_to_json_string(o);
  size_t n = strlen(raw), off = 0;
  int fd = open(next, O_WRONLY | O_CREAT | O_TRUNC, 0600);
  bool goodfd = fd >= 0;
  while (goodfd && off < n) {
    ssize_t k = write(fd, raw + off, n - off);
    if (k <= 0)
      break;
    off += k;
  }
  bool done = goodfd && off == n && fsync(fd) == 0;
  if (goodfd)
    close(fd);
  if (done)
    done = rename(next, p) == 0;
  if (done) {
    fd = open(dir(), O_DIRECTORY | O_RDONLY);
    done = fd >= 0 && fsync(fd) == 0;
    if (fd >= 0)
      close(fd);
  }
  if (!done)
    unlink(next);
  g_free(p);
  g_free(next);
  return done;
}
static json_object *call(Modem *m, QmiMessage *q) {
  GError *e = NULL;
  json_object *o = q ? execute(m, q, false, &e) : NULL;
  if (q)
    qmi_message_unref(q);
  if (!o)
    o = failure(e ? e->message : "QMI unavailable");
  g_clear_error(&e);
  return o;
}
static json_object *get(Modem *m, unsigned s, unsigned id) {
  return call(m, request(m, s, id, NULL));
}
static GByteArray *field(json_object *o, const char *key) {
  return hex_decode(jstr(at(o, "tlvs"), key), NULL);
}
static unsigned integer(json_object *o, const char *key) {
  GByteArray *b = field(o, key);
  unsigned n = 0;
  if (b && b->len <= 4)
    for (unsigned i = 0; i < b->len; i++)
      n |= (unsigned)b->data[i] << (8 * i);
  if (b)
    g_byte_array_unref(b);
  return n;
}
static json_object *mask_list(json_object *o, const char *key, unsigned len) {
  GByteArray *b = field(o, key);
  if (!b || b->len != len) {
    if (b)
      g_byte_array_unref(b);
    return NULL;
  }
  json_object *a = json_object_new_array();
  for (unsigned i = 0; i < len * 8; i++)
    if (b->data[i / 8] & (1U << (i % 8)))
      json_object_array_add(a, json_object_new_int(i + 1));
  g_byte_array_unref(b);
  return a;
}
static bool contains(json_object *a, int v) {
  for (size_t i = 0; i < json_object_array_length(a); i++)
    if (json_object_get_int(json_object_array_get_idx(a, i)) == v)
      return true;
  return false;
}
static bool same_list(json_object *a, json_object *b) {
  if (!a || !b || json_object_array_length(a) != json_object_array_length(b))
    return false;
  for (size_t i = 0; i < json_object_array_length(a); i++)
    if (!contains(b, json_object_get_int(json_object_array_get_idx(a, i))))
      return false;
  return true;
}
static void choice(json_object *out, const char *key, json_object *list,
                   json_object *cap) {
  if (same_list(list, cap)) {
    text(out, key, "all");
    json_object_put(list);
  } else
    json_object_object_add(out, key, list);
}
json_object *radio_policy_decode(json_object *ssp, json_object *cap) {
  if (!good(ssp) || !good(cap))
    return error("QMI_READ", "Cannot read radio preferences/capabilities");
  json_object *c = json_object_new_object(), *lte = mask_list(ssp, "23", 32),
              *sa = mask_list(ssp, "2c", 64), *nsa = mask_list(ssp, "2d", 64);
  if (!lte)
    lte = mask_list(ssp, "15", 8);
  if (!lte || !sa || !nsa) {
    if (lte)
      json_object_put(lte);
    if (sa)
      json_object_put(sa);
    if (nsa)
      json_object_put(nsa);
    json_object_put(c);
    return error("QMI_FORMAT", "Incomplete CKB01 band masks");
  }
  unsigned mode = integer(ssp, "11"), nr = integer(ssp, "2b");
  text(c, "mode", mode == 0x10 ? "lte" : mode == 0x40 ? "sa" : "auto");
  text(c, "nr_mode", nr == 1 ? "nsa" : nr == 2 ? "sa" : "both");
  choice(c, "lte_bands", lte, at(cap, "lte_bands"));
  choice(c, "nr_sa_bands", sa, at(cap, "nr_bands"));
  choice(c, "nr_nsa_bands", nsa, at(cap, "nr_bands"));
  json_object *order = json_object_new_array();
  GByteArray *b = field(ssp, "1c");
  if (b && b->len && b->len == 1U + b->data[0])
    for (unsigned i = 1; i < b->len; i++)
      if (b->data[i] == 12 || b->data[i] == 8)
        json_object_array_add(
            order, json_object_new_string(b->data[i] == 12 ? "nr" : "lte"));
  if (b)
    g_byte_array_unref(b);
  json_object_object_add(c, "order", order);
  flag(c, "ok", true);
  return c;
}
static json_object *bands(json_object *c, const char *k, json_object *cap,
                          const char *ck, unsigned limit) {
  json_object *v = at(c, k), *a = NULL, *supported = at(cap, ck);
  if (json_object_is_type(v, json_type_string) &&
      !strcmp(json_object_get_string(v), "all"))
    a = copy(supported);
  else if (json_object_is_type(v, json_type_array))
    a = copy(v);
  if (!a || !json_object_array_length(a)) {
    if (a)
      json_object_put(a);
    return NULL;
  }
  for (size_t i = 0; i < json_object_array_length(a); i++) {
    json_object *x = json_object_array_get_idx(a, i);
    int n = json_object_get_int(x);
    if (!json_object_is_type(x, json_type_int) || n < 1 ||
        (unsigned)n > limit || !contains(supported, n)) {
      json_object_put(a);
      return NULL;
    }
    for (size_t j = 0; j < i; j++)
      if (json_object_get_int(json_object_array_get_idx(a, j)) == n) {
        json_object_put(a);
        return NULL;
      }
  }
  return a;
}
/* Public for wire/validation tests. The validated object contains explicit
 * arrays. */
json_object *radio_policy_validate(json_object *c, json_object *cap) {
  if (!c || !good(cap))
    return error("INVALID_CONFIG", "Missing radio configuration");
  if (!json_object_is_type(at(c, "mode"), json_type_string) ||
      !json_object_is_type(at(c, "nr_mode"), json_type_string))
    return error("INVALID_MODE", "Invalid network mode");
  const char *mode = jstr(c, "mode"), *nr = jstr(c, "nr_mode");
  if (strcmp(mode, "auto") && strcmp(mode, "lte") && strcmp(mode, "sa"))
    return error("INVALID_MODE", "Invalid network mode");
  if (strcmp(nr, "both") && strcmp(nr, "sa") && strcmp(nr, "nsa"))
    return error("INVALID_MODE", "Invalid NR mode");
  if (!strcmp(mode, "sa") && strcmp(nr, "sa"))
    return error("INVALID_MODE", "NR-only requires SA");
  json_object *o = ok();
  text(o, "mode", mode);
  text(o, "nr_mode", nr);
  const char *keys[] = {"lte_bands", "nr_sa_bands", "nr_nsa_bands"};
  for (unsigned i = 0; i < 3; i++) {
    json_object *a =
        bands(c, keys[i], cap, i ? "nr_bands" : "lte_bands", i ? 512 : 256);
    if (!a) {
      json_object_put(o);
      return error("INVALID_BANDS",
                   "Select at least one supported band in each group");
    }
    json_object_object_add(o, keys[i], a);
  }
  json_object *order = at(c, "order");
  if (!json_object_is_type(order, json_type_array) ||
      json_object_array_length(order) != 2) {
    json_object_put(o);
    return error("INVALID_ORDER", "Search order must contain NR and LTE");
  }
  const char *first =
                 json_object_get_string(json_object_array_get_idx(order, 0)),
             *last =
                 json_object_get_string(json_object_array_get_idx(order, 1));
  if (!first || !last ||
      !((!strcmp(first, "nr") && !strcmp(last, "lte")) ||
        (!strcmp(first, "lte") && !strcmp(last, "nr")))) {
    json_object_put(o);
    return error("INVALID_ORDER", "Invalid search order");
  }
  json_object_object_add(o, "order", copy(order));
  return o;
}
static void setmask(json_object *nas, const char *key, json_object *list,
                    unsigned len) {
  guint8 b[64] = {0};
  for (size_t i = 0; i < json_object_array_length(list); i++) {
    unsigned n = json_object_get_int(json_object_array_get_idx(list, i)) - 1;
    b[n / 8] |= 1U << (n % 8);
  }
  char *hex = hex_encode(b, len);
  text(at(nas, "tlvs"), key, hex);
  g_free(hex);
}
static json_object *target_nas(json_object *before, json_object *valid) {
  json_object *o = copy(before);
  guint16 mode = !strcmp(jstr(valid, "mode"), "lte")  ? 0x10
                 : !strcmp(jstr(valid, "mode"), "sa") ? 0x40
                                                      : 0x50;
  guint8 wire[] = {mode, 0};
  char *hex = hex_encode(wire, 2);
  text(at(o, "tlvs"), "11", hex);
  g_free(hex);
  unsigned nr = !strcmp(jstr(valid, "nr_mode"), "nsa")  ? 1
                : !strcmp(jstr(valid, "nr_mode"), "sa") ? 2
                                                        : 0;
  guint8 nrb[] = {nr, 0, 0, 0};
  hex = hex_encode(nrb, 4);
  text(at(o, "tlvs"), "2b", hex);
  g_free(hex);
  setmask(o, "23", at(valid, "lte_bands"), 32);
  setmask(o, "15", at(valid, "lte_bands"), 8);
  setmask(o, "2c", at(valid, "nr_sa_bands"), 64);
  setmask(o, "2d", at(valid, "nr_nsa_bands"), 64);
  /* CKB01 normalizes single-RAT acquisition order to a two-entry list. */
  guint8 order[3] = {2, 12, 8};
  const char *mode_name = jstr(valid, "mode");
  if (!strcmp(mode_name, "lte")) {
    order[1] = 8;
    order[2] = 12;
  } else if (!strcmp(mode_name, "auto")) {
    order[1] = !strcmp(json_object_get_string(
                           json_object_array_get_idx(at(valid, "order"), 0)),
                       "nr")
                   ? 12
                   : 8;
    order[2] = order[1] == 12 ? 8 : 12;
  }
  hex = hex_encode(order, order[0] + 1);
  text(at(o, "tlvs"), "1c", hex);
  g_free(hex);
  return o;
}
/* Same value at boot/reconnect needs no SET; poll reads after SET, never retry
 * writes. */
static const char *nas_keys[] = {"11", "23", "2c", "2d", "2b", "1c"};
static bool nas_matches(json_object *wanted, json_object *back) {
  if (!good(wanted) || !good(back))
    return false;
  for (unsigned i = 0; i < G_N_ELEMENTS(nas_keys); i++) {
    const char *v = jstr(at(wanted, "tlvs"), nas_keys[i]);
    if (!*v || strcmp(v, jstr(at(back, "tlvs"), nas_keys[i])))
      return false;
  }
  return true;
}
static bool write_nas(Modem *m, json_object *saved, json_object **readback) {
  json_object *back = get(m, 3, 0x34);
  if (nas_matches(saved, back)) {
    if (readback)
      *readback = back;
    else
      json_object_put(back);
    return true;
  }
  json_object_put(back);
  const guint8 ids[] = {0x11, 0x24, 0x2f, 0x30, 0x2e, 0x1e};
  QmiMessage *q = request(m, 3, 0x33, NULL);
  if (!q)
    return false;
  for (unsigned i = 0; i < G_N_ELEMENTS(nas_keys); i++) {
    const char *v = jstr(at(saved, "tlvs"), nas_keys[i]);
    if (!*v) {
      qmi_message_unref(q);
      return false;
    }
    addhex(q, ids[i], v);
  }
  add8(q, 0x17, 0);
  json_object *ack = call(m, q);
  bool accepted = good(ack), match = false;
  json_object_put(ack);
  back = NULL;
  for (unsigned i = 0; i < 5; i++) {
    if (back)
      json_object_put(back);
    back = get(m, 3, 0x34);
    match = accepted && nas_matches(saved, back);
    if (match || !accepted)
      break;
    g_usleep(200000);
  }
  if (readback)
    *readback = back;
  else
    json_object_put(back);
  return match;
}
static unsigned lte_band(unsigned f) {
  if (f <= 599)
    return 1;
  if (f >= 1200 && f <= 1949)
    return 3;
  if (f >= 3450 && f <= 3799)
    return 8;
  if (f >= 39650 && f <= 41589)
    return 41;
  if (f >= 41590 && f <= 43589)
    return 42;
  return 0;
}
static bool nr_active(json_object *o) {
  return good(o) && integer(o, "10") != 2;
}
static bool nr_empty(json_object *o) {
  return (!good(o) && jint(o, "protocol_error") == 3) ||
         (good(o) && integer(o, "10") == 2);
}
static bool cells_valid(json_object *nr, json_object *lte) {
  GByteArray *b = field(nr, "11"), *l = field(lte, "10");
  bool n =
      nr_empty(nr) || (good(nr) && integer(nr, "10") == 0 && b && b->len == 74);
  bool v = good(lte) && l && l->len >= 1 && l->len == 1U + 4 * l->data[0];
  if (b)
    g_byte_array_unref(b);
  if (l)
    g_byte_array_unref(l);
  return n && v;
}
static bool conflict(json_object *nr, json_object *lte, json_object *target) {
  unsigned mode = integer(target, "11"), nrmode = integer(target, "2b");
  json_object *sa = mask_list(target, "2c", 64),
              *lb = mask_list(target, "23", 32);
  bool bad = false;
  if (nr_active(nr)) {
    GByteArray *b = field(nr, "11");
    bad = !(mode & 0x40) || nrmode == 1 || !b || b->len != 74;
    if (!bad)
      for (unsigned i = 0; i < 512; i++)
        if ((b->data[10 + i / 8] & (1U << (i % 8))) && !contains(sa, i + 1))
          bad = true;
    if (b)
      g_byte_array_unref(b);
  }
  GByteArray *l = field(lte, "10");
  if (l && l->len)
    for (unsigned i = 0; i < l->data[0]; i++) {
      unsigned f = l->data[3 + 4 * i] | l->data[4 + 4 * i] << 8;
      if (!(mode & 0x10) || !contains(lb, lte_band(f)))
        bad = true;
    }
  if (l)
    g_byte_array_unref(l);
  if (sa)
    json_object_put(sa);
  if (lb)
    json_object_put(lb);
  return bad;
}
static bool cell_write(Modem *m, json_object *nr, json_object *lte,
                       bool clear) {
  QmiMessage *q = request(m, 3, 0x10e, NULL);
  if (!q)
    return false;
  bool empty = clear || nr_empty(nr);
  add32(q, 1, empty ? 2 : 0);
  if (!empty)
    addhex(q, 0x10, jstr(at(nr, "tlvs"), "11"));
  json_object *ack = call(m, q), *back = get(m, 3, 0x10f);
  bool goodnr = good(ack) &&
                (empty ? nr_empty(back)
                       : good(back) && !strcmp(jstr(at(nr, "tlvs"), "11"),
                                               jstr(at(back, "tlvs"), "11")));
  json_object_put(ack);
  json_object_put(back);
  q = request(m, 3, 0xaf, NULL);
  if (!q)
    return false;
  if (clear)
    addhex(q, 1, "00");
  else
    addhex(q, 1, jstr(at(lte, "tlvs"), "10"));
  add8(q, 0x10, 1);
  ack = call(m, q);
  back = get(m, 3, 0xd7);
  bool goodlte = good(ack) && good(back) &&
                 !strcmp(jstr(at(back, "tlvs"), "10"),
                         clear ? "00" : jstr(at(lte, "tlvs"), "10"));
  json_object_put(ack);
  json_object_put(back);
  return goodnr && goodlte;
}
static json_object *net(const char *method) {
  char *out = NULL;
  gint status = 0;
  const char *argv[] = {"/usr/libexec/timeout-coreutils",
                        "20",
                        "ubus",
                        "-t",
                        "15",
                        "-S",
                        "call",
                        "network.interface.cellular",
                        method,
                        "{}",
                        NULL};
  bool done = g_spawn_sync(NULL, (char **)argv, NULL, G_SPAWN_SEARCH_PATH, NULL,
                           NULL, &out, NULL, &status, NULL) &&
              g_spawn_check_wait_status(status, NULL);
  json_object *o = done && out ? json_tokener_parse(out) : NULL;
  g_free(out);
  if (!o)
    o = done ? ok() : failure("netifd cellular operation failed");
  return o;
}
static bool net_action(const char *method) {
  json_object *o = net(method);
  bool done = !at(o, "ok") || good(o);
  json_object_put(o);
  return done;
}
static char *boot_id(void) {
  char *s = NULL;
  if (!g_file_get_contents("/proc/sys/kernel/random/boot_id", &s, NULL, NULL))
    return g_strdup("unknown");
  return g_strstrip(s);
}
static char *start_time(pid_t pid) {
  char file[80], *s = NULL;
  snprintf(file, sizeof(file), "/proc/%ld/stat", (long)pid);
  if (!g_file_get_contents(file, &s, NULL, NULL))
    return g_strdup("");
  char *p = strrchr(s, ')'), *v = NULL;
  if (p) {
    char **f = g_strsplit(p + 2, " ", -1);
    if (g_strv_length(f) > 19)
      v = g_strdup(f[19]);
    g_strfreev(f);
  }
  g_free(s);
  return v ? v : g_strdup("");
}
static bool owner_alive(json_object *j) {
  pid_t pid = jint(j, "pid");
  if (pid <= 0 || kill(pid, 0))
    return false;
  char *s = start_time(pid);
  bool match = *s && !strcmp(s, jstr(j, "pid_start"));
  g_free(s);
  return match;
}
static json_object *record(json_object *nas, json_object *cap) {
  json_object *r = ok();
  num(r, "version", 1);
  json_object_object_add(r, "nas", copy(nas));
  json_object_object_add(r, "config", radio_policy_decode(nas, cap));
  return r;
}
static bool phase(json_object *j, const char *name) {
  text(j, "phase", name);
  num(j, "updated_at", time(NULL));
  json_object *steps = at(j, "steps");
  if (!steps) {
    steps = json_object_new_array();
    json_object_object_add(j, "steps", steps);
  }
  json_object_array_add(steps, json_object_new_string(name));
  return save("radio-transaction.json", j);
}
static bool wait_network(Modem *m, json_object *target, bool want_data,
                         json_object *j, unsigned seconds) {
  gint64 until = g_get_monotonic_time() + MIN((gint64)seconds * G_USEC_PER_SEC,
                                              (gint64)CKB01_RADIO_WAIT_US);
  bool registered = false;
  while (g_get_monotonic_time() < until &&
         (m->shutting_down || !modem_stopping)) {
    json_object *s = cell_serving(m);
    unsigned mode = integer(target, "11");
    json_object *allowed =
        mask_list(target, !strcmp(jstr(s, "rat"), "lte") ? "23" : "2c",
                  !strcmp(jstr(s, "rat"), "lte") ? 32 : 64);
    bool serving = good(s) && contains(allowed, jint(s, "band")) &&
                   ((!strcmp(jstr(s, "rat"), "lte") && (mode & 0x10)) ||
                    (!strcmp(jstr(s, "rat"), "nr") && (mode & 0x40)));
    if (allowed)
      json_object_put(allowed);
    if (!strcmp(jstr(s, "rat"), "nr") && integer(target, "2b") == 1)
      serving = false;
    json_object_object_add(j, "serving", s);
    if (serving && !registered) {
      registered = true;
      if (!phase(j, "registered"))
        return false;
    }
    json_object *n = net("status");
    bool data =
        yes(n, "up") && (json_object_array_length(at(n, "ipv4-address")) ||
                         json_object_array_length(at(n, "ipv6-address")) ||
                         json_object_array_length(at(n, "ipv6-prefix")));
    json_object_object_add(j, "network", n);
    if (serving && (!want_data || data)) {
      flag(j, "data_restored", want_data && data);
      if (want_data && !phase(j, "data_restored"))
        return false;
      return true;
    }
    g_usleep(1000000);
  }
  return false;
}
/* Called with radio.lock held, at startup and by the WDS owner on every
 * connect. */
bool radio_policy_boot(Modem *m) {
  json_object *j = load("radio-transaction.json"), *saved = load("radio.json"),
              *nas = at(saved, "nas");
  bool result = true;
  if (saved && (jint(saved, "version") != 1 || !good(nas))) {
    if (j)
      json_object_put(j);
    json_object_put(saved);
    return false;
  }
  if (yes(j, "pending")) {
    if (owner_alive(j))
      nas = at(at(j, "candidate"), "nas");
    else {
      nas = at(at(j, "before"), "nas");
      char *boot = boot_id();
      bool same = !strcmp(boot, jstr(j, "host_boot_id"));
      g_free(boot);
      result =
          nas && write_nas(m, nas, NULL) && save("radio.json", at(j, "before"));
      if (result && same && yes(j, "cells_changed"))
        result = cell_write(m, at(j, "nr_before"), at(j, "lte_before"), false);
      if (result) {
        flag(j, "pending", false);
        flag(j, "restoration_pending", false);
        phase(j, "interrupted_restored");
      } else {
        flag(j, "restoration_pending", true);
        phase(j, "restore_failed");
      }
      if (j)
        json_object_put(j);
      if (saved)
        json_object_put(saved);
      return result;
    }
  }
  if (nas)
    result = write_nas(m, nas, NULL);
  else {
    QmiMessage *q = request(m, 3, 0x33, NULL);
    if (q) {
      add16(q, 0x11, 0x50);
      addhex(q, 0x16, "0000000000");
      add8(q, 0x17, 0);
    }
    json_object *r = call(m, q);
    result = good(r);
    json_object_put(r);
  }
  if (j)
    json_object_put(j);
  if (saved)
    json_object_put(saved);
  return result;
}
static json_object *status(Modem *m) {
  json_object *ssp = get(m, 3, 0x34), *cap = get(m, 2, 0x45), *o = ok();
  json_object_object_add(o, "config", radio_policy_decode(ssp, cap));
  flag(o, "ok", good(at(o, "config")));
  json_object_object_add(o, "capabilities", cap);
  json_object_object_add(o, "raw", ssp);
  json_object_object_add(o, "saved", load("radio.json"));
  json_object_object_add(o, "previous", load("radio-previous.json"));
  json_object_object_add(o, "transaction", load("radio-transaction.json"));
  json_object_object_add(o, "serving", cell_serving(m));
  GByteArray *b = field(ssp, "2b");
  flag(o, "nr_mode_available", b && b->len == 4);
  if (b)
    g_byte_array_unref(b);
  return o;
}
json_object *radio_policy_control(Modem *m, int argc, char **argv) {
  if (argc == 1 && !strcmp(argv[0], "status"))
    return status(m);
  if (argc == 1 && (!strcmp(argv[0], "boot") || !strcmp(argv[0], "recover"))) {
    json_object *pending = load("radio-transaction.json");
    bool was_pending = yes(pending, "pending"), was_up = yes(pending, "was_up");
    if (was_pending && owner_alive(pending)) {
      if (pending)
        json_object_put(pending);
      return error("BUSY", "Radio worker is still running");
    }
    if (pending)
      json_object_put(pending);
    bool restart = was_pending && was_up;
    if (restart && !net_action("down"))
      return error("NETIFD_DOWN", "Cannot stop interrupted cellular session");
    int writer = was_pending ? modem_radio_lock(CKB01_WRITER_LOCK, 30) : -1;
    int fd = modem_radio_lock(CKB01_RADIO_LOCK, 30);
    bool done =
        fd >= 0 && (!was_pending || writer >= 0) && radio_policy_boot(m);
    if (fd >= 0)
      close(fd);
    if (writer >= 0)
      close(writer);
    if (done && restart) {
      json_object *j = load("radio-transaction.json");
      done = net_action("up");
      if (done)
        done = wait_network(m, at(at(j, "before"), "nas"), true, j, 50);
      if (j) {
        flag(j, "pending", !done);
        flag(j, "restoration_pending", !done);
        phase(j, done ? "interrupted_restored" : "restore_failed");
        json_object_put(j);
      }
    }
    if (!done)
      return failure("Cannot apply saved radio policy");
    json_object *o = ok();
    json_object_object_add(o, "candidate", load("radio.json"));
    json_object_object_add(o, "serving", cell_serving(m));
    return o;
  }

  bool apply = argc == 2 && !strcmp(argv[0], "apply"),
       restore = argc == 2 && !strcmp(argv[0], "restore"),
       defaults = argc == 2 && !strcmp(argv[0], "defaults");
  if (!apply && !restore && !defaults)
    return error(
        "INVALID_ACTION",
        "radio-policy status|boot|apply FILE|restore FILE|defaults FILE");
  int policyfd = modem_radio_lock(CKB01_POLICY_LOCK, 0);
  if (policyfd < 0)
    return error("BUSY", "Radio operation is running");
  int radiofd = -1, writerfd = -1;
  json_object *o = NULL, *input = json_object_from_file(argv[1]), *ssp = NULL,
              *cap = NULL, *nr = NULL, *lte = NULL, *baseline = NULL,
              *candidate = NULL, *j = NULL, *target = NULL, *valid = NULL,
              *current = NULL;
  bool stopped = false, changed = false, was_up = false, cells_changed = false;
  json_object *pending = load("radio-transaction.json");
  if (yes(pending, "pending")) {
    o = error("RECOVERY_REQUIRED",
              "Restore the interrupted radio operation first");
    if (pending)
      json_object_put(pending);
    goto done;
  }
  if (pending)
    json_object_put(pending);
  if (at(input, "clear_cell_lock") &&
      !json_object_is_type(at(input, "clear_cell_lock"), json_type_boolean)) {
    o = error("INVALID_CONFIG", "clear_cell_lock must be a boolean");
    goto done;
  }
  if (!input) {
    o = error("INVALID_CONFIG", "Missing radio request");
    goto done;
  }
  radiofd = modem_radio_lock(CKB01_RADIO_LOCK, 30);
  if (radiofd < 0) {
    o = error("BUSY", "Radio operation is running");
    goto done;
  }
  ssp = get(m, 3, 0x34);
  cap = get(m, 2, 0x45);
  nr = get(m, 3, 0x10f);
  lte = get(m, 3, 0xd7);
  if (!good(ssp) || !good(cap) || !cells_valid(nr, lte)) {
    o = error("BASELINE_UNAVAILABLE",
              "Cannot save radio and cell-lock baseline");
    goto done;
  }
  baseline = record(ssp, cap);
  current = load("radio.json");
  if (restore) {
    candidate = load("radio-previous.json");
    if (!candidate || jint(candidate, "version") != 1 ||
        !good(at(candidate, "nas"))) {
      o = error("NO_PREVIOUS", "No previous radio configuration");
      goto done;
    }
    target = copy(at(candidate, "nas"));
  } else {
    json_object *config = at(input, "config"), *def = NULL;
    if (defaults) {
      def = radio_policy_decode(ssp, cap);
      text(def, "lte_bands", "all");
      text(def, "nr_sa_bands", "all");
      text(def, "nr_nsa_bands", "all");
      if (json_object_array_length(at(def, "order")) != 2)
        json_object_object_add(def, "order",
                               json_tokener_parse("[\"nr\",\"lte\"]"));
      config = def;
    }
    valid = radio_policy_validate(config, cap);
    if (def)
      json_object_put(def);
    if (!good(valid)) {
      o = json_object_get(valid);
      goto done;
    }
    GByteArray *nrmode = field(ssp, "2b");
    bool available = nrmode && nrmode->len == 4;
    if (nrmode)
      g_byte_array_unref(nrmode);
    if (!available) {
      o = error("QMI_FORMAT", "CKB01 NR operating mode is unavailable");
      goto done;
    }
    target = target_nas(ssp, valid);
    candidate = record(target, cap);
  }
  bool collision = conflict(nr, lte, target);
  if (collision && !yes(input, "clear_cell_lock")) {
    o = error("CELL_LOCK_CONFLICT",
              "Cell lock conflicts with the selected radio configuration");
    flag(o, "can_clear", true);
    goto done;
  }
  j = ok();
  flag(j, "pending", true);
  flag(j, "restoration_pending", false);
  num(j, "pid", getpid());
  char *st = start_time(getpid()), *boot = boot_id();
  text(j, "pid_start", st);
  text(j, "host_boot_id", boot);
  g_free(st);
  g_free(boot);
  json_object_object_add(j, "before", copy(baseline));
  json_object_object_add(j, "candidate", copy(candidate));
  json_object_object_add(j, "requested", copy(candidate));
  json_object_object_add(j, "nr_before", copy(nr));
  json_object_object_add(j, "lte_before", copy(lte));
  json_object *network = net("status");
  if (at(network, "ok") && !good(network)) {
    json_object_put(network);
    o = error("NETIFD_UNAVAILABLE", "Cannot read cellular interface state");
    goto done;
  }
  was_up = yes(network, "up") || yes(network, "pending");
  flag(j, "was_up", was_up);
  json_object_put(network);
  if (!save("radio.json", current ? current : baseline) ||
      !phase(j, "applying")) {
    o = error("PERSIST_FAILED", "Cannot save radio baseline");
    goto done;
  }
  close(radiofd);
  radiofd = -1;
  if (was_up) {
    stopped = true;
    if (!net_action("down")) {
      o = error("NETIFD_DOWN", "Cannot stop the cellular session");
      goto rollback;
    }
  }
  writerfd = modem_radio_lock(CKB01_WRITER_LOCK, 30);
  radiofd = modem_radio_lock(CKB01_RADIO_LOCK, 30);
  if (writerfd < 0 || radiofd < 0) {
    o = error("BUSY", "WDS owner or radio worker did not release its lock");
    goto rollback;
  }
  if (modem_stopping) {
    o = error("CANCELLED", "Radio operation cancelled");
    goto rollback;
  }
  if (collision) {
    cells_changed = true;
    flag(j, "cells_changed", true);
    if (!phase(j, "clearing_cell_lock") || !cell_write(m, nr, lte, true)) {
      o = error("CELL_CLEAR_FAILED", "Cannot clear the conflicting cell lock");
      goto rollback;
    }
  }
  changed = true;
  json_object *back = NULL;
  if (!write_nas(m, target, &back)) {
    json_object_object_add(j, "rejected_readback", back);
    o = error("READBACK_MISMATCH",
              "Radio configuration readback does not match");
    goto rollback;
  }
  json_object_object_add(candidate, "nas", back);
  json_object_object_add(j, "candidate", copy(candidate));
  if (!phase(j, "readback")) {
    o = error("PERSIST_FAILED", "Cannot save applied radio state");
    goto rollback;
  }
  close(radiofd);
  radiofd = -1;
  close(writerfd);
  writerfd = -1;
  if (was_up && !net_action("up")) {
    o = error("NETIFD_UP", "Cannot restart cellular data");
    goto rollback;
  }
  if (!wait_network(m, target, was_up, j, 120)) {
    o = error("NETWORK_TIMEOUT",
              "Registration or cellular data did not recover");
    goto rollback;
  }
  if (!save("radio-previous.json", baseline) ||
      !save("radio.json", candidate)) {
    o = error("PERSIST_FAILED", "Cannot commit radio configuration");
    goto rollback;
  }
  flag(j, "pending", false);
  flag(j, "ok", true);
  if (!phase(j, "complete")) {
    flag(j, "pending", true);
    o = error("PERSIST_FAILED", "Cannot finalize radio transaction");
    goto rollback;
  }
  o = copy(j);
  goto done;
rollback:
  if (!o)
    o = error("APPLY_FAILED", "Radio operation failed");
  if (j) {
    /* Recovery updates serving/network in place. Preserve the failed target's
     * evidence before those fields become the recovered baseline's state. */
    json_object *failed = copy(o);
    text(failed, "phase", jstr(j, "phase"));
    num(failed, "monotonic_ms", g_get_monotonic_time() / 1000);
    num(failed, "unix_time", time(NULL));
    const char *evidence[] = {"serving", "network", "candidate",
                              "rejected_readback"};
    for (unsigned i = 0; i < G_N_ELEMENTS(evidence); i++)
      if (at(j, evidence[i]))
        json_object_object_add(failed, evidence[i], copy(at(j, evidence[i])));
    json_object_object_add(j, "failure_snapshot", failed);
    phase(j, "rolling_back");
    bool shut = m->shutting_down;
    m->shutting_down = true;
    g_cancellable_reset(m->cancel);
    bool repaired = true;
    if (radiofd >= 0) {
      close(radiofd);
      radiofd = -1;
    }
    if (writerfd >= 0) {
      close(writerfd);
      writerfd = -1;
    }
    if (stopped || was_up)
      repaired = net_action("down") && repaired;
    writerfd = modem_radio_lock(CKB01_WRITER_LOCK, 30);
    radiofd = modem_radio_lock(CKB01_RADIO_LOCK, 30);
    repaired = writerfd >= 0 && radiofd >= 0 && repaired;
    if (repaired && changed)
      repaired = write_nas(m, ssp, NULL);
    if (repaired && cells_changed)
      repaired = cell_write(m, nr, lte, false);
    if (repaired)
      repaired = save("radio.json", baseline);
    json_object_object_add(j, "candidate", copy(baseline));
    flag(j, "pending", true);
    flag(j, "restoration_pending", !repaired);
    phase(j, repaired ? "rolling_back" : "restore_failed");
    if (radiofd >= 0) {
      close(radiofd);
      radiofd = -1;
    }
    if (writerfd >= 0) {
      close(writerfd);
      writerfd = -1;
    }
    if (was_up) {
      repaired = net_action("up") && repaired;
      if (repaired)
        repaired = wait_network(m, ssp, true, j, 50);
    }
    flag(j, "pending", !repaired);
    flag(j, "restoration_pending", !repaired);
    flag(j, "ok", false);
    text(j, "error", jstr(o, "error"));
    text(j, "code", jstr(o, "code"));
    phase(j, repaired ? "rolled_back" : "restore_failed");
    json_object_put(o);
    o = copy(j);
    m->shutting_down = shut;
  }
done:
  if (radiofd >= 0)
    close(radiofd);
  if (writerfd >= 0)
    close(writerfd);
  close(policyfd);
  if (input)
    json_object_put(input);
  if (ssp)
    json_object_put(ssp);
  if (cap)
    json_object_put(cap);
  if (nr)
    json_object_put(nr);
  if (lte)
    json_object_put(lte);
  if (baseline)
    json_object_put(baseline);
  if (candidate)
    json_object_put(candidate);
  if (j)
    json_object_put(j);
  if (target)
    json_object_put(target);
  if (valid)
    json_object_put(valid);
  if (current)
    json_object_put(current);
  return o ? o : failure("Radio operation failed");
}
