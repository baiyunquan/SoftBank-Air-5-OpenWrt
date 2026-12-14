/* SPDX-License-Identifier: GPL-2.0-or-later
 * SQLite inbox design follows QModem's source/segment/logical-message split.
 * Modem control is deliberately absent here. ICCID, raw PDU and source index
 * are retained so deletion can re-check a reused modem index before writing.
 */
#include "console.h"
#include <string.h>
#include <sys/stat.h>
#include <time.h>
static gboolean sql(AirStore *s, const char *q) {
  return sqlite3_exec(s->db, q, NULL, NULL, NULL) == SQLITE_OK;
}
static sqlite3_stmt *prep(AirStore *s, const char *q) {
  sqlite3_stmt *p = NULL;
  sqlite3_prepare_v2(s->db, q, -1, &p, NULL);
  return p;
}
static void bind(sqlite3_stmt *p, int i, const char *v) {
  sqlite3_bind_text(p, i, v ? v : "", -1, SQLITE_TRANSIENT);
}
static json_object *err(AirStore *s) {
  return air_error("DATABASE", sqlite3_errmsg(s->db));
}
static const char *col(sqlite3_stmt *p, int n) {
  const char *v = (const char *)sqlite3_column_text(p, n);
  return v ? v : "";
}
gboolean air_store_open(AirStore *s, const char *path) {
  if (sqlite3_open_v2(path, &s->db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE,
                      NULL) != SQLITE_OK)
    return FALSE;
  chmod(path, 0600);
  sqlite3_busy_timeout(s->db, 3000);
  return sql(
      s,
      "PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;PRAGMA foreign_keys=ON;"
      "CREATE TABLE IF NOT EXISTS messages("
      "id INTEGER PRIMARY KEY,iccid TEXT NOT NULL,contact TEXT NOT "
      "NULL,direction TEXT NOT NULL DEFAULT 'received',"
      "text TEXT NOT NULL DEFAULT '',ts INTEGER NOT NULL,is_read INTEGER NOT "
      "NULL DEFAULT 0,deleted INTEGER NOT NULL DEFAULT 0,"
      "complete INTEGER NOT NULL DEFAULT 1,parts INTEGER NOT NULL DEFAULT "
      "1,reference INTEGER NOT NULL DEFAULT 0,"
      "dcs INTEGER NOT NULL DEFAULT 0,state TEXT NOT NULL DEFAULT "
      "'received',sent_parts INTEGER NOT NULL DEFAULT 0,"
      "error TEXT NOT NULL DEFAULT '',request_id "
      "TEXT,UNIQUE(iccid,request_id));"
      "CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY,iccid TEXT "
      "NOT NULL,storage TEXT NOT NULL,"
      "source_index INTEGER NOT NULL,pdu TEXT NOT NULL,message_id INTEGER NOT "
      "NULL REFERENCES messages(id),"
      "part INTEGER NOT NULL,part_text TEXT NOT NULL,removed INTEGER NOT NULL "
      "DEFAULT 0,"
      "UNIQUE(iccid,storage,source_index,pdu));"
      "CREATE INDEX IF NOT EXISTS source_pdu ON sources(iccid,pdu);"
      "CREATE INDEX IF NOT EXISTS message_order ON messages(iccid,deleted,ts "
      "DESC,id DESC);"
      "CREATE INDEX IF NOT EXISTS group_lookup ON "
      "messages(iccid,contact,reference,parts,dcs,complete,ts);"
      "PRAGMA user_version=1;");
}
json_object *air_store_backup(AirStore *s, const char *path) {
  sqlite3 *dest=NULL;
  if(sqlite3_open_v2(path,&dest,SQLITE_OPEN_READWRITE|SQLITE_OPEN_CREATE,NULL)!=SQLITE_OK){if(dest)sqlite3_close(dest);return air_error("DATABASE","Cannot open backup");}
  chmod(path,0600);sqlite3_backup *copy=sqlite3_backup_init(dest,"main",s->db,"main");
  int rc=copy?sqlite3_backup_step(copy,-1):SQLITE_ERROR;
  if(copy)sqlite3_backup_finish(copy);
  sqlite3_close(dest);
  return rc==SQLITE_DONE?air_ok():air_error("DATABASE","Consistent SQLite backup failed");
}
void air_store_close(AirStore *s) {
  if (s->db) {
    sqlite3_close(s->db);
    s->db = NULL;
  }
}
json_object *air_store_ingest(AirStore *s, const char *iccid,
                              const char *storage, int64_t idx, const char *hex,
                              gboolean unread) {
  if (!iccid || !*iccid || strlen(iccid) > 64 || !storage ||
      strlen(storage) > 8 || idx < 0)
    return air_error("INVALID_SMS", "Invalid SIM or source");
  GByteArray *bytes = air_unhex(hex);
  if (!bytes || !bytes->len || bytes->len > 256) {
    if (bytes)
      g_byte_array_unref(bytes);
    return air_error("INVALID_PDU", "Invalid raw SMS");
  }
  char *pdu = air_hex(bytes->data, bytes->len);
  g_byte_array_unref(bytes);
  json_object *m = air_sms_decode(pdu);
  gboolean decoded = air_int(m, "ok") != 0;
  const char *sender = decoded ? air_str(m, "sender") : "未知来源";
  const char *text = decoded ? air_str(m, "text") : "[原始短信未解码]";
  int64_t ts = decoded ? air_int(m, "timestamp") : time(NULL), id = 0;
  unsigned total = decoded ? air_int(m, "parts") : 1,
           part = decoded ? air_int(m, "part") : 1;
  if (!sql(s, "BEGIN IMMEDIATE"))
    goto fail;
  sqlite3_stmt *p =
      prep(s, "SELECT message_id FROM sources WHERE iccid=? AND pdu=? LIMIT 1");
  bind(p, 1, iccid);
  bind(p, 2, pdu);
  if (sqlite3_step(p) == SQLITE_ROW)
    id = sqlite3_column_int64(p, 0);
  sqlite3_finalize(p);
  if (!id && total > 1) {
    p = prep(s, "SELECT id FROM messages WHERE iccid=? AND contact=? AND "
                "reference=? AND parts=? AND dcs=? AND direction='received' "
                "AND complete=0 AND abs(ts-?)<=3600 ORDER BY id DESC LIMIT 1");
    bind(p, 1, iccid);
    bind(p, 2, sender);
    sqlite3_bind_int(p, 3, air_int(m, "reference"));
    sqlite3_bind_int(p, 4, total);
    sqlite3_bind_int(p, 5, air_int(m, "dcs"));
    sqlite3_bind_int64(p, 6, ts);
    if (sqlite3_step(p) == SQLITE_ROW)
      id = sqlite3_column_int64(p, 0);
    sqlite3_finalize(p);
  }
  if (!id) {
    p = prep(s, "INSERT INTO "
                "messages(iccid,contact,text,ts,is_read,complete,parts,"
                "reference,dcs,state,error) VALUES(?,?,?,?,?,?,?,?,?,?,?)");
    bind(p, 1, iccid);
    bind(p, 2, sender);
    bind(p, 3, text);
    sqlite3_bind_int64(p, 4, ts);
    sqlite3_bind_int(p, 5, !unread);
    sqlite3_bind_int(p, 6, total == 1);
    sqlite3_bind_int(p, 7, total);
    sqlite3_bind_int(p, 8, air_int(m, "reference"));
    sqlite3_bind_int(p, 9, air_int(m, "dcs"));
    bind(p, 10, decoded ? "received" : "decode_error");
    bind(p, 11, decoded ? "" : air_str(m, "error"));
    int rc = sqlite3_step(p);
    sqlite3_finalize(p);
    if (rc != SQLITE_DONE)
      goto rollback;
    id = sqlite3_last_insert_rowid(s->db);
  }
  p = prep(s, "INSERT OR IGNORE INTO "
              "sources(iccid,storage,source_index,pdu,message_id,part,part_"
              "text) VALUES(?,?,?,?,?,?,?)");
  bind(p, 1, iccid);
  bind(p, 2, storage);
  sqlite3_bind_int64(p, 3, idx);
  bind(p, 4, pdu);
  sqlite3_bind_int64(p, 5, id);
  sqlite3_bind_int(p, 6, part);
  bind(p, 7, text);
  int rc = sqlite3_step(p);
  sqlite3_finalize(p);
  if (rc != SQLITE_DONE)
    goto rollback;
  if (total > 1) {
    p = prep(s, "SELECT part,part_text FROM sources WHERE message_id=? GROUP "
                "BY part ORDER BY part");
    sqlite3_bind_int64(p, 1, id);
    GString *joined = g_string_new(NULL);
    unsigned count = 0, next = 1;
    while (sqlite3_step(p) == SQLITE_ROW) {
      unsigned n = sqlite3_column_int(p, 0);
      while (next < n) {
        g_string_append_printf(joined, "[缺少分片 %u]", next);
        next++;
      }
      g_string_append(joined, col(p, 1));
      next = n + 1;
      count++;
    }
    sqlite3_finalize(p);
    while (next <= total) {
      g_string_append_printf(joined, "[缺少分片 %u]", next);
      next++;
    }
    p = prep(s, "UPDATE messages SET text=?,complete=? WHERE id=?");
    bind(p, 1, joined->str);
    sqlite3_bind_int(p, 2, count == total);
    sqlite3_bind_int64(p, 3, id);
    rc = sqlite3_step(p);
    sqlite3_finalize(p);
    g_string_free(joined, TRUE);
    if (rc != SQLITE_DONE)
      goto rollback;
  }
  if (!sql(s, "COMMIT"))
    goto rollback;
  json_object_put(m);
  g_free(pdu);
  json_object *o = air_ok();
  air_num(o, "id", id);
  air_bool(o, "decoded", decoded);
  return o;
rollback:
  sql(s, "ROLLBACK");
fail:
  json_object_put(m);
  g_free(pdu);
  return err(s);
}
json_object *air_store_list(AirStore *s, const char *iccid, const char *search,
                            const char *contact, unsigned offset,
                            unsigned limit) {
  if (!limit || limit > 200)
    limit = 50;
  const char *where =
      " WHERE iccid=? AND deleted=0 AND (?='' OR instr(text,?)>0 OR "
      "instr(contact,?)>0) AND (?='' OR contact=?) ";
  char *query = g_strconcat("SELECT count(*) FROM messages", where, NULL);
  sqlite3_stmt *p = prep(s, query);
  g_free(query);
  bind(p, 1, iccid);
  bind(p, 2, search);
  bind(p, 3, search);
  bind(p, 4, search);
  bind(p, 5, contact);
  bind(p, 6, contact);
  json_object *o = air_ok(), *a = json_object_new_array();
  if (sqlite3_step(p) != SQLITE_ROW) {
    sqlite3_finalize(p);
    json_object_put(o);
    json_object_put(a);
    return err(s);
  }
  air_num(o, "total", sqlite3_column_int64(p, 0));
  sqlite3_finalize(p);
  query =
      g_strconcat("SELECT "
                  "id,iccid,contact,direction,text,ts,is_read,complete,parts,"
                  "state,sent_parts,error FROM messages",
                  where, " ORDER BY ts DESC,id DESC LIMIT ? OFFSET ?", NULL);
  p = prep(s, query);
  g_free(query);
  bind(p, 1, iccid);
  bind(p, 2, search);
  bind(p, 3, search);
  bind(p, 4, search);
  bind(p, 5, contact);
  bind(p, 6, contact);
  sqlite3_bind_int(p, 7, limit);
  sqlite3_bind_int64(p, 8, offset);
  int rc;
  while ((rc = sqlite3_step(p)) == SQLITE_ROW) {
    json_object *m = json_object_new_object();
    air_num(m, "id", sqlite3_column_int64(p, 0));
    const char *keys[] = {"iccid", "contact", "direction", "text"};
    for (int i = 1; i <= 4; i++)
      air_text(m, keys[i - 1], col(p, i));
    air_num(m, "timestamp", sqlite3_column_int64(p, 5));
    air_bool(m, "is_read", sqlite3_column_int(p, 6));
    air_bool(m, "complete", sqlite3_column_int(p, 7));
    air_num(m, "parts", sqlite3_column_int(p, 8));
    air_text(m, "state", col(p, 9));
    air_num(m, "sent_parts", sqlite3_column_int(p, 10));
    air_text(m, "error", col(p, 11));
    json_object_array_add(a, m);
  }
  sqlite3_finalize(p);
  if (rc != SQLITE_DONE) {
    json_object_put(o);
    json_object_put(a);
    return err(s);
  }
  json_object_object_add(o, "messages", a);
  air_num(o, "offset", offset);
  air_num(o, "limit", limit);
  return o;
}
json_object *air_store_conversations(AirStore *s, const char *iccid,
    const char *search, unsigned offset, unsigned limit) {
  limit = !limit ? 50 : MIN(limit, 200);
  const char *where = " FROM messages WHERE iccid=? AND deleted=0 AND "
      "(?='' OR instr(text,?)>0 OR instr(contact,?)>0) GROUP BY contact ";
  char *q = g_strconcat("SELECT count(*) FROM (SELECT contact", where, ")", NULL);
  sqlite3_stmt *p = prep(s, q); g_free(q);
  bind(p,1,iccid); bind(p,2,search); bind(p,3,search); bind(p,4,search);
  json_object *o=air_ok(), *a=json_object_new_array();
  int rc=sqlite3_step(p);
  if(rc != SQLITE_ROW) {sqlite3_finalize(p);json_object_put(o);json_object_put(a);return err(s);}
  air_num(o,"total",sqlite3_column_int64(p,0));sqlite3_finalize(p);
  q=g_strconcat("SELECT contact,count(*),sum(direction='received' AND is_read=0),max(ts)",where,
                "ORDER BY max(ts) DESC,contact LIMIT ? OFFSET ?",NULL);
  p=prep(s,q);g_free(q);
  bind(p,1,iccid);bind(p,2,search);bind(p,3,search);bind(p,4,search);
  sqlite3_bind_int(p,5,limit);sqlite3_bind_int64(p,6,offset);
  while((rc=sqlite3_step(p))==SQLITE_ROW) {
    json_object *c=air_ok();air_text(c,"contact",col(p,0));
    air_num(c,"count",sqlite3_column_int64(p,1));air_num(c,"unread",sqlite3_column_int64(p,2));
    air_num(c,"timestamp",sqlite3_column_int64(p,3));json_object_array_add(a,c);
  }
  sqlite3_finalize(p);
  if(rc!=SQLITE_DONE){json_object_put(a);json_object_put(o);return err(s);}
  json_object_object_add(o,"conversations",a);air_num(o,"offset",offset);air_num(o,"limit",limit);return o;
}
json_object *air_store_sources(AirStore *s, const char *iccid, int64_t id) {
  sqlite3_stmt *p =
      prep(s, "SELECT storage,source_index,pdu,removed FROM sources WHERE "
              "iccid=? AND message_id=? ORDER BY id");
  bind(p, 1, iccid);
  sqlite3_bind_int64(p, 2, id);
  json_object *o = air_ok(), *a = json_object_new_array();
  while (sqlite3_step(p) == SQLITE_ROW) {
    json_object *v = json_object_new_object();
    air_text(v, "storage", col(p, 0));
    air_num(v, "index", sqlite3_column_int64(p, 1));
    air_text(v, "pdu", col(p, 2));
    air_bool(v, "removed", sqlite3_column_int(p, 3));
    json_object_array_add(a, v);
  }
  sqlite3_finalize(p);
  json_object_object_add(o, "sources", a);
  return o;
}
json_object *air_store_mark(AirStore *s, const char *iccid, int64_t id,
                            gboolean read) {
  sqlite3_stmt *p = prep(
      s, "UPDATE messages SET is_read=? WHERE iccid=? AND id=? AND deleted=0");
  sqlite3_bind_int(p, 1, read);
  bind(p, 2, iccid);
  sqlite3_bind_int64(p, 3, id);
  int rc = sqlite3_step(p);
  sqlite3_finalize(p);
  return rc == SQLITE_DONE ? air_ok() : err(s);
}
json_object *air_store_delete(AirStore *s, const char *iccid, int64_t id) {
  sqlite3_stmt *p =
      prep(s, "UPDATE messages SET deleted=1 WHERE iccid=? AND id=?");
  bind(p, 1, iccid);
  sqlite3_bind_int64(p, 2, id);
  int rc = sqlite3_step(p);
  sqlite3_finalize(p);
  return rc == SQLITE_DONE ? air_ok() : err(s);
}
json_object *air_store_reserve(AirStore *s, const char *iccid,
                               const char *request, const char *to,
                               const char *text) {
  if (!iccid || !*iccid || !request || !*request || strlen(request) > 128)
    return air_error("INVALID_SMS", "SIM and request ID required");
  json_object *encoded = air_sms_encode(to, text, 0);
  gboolean valid = air_int(encoded, "ok");
  unsigned parts = air_int(encoded, "parts");
  if (!valid)
    return encoded;
  json_object_put(encoded);
  sqlite3_stmt *p = prep(s, "SELECT id,contact,text,state FROM messages WHERE "
                            "iccid=? AND request_id=?");
  bind(p, 1, iccid);
  bind(p, 2, request);
  if (sqlite3_step(p) == SQLITE_ROW) {
    gboolean same = !strcmp(col(p, 1), to) && !strcmp(col(p, 2), text);
    json_object *o =
        same ? air_ok()
             : air_error("REQUEST_CONFLICT",
                         "Request ID already used for different SMS");
    air_num(o, "id", sqlite3_column_int64(p, 0));
    air_bool(o, "new", FALSE);
    air_text(o, "state", col(p, 3));
    sqlite3_finalize(p);
    return o;
  }
  sqlite3_finalize(p);
  p = prep(s, "INSERT INTO "
              "messages(iccid,contact,direction,text,ts,is_read,parts,state,"
              "request_id) VALUES(?,?,'sent',?,?,1,?,'queued',?)");
  bind(p, 1, iccid);
  bind(p, 2, to);
  bind(p, 3, text);
  sqlite3_bind_int64(p, 4, time(NULL));
  sqlite3_bind_int(p, 5, parts);
  bind(p, 6, request);
  int rc = sqlite3_step(p);
  sqlite3_finalize(p);
  if (rc != SQLITE_DONE)
    return err(s);
  json_object *o = air_ok();
  air_num(o, "id", sqlite3_last_insert_rowid(s->db));
  air_bool(o, "new", TRUE);
  air_text(o, "state", "queued");
  return o;
}
json_object *air_store_sent(AirStore *s, const char *iccid, int64_t id,
                            const char *state, unsigned sent, unsigned parts,
                            const char *error) {
  sqlite3_stmt *p =
      prep(s, "UPDATE messages SET state=?,sent_parts=?,parts=?,error=? WHERE "
              "iccid=? AND id=? AND direction='sent'");
  bind(p, 1, state);
  sqlite3_bind_int(p, 2, sent);
  sqlite3_bind_int(p, 3, parts);
  bind(p, 4, error);
  bind(p, 5, iccid);
  sqlite3_bind_int64(p, 6, id);
  int rc = sqlite3_step(p);
  sqlite3_finalize(p);
  return rc == SQLITE_DONE ? air_ok() : err(s);
}
json_object *air_store_stats(AirStore *s, const char *iccid) {
  sqlite3_stmt *p =
      prep(s, "SELECT iccid,count(*),sum(CASE WHEN is_read=0 AND "
              "direction='received' THEN 1 ELSE 0 END) FROM messages WHERE "
              "deleted=0 AND (?='' OR iccid=?) GROUP BY iccid");
  bind(p, 1, iccid);
  bind(p, 2, iccid);
  json_object *o = air_ok(), *a = json_object_new_array();
  while (sqlite3_step(p) == SQLITE_ROW) {
    json_object *v = json_object_new_object();
    air_text(v, "iccid", col(p, 0));
    air_num(v, "total", sqlite3_column_int64(p, 1));
    air_num(v, "unread", sqlite3_column_int64(p, 2));
    json_object_array_add(a, v);
  }
  sqlite3_finalize(p);
  json_object_object_add(o, "sims", a);
  return o;
}
