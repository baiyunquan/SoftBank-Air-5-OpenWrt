/* SPDX-License-Identifier: GPL-2.0-only */
#include "modem.h"
#include <arpa/inet.h>
#include <net/if.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define CKB01_RMNET_IFNAME "rmnet_data0"
#define CKB01_RMNET_MUX_ID 128
#define CKB01_WDA_QMAPV5 9
#define CKB01_WDA_DL_MAX_DATAGRAMS 20
#define CKB01_WDA_DL_MAX_SIZE 16384

static json_object *run(Modem *m, QmiMessage *q) {
  GError *e = NULL;
  json_object *r = execute(m, q, false, &e);
  if (q)
    qmi_message_unref(q);
  if (!r)
    r = failure(e ? e->message : "client unavailable");
  g_clear_error(&e);
  return r;
}
static void endpoint(QmiMessage *q, guint8 t, guint32 ep) {
  guint32 data[] = {GUINT32_TO_LE(3), GUINT32_TO_LE(ep)};
  qmi_message_add_raw_tlv(q, t, (guint8 *)data, 8, NULL);
}
static guint32 value(json_object *o, const char *key) {
  json_object *t = NULL;
  if (!json_object_object_get_ex(o, "tlvs", &t))
    return 0;
  GByteArray *b = hex_decode(jstr(t, key), NULL);
  guint32 v = 0;
  if (b && b->len == 4)
    memcpy(&v, b->data, 4);
  if (b)
    g_byte_array_unref(b);
  return GUINT32_FROM_LE(v);
}
static void spawn_ip(const char *const *args, bool *ok) {
  gint status = 0;
  GError *e = NULL;
  *ok = g_spawn_sync(NULL, (char **)args, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL,
                     NULL, NULL, &status, &e) &&
        g_spawn_check_wait_status(status, &e);
  if (e) {
    fprintf(stderr, "%s\n", e->message);
    g_error_free(e);
  }
}
static void publish(const char *iface, const char *data, json_object *four,
                    json_object *six) {
  json_object *o = json_object_new_object();
  json_object_object_add(o, "ifname", json_object_new_string(data));
  json_object_object_add(o, "up", json_object_new_boolean(four || six));
  if (four)
    json_object_object_add(o, "ipv4", json_object_get(four));
  if (six)
    json_object_object_add(o, "ipv6", json_object_get(six));
  json_object_to_file_ext("/tmp/ckb01-cellular-session.json", o,
                          JSON_C_TO_STRING_PRETTY);
  const char *args[] = {
      "/lib/netifd/ckb01-update", iface,
      json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN), NULL};
  gint status = 0;
  GError *e = NULL;
  if (!g_spawn_sync(NULL, (char **)args, NULL, 0, NULL, NULL, NULL, NULL,
                    &status, &e) ||
      !g_spawn_check_wait_status(status, &e))
    fprintf(stderr, "netifd update: %s\n", e ? e->message : "failed");
  g_clear_error(&e);
  json_object_put(o);
}
static bool read_sysfs_num(const char *dev, const char *attr, int base,
                           long *out) {
  char path[128], buf[64];
  int n = snprintf(path, sizeof(path), "/sys/class/net/%s/%s", dev, attr);
  if (n < 0 || (size_t)n >= sizeof(path))
    return false;
  FILE *f = fopen(path, "r");
  if (!f)
    return false;
  bool ok = fgets(buf, sizeof(buf), f) != NULL;
  fclose(f);
  if (!ok)
    return false;
  char *end = NULL;
  long v = strtol(buf, &end, base);
  if (end == buf)
    return false;
  *out = v;
  return true;
}
static bool claim_link(const char *iface, const char *net) {
  json_object *o = json_object_new_object();
  json_object_object_add(o, "ifname", json_object_new_string(net));
  json_object_object_add(o, "up", json_object_new_boolean(true));
  const char *args[] = {
      "/lib/netifd/ckb01-update", iface,
      json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN), NULL};
  gint status = 0;
  GError *e = NULL;
  bool ok = g_spawn_sync(NULL, (char **)args, NULL, 0, NULL, NULL, NULL, NULL,
                         &status, &e) &&
            g_spawn_check_wait_status(status, &e);
  if (!ok)
    fprintf(stderr, "netifd pre-claim: %s\n", e ? e->message : "failed");
  g_clear_error(&e);
  json_object_put(o);
  return ok;
}
static bool wait_netifd_claim(const char *parent, const char *net,
                              long before_cc, bool have_before_cc) {
  bool links_up = false;
  for (unsigned elapsed = 0; elapsed <= 3000 && !modem_stopping; elapsed += 50) {
    long cur_cc = 0, carrier = 0, flags = 0;
    bool have_cc = read_sysfs_num(parent, "carrier_changes", 10, &cur_cc);
    bool have_car = read_sysfs_num(parent, "carrier", 10, &carrier);
    bool have_flg = read_sysfs_num(net, "flags", 16, &flags);
    links_up = have_car && carrier == 1 && have_flg && ((flags & IFF_UP) != 0);
    if (have_before_cc && have_cc && cur_cc >= before_cc + 2 && links_up) {
      for (unsigned s = 0; s < 200 && !modem_stopping; s += 50)
        g_usleep(50000);
      return !modem_stopping;
    }
    if ((!have_before_cc || !have_cc || cur_cc == before_cc) && links_up &&
        elapsed >= 500)
      return true;
    g_usleep(50000);
  }
  if (!modem_stopping)
    fprintf(stderr, "wait_netifd_claim timed out (links_up=%d)\n",
            links_up ? 1 : 0);
  return links_up && !modem_stopping;
}
static json_object *settings(Modem *m) {
  QmiMessage *q = request(m, 1, 0x2d, NULL);
  if (!q)
    return failure("WDS unavailable");
  add32(q, 0x10,
        QMI_WDS_REQUESTED_SETTINGS_DNS_ADDRESS |
            QMI_WDS_REQUESTED_SETTINGS_IP_ADDRESS |
            QMI_WDS_REQUESTED_SETTINGS_GATEWAY_INFO |
            QMI_WDS_REQUESTED_SETTINGS_MTU |
            QMI_WDS_REQUESTED_SETTINGS_IP_FAMILY);
  json_object *r = run(m, q);
  if (!good(r))
    return r;
  json_object *tlvs = NULL;
  json_object_object_get_ex(r, "tlvs", &tlvs);
  const char *keys[] = {"1e", "20", "21", "15", "16", "25", "26", "27", "28"};
  const char *names[] = {"address",  "gateway",  "netmask", "dns1",  "dns2",
                         "address6", "gateway6", "dns6_1",  "dns6_2"};
  for (unsigned i = 0; i < 9; i++) {
    GByteArray *b = hex_decode(jstr(tlvs, keys[i]), NULL);
    if (!b)
      continue;
    char address[INET6_ADDRSTRLEN];
    if (i < 5 && b->len == 4) {
      guint32 v;
      memcpy(&v, b->data, 4);
      v = GUINT32_TO_BE(GUINT32_FROM_LE(v));
      if (inet_ntop(AF_INET, &v, address, sizeof(address)))
        json_object_object_add(r, names[i], json_object_new_string(address));
    }
    if (i >= 5 && b->len == (i < 7 ? 17U : 16U)) {
      if (inet_ntop(AF_INET6, b->data, address, sizeof(address)))
        json_object_object_add(r, names[i], json_object_new_string(address));
      if (i == 5)
        json_object_object_add(r, "prefix6", json_object_new_int(b->data[16]));
    }
    g_byte_array_unref(b);
  }
  json_object_object_add(r, "mtu", json_object_new_int64(value(r, "29")));
  return r;
}
bool bind_wds(Modem *m, guint32 ep, unsigned family) {
  QmiMessage *q = request(m, 1, 0xa2, NULL);
  if (!q)
    return false;
  endpoint(q, 0x10, ep);
  add8(q, 0x11, CKB01_RMNET_MUX_ID);
  add32(q, 0x13, 1);
  json_object *r = run(m, q);
  bool ok = good(r);
  json_object_put(r);
  if (!ok)
    return false;
  q = request(m, 1, 0x4d, NULL);
  if (!q)
    return false;
  add8(q, 1, family);
  r = run(m, q);
  ok = good(r);
  json_object_put(r);
  return ok;
}
static json_object *start(Modem *m, const char *apn, unsigned family) {
  QmiMessage *q = request(m, 1, 0x20, NULL);
  if (!q)
    return failure("WDS unavailable");
  qmi_message_add_raw_tlv(q, 0x14, (const guint8 *)apn, strlen(apn), NULL);
  add8(q, 0x16, 0);
  add8(q, 0x19, family);
  return run(m, q);
}
static void end(Modem *m, guint32 handle) {
  m->shutting_down = true;
  if (!handle)
    return;
  QmiMessage *q = request(m, 1, 0x21, NULL);
  if (!q)
    return;
  add32(q, 1, handle);
  json_object *r = run(m, q);
  json_object_put(r);
}
static bool connected(Modem *m) {
  json_object *r = run(m, request(m, 1, 0x22, NULL)), *t = NULL;
  json_object_object_get_ex(r, "tlvs", &t);
  bool ok = good(r) && g_str_has_prefix(jstr(t, "01"), "02");
  json_object_put(r);
  return ok;
}
static bool check_qmapv5_format(json_object *r) {
  const char *keys[] = {"qos_header", "link_layer", "uplink_aggregation",
                        "downlink_aggregation", "downlink_max_datagrams",
                        "downlink_max_size"};
  const int64_t expected[] = {0,
                              2,
                              CKB01_WDA_QMAPV5,
                              CKB01_WDA_QMAPV5,
                              CKB01_WDA_DL_MAX_DATAGRAMS,
                              CKB01_WDA_DL_MAX_SIZE};
  if (!good(r))
    return false;
  for (unsigned i = 0; i < G_N_ELEMENTS(keys); i++) {
    if (jint(r, keys[i]) != expected[i])
      return false;
  }
  return true;
}
bool confirm_data_format(Modem *m, guint32 ep) {
  /* Measured on this module's OEM QMI14 path and live QMAP_V5 verification. */
  if (ep != 4) {
    fprintf(stderr, "CKB01 requires measured PCIe endpoint type=3/interface=4\n");
    return false;
  }
  QmiMessage *q = request(m, 26, 0x20, NULL);
  if (!q)
    return false;
  add8(q, 0x10, 0);
  add32(q, 0x11, 2);
  add32(q, 0x12, CKB01_WDA_QMAPV5);
  add32(q, 0x13, CKB01_WDA_QMAPV5);
  add32(q, 0x15, CKB01_WDA_DL_MAX_DATAGRAMS);
  add32(q, 0x16, CKB01_WDA_DL_MAX_SIZE);
  endpoint(q, 0x17, ep);
  json_object *r = run(m, q);
  fprintf(stderr, "WDA SET PCIe endpoint 4: %s\n", json_object_to_json_string(r));
  bool ok = check_qmapv5_format(r);
  json_object_put(r);
  if (!ok) {
    fprintf(stderr, "OEM raw-IP/QMAP_V5 format not confirmed on WDA SET; data stays DOWN\n");
    return false;
  }
  q = request(m, 26, 0x21, NULL);
  if (!q)
    return false;
  endpoint(q, 0x10, ep);
  r = run(m, q);
  fprintf(stderr, "WDA GET PCIe endpoint 4: %s\n", json_object_to_json_string(r));
  ok = check_qmapv5_format(r);
  json_object_put(r);
  if (!ok)
    fprintf(stderr, "OEM raw-IP/QMAP_V5 format not confirmed on WDA GET; data stays DOWN\n");
  return ok;
}
int session(Modem *m, const char *apn, const char *iface, const char *device,
            guint32 ep) {
  json_object *d = discover();
  char *data = g_strdup(jstr(d, "data"));
  json_object_put(d);
  if (!*data || ep != 4) {
    if (ep != 4)
      fprintf(stderr, "CKB01 requires measured PCIe endpoint type=3/interface=4\n");
    g_free(data);
    return 1;
  }
  QmiMessage *q;
  json_object *r;
  bool ok = false;
  bool rmnet_created = false;
  bool netifd_claimed = false;
  if (if_nametoindex(CKB01_RMNET_IFNAME) != 0) {
    const char *stale[] = {"ip", "link", "del", CKB01_RMNET_IFNAME, NULL};
    spawn_ip(stale, &ok);
  }
  const char *mtu[] = {"ip", "link", "set", "dev", data, "mtu", "16384", NULL};
  spawn_ip(mtu, &ok);
  if (!ok) {
    g_free(data);
    return 1;
  }
  const char *up[] = {"ip", "link", "set", "dev", data, "up", NULL};
  spawn_ip(up, &ok);
  if (!ok)
    goto cleanup;
  const char *add_rmnet[] = {"ip", "link", "add", CKB01_RMNET_IFNAME, "link", data,
                             "type", "rmnet", "mux_id", "128",
                             "ingress-deaggregation", "on",
                             "ingress-mapv5-checksum", "on",
                             "egress-mapv5-checksum", "on", NULL};
  spawn_ip(add_rmnet, &ok);
  if (!ok)
    goto cleanup;
  rmnet_created = true;
  const char *rmnet_up[] = {"ip", "link", "set", "dev", CKB01_RMNET_IFNAME,
                            "mtu", "1500", "up", NULL};
  spawn_ip(rmnet_up, &ok);
  if (!ok)
    goto cleanup;
  bool csum_ok = false;
  const char *csum[] = {"ethtool", "-K", CKB01_RMNET_IFNAME,
                        "rx", "on", "tx", "on", NULL};
  spawn_ip(csum, &csum_ok);
  if (!csum_ok)
    fprintf(stderr, "warning: failed to enable hardware checksum offload on %s\n",
            CKB01_RMNET_IFNAME);
  {
    long before_cc = 0;
    bool have_cc = read_sysfs_num(data, "carrier_changes", 10, &before_cc);
    if (!claim_link(iface, CKB01_RMNET_IFNAME))
      goto cleanup;
    netifd_claimed = true;
    if (!wait_netifd_claim(data, CKB01_RMNET_IFNAME, before_cc, have_cc))
      goto cleanup;
  }
  if (!confirm_data_format(m, ep))
    goto cleanup;
  const char *net = CKB01_RMNET_IFNAME;
  int radio_lock = modem_radio_lock("/var/lock/ckb01-radio.lock", 30);
  if (radio_lock < 0) goto cleanup;
  q = request(m, 3, 0x33, NULL);
  if (!q) {
    close(radio_lock);
    goto cleanup;
  }
  add16(q, 0x11, 0x50);
  addhex(q, 0x16, "0000000000");
  add8(q, 0x17, 0);
  r = run(m, q);
  close(radio_lock);
  ok = good(r);
  json_object_put(r);
  if (!ok)
    goto cleanup;
  if (!bind_wds(m, ep, 4))
    goto cleanup;
  Modem v6;
  GError *error = NULL;
  bool opened = modem_open(&v6, device, &error);
  if (!opened) {
    fprintf(stderr, "IPv6 control open: %s\n",
            error ? error->message : "failed");
    g_clear_error(&error);
    modem_close(&v6);
    goto cleanup;
  }
  guint32 h4 = 0, h6 = 0;
  r = start(m, apn, 4);
  h4 = good(r) ? value(r, "01") : 0;
  fprintf(stderr, "IPv4 start: %s\n", json_object_to_json_string(r));
  json_object_put(r);
  if (!h4) {
    modem_close(&v6);
    goto cleanup;
  }
  if (bind_wds(&v6, ep, 6)) {
    r = start(&v6, apn, 6);
    h6 = good(r) ? value(r, "01") : 0;
    fprintf(stderr, "IPv6 start: %s\n",
            json_object_to_json_string(
                r)); /* Only explicit unsupported IP-family or 3GPP IPv4-only
                        permits fallback. */
    bool fallback = jint(r, "protocol_error") ==
                    QMI_PROTOCOL_ERROR_INVALID_IP_FAMILY_PREFERENCE;
    json_object *t = NULL;
    json_object_object_get_ex(r, "tlvs", &t);
    const char *reason = jstr(t, "11");
    if (!strcmp(reason, "06003200"))
      fallback = true;
    json_object_put(r);
    if (!h6 && !fallback) {
      end(m, h4);
      modem_close(&v6);
      goto cleanup;
    }
  } else {
    end(m, h4);
    modem_close(&v6);
    goto cleanup;
  }
  json_object *four = settings(m), *six = h6 ? settings(&v6) : NULL;
  bool valid4 = good(four) && strlen(jstr(four, "address"));
  bool valid6 = !h6 || (good(six) && strlen(jstr(six, "address6")));
  if (valid4 && valid6) {
    publish(iface, net, four, six);
    while (!modem_stopping) {
      for (unsigned t = 0; t < 150 && !modem_stopping; t++) {
        while (g_main_context_iteration(NULL, false)) {
        }
        g_usleep(100000);
      }
      if (modem_stopping)
        break;
      q = request(m, 1, 0x24, NULL);
      if (q)
        add32(q, 1, 0xff);
      r = run(m, q);
      json_object_put(r);
      if (!connected(m) || (h6 && !connected(&v6)))
        break;
    }
  }
  json_object_put(four);
  if (six)
    json_object_put(six);
  publish(iface, net, NULL, NULL);
  netifd_claimed = false;
  end(m, h4);
  end(&v6, h6);
  modem_close(&v6);
cleanup:
  if (netifd_claimed)
    publish(iface, CKB01_RMNET_IFNAME, NULL, NULL);
  if (rmnet_created) {
    const char *del_rmnet[] = {"ip", "link", "del", CKB01_RMNET_IFNAME, NULL};
    spawn_ip(del_rmnet, &ok);
  }
  {
    /* ndo_stop pairs with deferred prepare, also on WDS/NAS failures. */
    const char *down[] = {"ip", "link", "set", "dev", data, "down", "mtu", "1500",
                          NULL};
    spawn_ip(down, &ok);
  }
  g_free(data);
  return modem_stopping ? 0 : 1;
}
