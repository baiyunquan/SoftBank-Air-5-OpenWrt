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
static gint16 signal16(const guint8 *p) {
  return (gint16)((guint16)p[0] | (guint16)p[1] << 8);
}
static gboolean signal_valid(gint16 v) {
  return v != G_MININT16 && v != G_MAXINT16 && v != -255;
}
json_object *air_signal_decode(json_object *raw) {
  json_object *o = air_ok(), *tlvs = NULL;
  json_object_object_get_ex(raw, "tlvs", &tlvs);
  air_bool(o, "ok", air_int(raw, "ok") == 1);
  GByteArray *nr = air_unhex(air_str(tlvs, "17")),
             *rsrq = air_unhex(air_str(tlvs, "18")),
             *lte = air_unhex(air_str(tlvs, "14"));
  /* NAS may include NR TLVs filled with 0x8000 while LTE is active. Their
   * presence alone must not hide LTE metrics or select NR TX/RX queries. */
  if (air_int(raw, "ok") == 1 && nr && nr->len == 4 &&
      signal_valid(signal16(nr->data))) {
    air_text(o, "rat", "nr");
    air_num(o, "rsrp", signal16(nr->data));
    if (signal_valid(signal16(nr->data + 2)))
      json_object_object_add(o, "sinr", json_object_new_double(signal16(nr->data + 2) * .1));
    if (rsrq && rsrq->len == 2 && signal_valid(signal16(rsrq->data)))
      air_num(o, "rsrq", signal16(rsrq->data));
  } else if (air_int(raw, "ok") == 1 && lte && lte->len == 6 &&
             signal_valid(signal16(lte->data + 2))) {
    air_text(o, "rat", "lte");
    air_num(o, "rssi", (gint8)lte->data[0]);
    air_num(o, "rsrq", (gint8)lte->data[1]);
    air_num(o, "rsrp", signal16(lte->data + 2));
    if (signal_valid(signal16(lte->data + 4)))
      json_object_object_add(o, "sinr", json_object_new_double(signal16(lte->data + 4) * .1));
  }
  if (nr) g_byte_array_unref(nr);
  if (rsrq) g_byte_array_unref(rsrq);
  if (lte) g_byte_array_unref(lte);
  return o;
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

/* SCS evidence is scoped to the full observed identity, never a PCI/ARFCN alone. */
gboolean air_scs_matches(json_object *r,json_object *t,int64_t now) {
  int64_t age=now-air_int(r,"observed_at"),scs=air_int(r,"scs_khz");
  return age>=0&&age<=604800&&(scs==15||scs==30||scs==60||scs==120||scs==240)&&
    strlen(air_str(r,"plmn"))>=5&&strlen(air_str(r,"nci"))>0&&
    !strcmp(air_str(r,"plmn"),air_str(t,"plmn"))&&
    !strcmp(air_str(r,"nci"),air_str(t,"nci"))&&
    air_int(r,"pci")==air_int(t,"pci")&&air_int(r,"arfcn")==air_int(t,"arfcn")&&
    scs==air_int(t,"scs_khz")&&(!air_int(r,"band")||!air_int(t,"band")||air_int(r,"band")==air_int(t,"band"));
}
json_object *air_scs_proof(json_object *proof) {
  json_object *r=proof,*s=NULL,*b=NULL,*ack=NULL,*sys=NULL,*tlvs=NULL,*rawsys=NULL;
  json_object_object_get_ex(proof,"result",&r);if(!r)r=proof;
  json_object_object_get_ex(r,"serving",&s);json_object_object_get_ex(r,"readback",&b);
  json_object_object_get_ex(r,"response",&ack);
  json_object_object_get_ex(b,"tlvs",&tlvs);
  json_object_object_get_ex(s,"system_raw",&sys);json_object_object_get_ex(sys,"tlvs",&rawsys);
  GByteArray *id=air_unhex(air_str(tlvs,"11")),*sc=air_unhex(air_str(rawsys,"5d"));
  gboolean valid=air_int(r,"ok")&&air_int(r,"readback_matches")&&air_int(r,"serving_matches")&&
    air_int(s,"ok")&&air_int(s,"sa")&&air_int(ack,"ok")&&air_int(b,"ok")&&
    air_int(b,"config_type")==0&&id&&id->len==74&&sc&&sc->len==4;
  if(valid){
    unsigned n=u32(id->data+2);const unsigned values[]={15,30,60,120,240};valid=n<5&&u32(sc->data)==n&&
      air_int(s,"pci")== (id->data[0]|id->data[1]<<8)&&
      air_int(s,"arfcn")==u32(id->data+6)&&air_int(s,"scs_khz")== (n<5?values[n]:0);
    unsigned band=0,count=0;for(unsigned bit=0;bit<512;bit++)if(id->data[10+bit/8]&(1U<<(bit%8))){band=bit+1;count++;}valid=valid&&count==1;
    if(valid&&air_int(s,"band")&&air_int(s,"band")!=band)valid=FALSE;
  }
  valid=valid&&strlen(air_str(s,"plmn"))>=5&&strlen(air_str(s,"nci"))>0&&air_int(sys,"unix_time")>0;
  json_object *o=valid?air_ok():air_error("INVALID_SCS_PROOF","Need successful SET, exact NR readback and matching observed SCS/serving identity");
  if(valid){
    const char *keys[]={"plmn","nci"};for(unsigned i=0;i<2;i++)air_text(o,keys[i],air_str(s,keys[i]));
    for(unsigned bit=0;bit<512;bit++)if(id->data[10+bit/8]&(1U<<(bit%8)))air_num(o,"band",bit+1);
    air_num(o,"pci",air_int(s,"pci"));air_num(o,"arfcn",air_int(s,"arfcn"));air_num(o,"scs_khz",air_int(s,"scs_khz"));
    air_num(o,"observed_at",air_int(sys,"unix_time"));air_text(o,"source","verified-lock-and-serving");
    char *hash=g_compute_checksum_for_string(G_CHECKSUM_SHA256,json_object_to_json_string(proof),-1);air_text(o,"proof_sha256",hash);g_free(hash);
  }
  if(id)g_byte_array_unref(id);
  if(sc)g_byte_array_unref(sc);
  return o;
}
