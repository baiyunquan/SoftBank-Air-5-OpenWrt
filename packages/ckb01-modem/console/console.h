/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef AIR5_CONSOLE_H
#define AIR5_CONSOLE_H
#include <gio/gio.h>
#include <json-c/json.h>
#include <sqlite3.h>
#include <stdint.h>
typedef struct {
  sqlite3 *db;
} AirStore;
json_object *air_ok(void);
json_object *air_error(const char *, const char *);
const char *air_str(json_object *, const char *);
int64_t air_int(json_object *, const char *);
void air_text(json_object *, const char *, const char *);
void air_num(json_object *, const char *, int64_t);
void air_bool(json_object *, const char *, gboolean);
GByteArray *air_unhex(const char *);
char *air_hex(const void *, size_t);
json_object *air_sms_decode(const char *);
json_object *air_sms_encode(const char *, const char *, unsigned);
json_object *air_txrx_decode(const char *);
json_object *air_signal_decode(json_object *);
gboolean air_scs_matches(json_object *,json_object *,int64_t);
json_object *air_scs_proof(json_object *);
json_object *air_rf_decode(const char *, const char *);
json_object *air_wms_list_decode(const char *);
json_object *air_wms_raw_decode(const char *);
json_object *air_wms_event_decode(const char *);
json_object *air_iccid_decode(const char *);
char *air_wms_list_input(unsigned, int);
gboolean air_store_open(AirStore *, const char *);
json_object *air_store_backup(AirStore *, const char *);
void air_store_close(AirStore *);
json_object *air_store_ingest(AirStore *, const char *, const char *, int64_t,
                              const char *, gboolean);
json_object *air_store_list(AirStore *, const char *, const char *,
                            const char *, unsigned, unsigned);
json_object *air_store_conversations(AirStore *, const char *, const char *, unsigned, unsigned);
json_object *air_store_sources(AirStore *, const char *, int64_t);
json_object *air_store_mark(AirStore *, const char *, int64_t, gboolean);
json_object *air_store_delete(AirStore *, const char *, int64_t);
json_object *air_store_reserve(AirStore *, const char *, const char *,
                               const char *, const char *);
json_object *air_store_sent(AirStore *, const char *, int64_t, const char *,
                            unsigned, unsigned, const char *);
json_object *air_store_stats(AirStore *, const char *);
#endif
