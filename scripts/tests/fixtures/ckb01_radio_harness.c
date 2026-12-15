#include "modem.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static json_object *ssp;
static bool net_up = true, nr_active = true;
static unsigned sets, ups, downs, clears, nr_sets;
static const char *scenario;
static json_object *at(json_object *o, const char *k) {
  json_object *v = NULL;
  json_object_object_get_ex(o, k, &v);
  return v;
}
static void text(json_object *o, const char *k, const char *v) {
  json_object_object_add(o, k, json_object_new_string(v));
}
static json_object *result(bool v) {
  json_object *o = json_object_new_object();
  json_object_object_add(o, "ok", json_object_new_boolean(v));
  json_object_object_add(o, "tlvs", json_object_new_object());
  if (!v)
    json_object_object_add(o, "protocol_error", json_object_new_int(3));
  return o;
}
static void field(json_object *o, const char *k, const char *v) {
  text(at(o, "tlvs"), k, v);
}
static json_object *caps(void) {
  return json_tokener_parse("{\"ok\":true,\"lte_bands\":[1,3,8,41,42],\"nr_"
                            "bands\":[1,3,8,41,77,78]}");
}
static void mask(const char *key, unsigned n, unsigned len) {
  guint8 b[64] = {0};
  b[(n - 1) / 8] = 1U << ((n - 1) % 8);
  char *hex = hex_encode(b, len);
  field(ssp, key, hex);
  g_free(hex);
}
QmiMessage *__wrap_request(Modem *m, guint8 s, guint16 id, GError **e) {
  (void)m;
  (void)e;
  return qmi_message_new(s, 1, 1, id);
}
json_object *__wrap_execute(Modem *m, QmiMessage *q, bool pdc, GError **e) {
  (void)m;
  (void)pdc;
  (void)e;
  unsigned id = qmi_message_get_message_id(q),
           service = qmi_message_get_service(q);
  if (service == 2 && id == 0x45)
    return caps();
  if (id == 0x34)
    return json_tokener_parse(json_object_to_json_string(ssp));
  if (id == 0x33) {
    sets++;
    const guint8 types[] = {0x11, 0x24, 0x2f, 0x30, 0x2e, 0x1e};
    const char *keys[] = {"11", "23", "2c", "2d", "2b", "1c"};
    for (unsigned i = 0; i < 6; i++) {
      guint16 n = 0;
      const guint8 *b = qmi_message_get_raw_tlv(q, types[i], &n);
      if (b) {
        char *hex = hex_encode(b, n);
        field(ssp, keys[i], hex);
        g_free(hex);
      }
    }
    if (!strcmp(jstr(at(ssp, "tlvs"), "11"), "1000"))
      field(ssp, "1c", "02080c");
    if (!strcmp(jstr(at(ssp, "tlvs"), "11"), "4000"))
      field(ssp, "1c", "020c08");
    if (!strcmp(scenario, "mismatch") && sets == 1)
      field(ssp, "2b", "02000000");
    if (!strcmp(scenario, "cancel") && sets == 1)
      modem_stopping = 1;
    return result(true);
  }
  if (id == 0x10f) {
    json_object *r = result(nr_active);
    if (nr_active) {
      guint8 b[74];
      assert(cell_identity(b, 928, 504990, 30, 41));
      char *hex = hex_encode(b, 74);
      field(r, "10", "00000000");
      field(r, "11", hex);
      g_free(hex);
    }
    return r;
  }
  if (id == 0x10e) {
    guint16 n = 0;
    const guint8 *b = qmi_message_get_raw_tlv(q, 1, &n);
    assert(n == 4);
    nr_active = b[0] != 2;
    if (nr_active)
      nr_sets++;
    else
      clears++;
    return result(true);
  }
  if (id == 0xd7) {
    json_object *r = result(true);
    field(r, "10", "00");
    return r;
  }
  if (id == 0xaf)
    return result(true);
  if (id == 0x4d) {
    json_object *r = result(true);
    if (!strcmp(jstr(at(ssp, "tlvs"), "11"), "1000"))
      field(r, "14", "020000");
    else {
      field(r, "4a", "020000");
      field(r, "5d", "01000000");
    }
    return r;
  }
  if (id == 0x43) {
    json_object *r = result(true);
    if (!strcmp(jstr(at(ssp, "tlvs"), "11"), "1000"))
      field(r, "13",
            "0164f000d4b8809c8d0f140587000318162a038700abffcdfcf2fd2e00880079ff"
            "65fc56fd2300860071ff3bfc56fd1f00");
    else {
      field(r, "2e", "9eb40700");
      field(r, "2f", "64f00040047e65c0111305000000a00388ff12fd7300");
    }
    return r;
  }
  if (id == 0x31) {
    json_object *r = result(true);
    field(r, "11",
          !strcmp(jstr(at(ssp, "tlvs"), "11"), "1000") ? "01087a0014050000"
                                                       : "010c03019eb40700");
    return r;
  }
  return result(false);
}
gboolean __wrap_g_spawn_sync(const gchar *cwd, gchar **argv, gchar **env,
                             GSpawnFlags flags, GSpawnChildSetupFunc setup,
                             gpointer data, gchar **out, gchar **err,
                             gint *status, GError **error) {
  (void)cwd;
  (void)env;
  (void)flags;
  (void)setup;
  (void)data;
  (void)err;
  (void)error;
  assert(!strcmp(argv[7], "network.interface.cellular"));
  const char *method = argv[8];
  if (!strcmp(method, "down")) {
    downs++;
    net_up = false;
  }
  if (!strcmp(method, "up")) {
    ups++;
    net_up = strcmp(scenario, "network-fail") || ups > 1;
  }
  if (out)
    *out = g_strdup(!strcmp(method, "status")
                        ? (net_up ? "{\"up\":true,\"ipv4-address\":[{"
                                    "\"address\":\"10.0.0.2\"}]}"
                                  : "{\"up\":false}")
                        : "{}");
  if (status)
    *status = 0;
  return TRUE;
}
int main(int argc, char **argv) {
  assert(argc >= 2);
  scenario = argv[1];
  ssp = result(true);
  field(ssp, "11", "5000");
  field(ssp, "2b", "02000000");
  field(ssp, "1c", "020c08");
  mask("23", 3, 32);
  mask("15", 3, 8);
  mask("2c", 41, 64);
  mask("2d", 41, 64);
  Modem m = {0};
  m.cancel = g_cancellable_new();
  json_object *r = NULL, *cap = caps();
  if (!strcmp(scenario, "validate")) {
    assert(argc == 3);
    json_object *input = json_tokener_parse(argv[2]);
    r = radio_policy_validate(input, cap);
    json_object_put(input);
  } else if (!strcmp(scenario, "decode"))
    r = radio_policy_decode(ssp, cap);
  else if (!strcmp(scenario, "boot")) {
    char *args[] = {"boot"};
    r = radio_policy_control(&m, 1, args);
  } else {
    assert(argc == 3);
    char *args[] = {!strcmp(scenario, "restore")    ? "restore"
                    : !strcmp(scenario, "defaults") ? "defaults"
                                                    : "apply",
                    argv[2]};
    r = radio_policy_control(&m, 2, args);
  }
  json_object_object_add(r, "test_sets", json_object_new_int(sets));
  json_object_object_add(r, "test_clears", json_object_new_int(clears));
  json_object_object_add(r, "test_nr_sets", json_object_new_int(nr_sets));
  json_object_object_add(r, "test_downs", json_object_new_int(downs));
  json_object_object_add(r, "test_ups", json_object_new_int(ups));
  json_object_object_add(r, "test_ssp", ssp);
  puts(json_object_to_json_string(r));
  json_object_put(r);
  json_object_put(cap);
  g_object_unref(m.cancel);
  return 0;
}
