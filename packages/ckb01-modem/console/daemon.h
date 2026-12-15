/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef AIR5_DAEMON_H
#define AIR5_DAEMON_H
#include "console.h"
#include <libqmi-glib.h>
#include <libubus.h>
typedef struct AirService AirService;
typedef struct AirJob {
  AirService *service;
  char *id;
  json_object *state;
  GSubprocess *process;
  guint watch;
  guint kill_timer;
  gint64 started;
  gboolean cancelled;
} AirJob;
struct AirService {
  GMainLoop *loop;
  struct ubus_context *bus;
  guint bus_watch;
  gboolean bus_lost;
  AirStore store;
  char *db_path, *ubus_path, *state_dir, *cli_path;
  char iccid[80];
  gboolean stopping, opening, control_ready, wms_busy, sync_pending, cell_poll, radio_poll;
  guint qpending, allocation, cycle, transport_errors, sim_generation;
  gint64 sim_observed;
  gboolean volatile_history;
  guint16 tid;
  QmiDevice *device;
  QmiClient *clients[4]; /* NAS, DMS, WMS, UIM */
  GCancellable *cancel;
  json_object *cache, *radio, *cell, *sms_status, *scs_records, *scs_candidate;
  guint scs_streak;
  GHashTable *jobs;
  AirJob *cell_job, *sms_job, *radio_job;
};
typedef void (*AirQmiDone)(AirService *, json_object *, gpointer);
GByteArray *air_field(json_object *, const char *);
QmiMessage *air_request(AirService *, guint8, guint16);
void air_qcall(AirService *, QmiMessage *, unsigned, AirQmiDone, gpointer);
void air_qmi_tick(AirService *);
void air_qmi_shutdown(AirService *);
void air_sms_sync(AirService *, AirJob *);
void air_sms_send(AirService *, AirJob *, const char *, const char *, int64_t);
void air_sms_remove(AirService *, AirJob *, const char *, int64_t);
AirJob *air_job_new(AirService *, const char *);
void air_job_phase(AirJob *, const char *);
void air_job_finish(AirJob *, json_object *);
void air_publish(AirService *, const char *, json_object *);
gboolean air_job_running(AirJob *);
#endif
