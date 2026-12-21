/* Real native codec/store entrypoints used by the host integration tests. */
#include "console.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char **argv) {
  json_object *o = NULL;
  if (argc == 3 && !strcmp(argv[1], "decode"))
    o = air_sms_decode(argv[2]);
  else if (argc == 5 && !strcmp(argv[1], "encode"))
    o = air_sms_encode(argv[2], argv[3], atoi(argv[4]));
  else if (argc == 3 && !strcmp(argv[1], "txrx"))
    o = air_txrx_decode(argv[2]);
  else if (argc == 3 && !strcmp(argv[1], "signal")) {
    json_object *raw=json_tokener_parse(argv[2]);o=air_signal_decode(raw);json_object_put(raw);
  }
  else if (argc == 3 && !strcmp(argv[1], "wms-list"))
    o = air_wms_list_decode(argv[2]);
  else if (argc == 3 && !strcmp(argv[1], "wms-raw"))
    o = air_wms_raw_decode(argv[2]);
  else if (argc == 3 && !strcmp(argv[1], "wms-event"))
    o = air_wms_event_decode(argv[2]);
  else if (argc == 3 && !strcmp(argv[1], "scs-proof")) {
    json_object *p=json_tokener_parse(argv[2]);o=air_scs_proof(p);json_object_put(p);
  }
  else if (argc == 5 && !strcmp(argv[1], "scs-match")) {
    json_object *p=json_tokener_parse(argv[2]),*q=json_tokener_parse(argv[3]);o=air_ok();air_bool(o,"ok",air_scs_matches(p,q,atoll(argv[4])));json_object_put(p);json_object_put(q);
  }
  else if (argc == 4 && !strcmp(argv[1], "rf"))
    o = air_rf_decode(argv[2],argv[3]);
  else if (argc == 3 && !strcmp(argv[1], "iccid"))
    o = air_iccid_decode(argv[2]);
  else if (argc == 4 && !strcmp(argv[1], "wms-list-input")) {
    char *h=air_wms_list_input(atoi(argv[2]),atoi(argv[3]));
    o=air_ok();air_text(o,"tlvs",h);g_free(h);
  }
  else if (argc >= 4 && !strcmp(argv[1], "store")) {
    AirStore st = {0};
    if (!air_store_open(&st, argv[2]))
      return 2;
    const char *c = argv[3];
    if (!strcmp(c, "backup") && argc == 5)
      o = air_store_backup(&st, argv[4]);
    else if (!strcmp(c, "ingest") && argc == 10)
      o = air_store_ingest(&st, argv[4], argv[5], atoll(argv[6]), argv[7],
                           atoi(argv[8]));
    else if (!strcmp(c, "ingest") && argc == 9)
      o = air_store_ingest(&st, argv[4], argv[5], atoll(argv[6]), argv[7],
                           atoi(argv[8]));
    else if (!strcmp(c, "list") && argc == 7)
      o = air_store_list(&st, argv[4], argv[5], argv[6], 0, 100);
    else if (!strcmp(c, "conversations") && argc == 6)
      o = air_store_conversations(&st, argv[4], argv[5], 0, 50);
    else if (!strcmp(c, "sources") && argc == 6)
      o = air_store_sources(&st, argv[4], atoll(argv[5]));
    else if (!strcmp(c, "mark") && argc == 7)
      o = air_store_mark(&st, argv[4], atoll(argv[5]), atoi(argv[6]));
    else if (!strcmp(c, "delete") && argc == 6)
      o = air_store_delete(&st, argv[4], atoll(argv[5]));
    else if (!strcmp(c, "reserve") && argc == 8)
      o = air_store_reserve(&st, argv[4], argv[5], argv[6], argv[7]);
    else if (!strcmp(c, "sent") && argc == 10)
      o = air_store_sent(&st, argv[4], atoll(argv[5]), argv[6], atoi(argv[7]),
                         atoi(argv[8]), argv[9]);
    air_store_close(&st);
  }
  if (!o)
    return 3;
  puts(json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN));
  json_object_put(o);
  return 0;
}
