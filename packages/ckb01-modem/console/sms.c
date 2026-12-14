/* SPDX-License-Identifier: GPL-2.0-or-later
 * Bounded SMS-DELIVER parser: follows wwand sms_pdu.uc's GSM7/UDH/SCTS
 * model. Submit encoding reuses the attributed QModem C codec.
 */
#include "console.h"
#include "vendor/qmodem-sms/pdu.h"
#include <string.h>
#include <time.h>
json_object *air_ok(void) {
  json_object *o = json_object_new_object();
  air_bool(o, "ok", TRUE);
  return o;
}
void air_text(json_object *o, const char *k, const char *v) {
  json_object_object_add(o, k, json_object_new_string(v ? v : ""));
}
void air_num(json_object *o, const char *k, int64_t n) {
  json_object_object_add(o, k, json_object_new_int64(n));
}
void air_bool(json_object *o, const char *k, gboolean b) {
  json_object_object_add(o, k, json_object_new_boolean(b));
}
const char *air_str(json_object *o, const char *k) {
  json_object *v = NULL;
  return o && json_object_object_get_ex(o, k, &v) && v
             ? json_object_get_string(v)
             : "";
}
int64_t air_int(json_object *o, const char *k) {
  json_object *v = NULL;
  return o && json_object_object_get_ex(o, k, &v) ? json_object_get_int64(v)
                                                  : 0;
}
json_object *air_error(const char *code, const char *msg) {
  json_object *o = json_object_new_object();
  air_bool(o, "ok", FALSE);
  air_text(o, "code", code);
  air_text(o, "error", msg);
  return o;
}
GByteArray *air_unhex(const char *s) {
  if (!s || strlen(s) % 2 || strlen(s) > 131072)
    return NULL;
  GByteArray *b = g_byte_array_sized_new(strlen(s) / 2);
  for (size_t i = 0; s[i]; i += 2) {
    int h = g_ascii_xdigit_value(s[i]), l = g_ascii_xdigit_value(s[i + 1]);
    if (h < 0 || l < 0) {
      g_byte_array_unref(b);
      return NULL;
    }
    guint8 c = (h << 4) | l;
    g_byte_array_append(b, &c, 1);
  }
  return b;
}
char *air_hex(const void *p, size_t n) {
  const guint8 *b = p;
  char *s = g_malloc(n * 2 + 1);
  for (size_t i = 0; i < n; i++)
    g_snprintf(s + i * 2, 3, "%02x", b[i]);
  s[n * 2] = 0;
  return s;
}
static gunichar ext(unsigned c) {
  switch (c) {
  case 10:
    return '\f';
  case 20:
    return '^';
  case 40:
    return '{';
  case 41:
    return '}';
  case 47:
    return '\\';
  case 60:
    return '[';
  case 61:
    return '~';
  case 62:
    return ']';
  case 64:
    return '|';
  case 101:
    return 0x20ac;
  default:
    return 0xfffd;
  }
}
static char *gsm_text(const guint8 *p, size_t bytes, unsigned start,
                      unsigned count) {
  static const char *alphabet =
      "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\033ÆæßÉ "
      "!\"#¤%&'()*+,-./"
      "0123456789:;<=>?"
      "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà";
  if ((uint64_t)(start + count) * 7 > bytes * 8)
    return NULL;
  GString *s = g_string_new(NULL);
  gboolean escape = FALSE;
  for (unsigned i = start; i < start + count; i++) {
    unsigned bit = i * 7, j = bit / 8, shift = bit % 8, v = p[j] >> shift;
    if (shift > 1 && j + 1 < bytes)
      v |= (unsigned)p[j + 1] << (8 - shift);
    v &= 127;
    if (escape) {
      g_string_append_unichar(s, ext(v));
      escape = FALSE;
    } else if (v == 27)
      escape = TRUE;
    else
      g_string_append_unichar(
          s, g_utf8_get_char(g_utf8_offset_to_pointer(alphabet, v)));
  }
  if (escape)
    g_string_append_unichar(s, 0xfffd);
  return g_string_free(s, FALSE);
}
static int decimal(guint8 b) {
  return (b & 15) > 9 || (b >> 4) > 9 ? -1 : (b & 15) * 10 + (b >> 4);
}
json_object *air_sms_decode(const char *hex) {
  GByteArray *b = air_unhex(hex);
  json_object *o = NULL;
  char *sender = NULL, *text = NULL;
  if (!b || b->len < 3 || b->len > 256)
    goto bad;
  const guint8 *p = b->data;
  size_t i = 1 + p[0];
  if (i + 3 > b->len || (p[i] & 3) != 0)
    goto bad;
  gboolean udhi = (p[i] & 64) != 0;
  unsigned digits = p[i + 1], toa = p[i + 2], alen = (digits + 1) / 2;
  i += 3;
  if (digits > 40 || i + alen + 10 > b->len)
    goto bad;
  if (((toa >> 4) & 7) == 5)
    sender = gsm_text(p + i, alen, 0, digits * 4 / 7);
  else {
    GString *s = g_string_new((toa & 0x70) == 0x10 ? "+" : "");
    static const char numbers[] = "0123456789*#abc";
    for (unsigned j = 0; j < digits; j++) {
      unsigned d = (p[i + j / 2] >> ((j % 2) * 4)) & 15;
      if (d >= 15) {
        g_string_free(s, TRUE);
        goto bad;
      }
      g_string_append_c(s, numbers[d]);
    }
    sender = g_string_free(s, FALSE);
  }
  if (!sender)
    goto bad;
  i += alen;
  unsigned dcs = p[i + 1];
  const guint8 *t = p + i + 2;
  int yy = decimal(t[0]), mo = decimal(t[1]), dd = decimal(t[2]),
      hh = decimal(t[3]), mm = decimal(t[4]), ss = decimal(t[5]);
  int tz = decimal(t[6] & ~8);
  if (yy < 0 || mo < 1 || mo > 12 || dd < 1 || dd > 31 || hh < 0 || hh > 23 ||
      mm < 0 || mm > 59 || ss < 0 || ss > 59 || tz < 0 || tz > 96)
    goto bad;
  GDateTime *date = g_date_time_new_utc(2000 + yy, mo, dd, hh, mm, ss);
  if (!date)
    goto bad;
  int offset = tz * 15 * ((t[6] & 8) ? -1 : 1);
  int64_t timestamp = g_date_time_to_unix(date) - offset * 60;
  g_date_time_unref(date);
  i += 9;
  unsigned udl = p[i++], encoding = 0;
  if ((dcs & 0xc0) == 0) {
    if (dcs & 0x20)
      goto bad;
    encoding = (dcs >> 2) & 3;
  } else if ((dcs & 0xf0) == 0xe0)
    encoding = 2;
  else if ((dcs & 0xf0) == 0xf0)
    encoding = (dcs & 4) ? 1 : 0;
  unsigned bytes = encoding == 0 ? (udl * 7 + 7) / 8 : udl;
  if (i + bytes != b->len)
    goto bad;
  unsigned header = 0, ref = 0, total = 1, part = 1;
  if (udhi) {
    if (!bytes || (header = p[i] + 1) > bytes)
      goto bad;
    for (unsigned k = 1; k < header;) {
      if (k + 2 > header)
        goto bad;
      unsigned type = p[i + k++], len = p[i + k++];
      if (k + len > header)
        goto bad;
      if (type == 0 && len == 3) {
        ref = p[i + k];
        total = p[i + k + 1];
        part = p[i + k + 2];
      }
      if (type == 8 && len == 4) {
        ref = (p[i + k] << 8) | p[i + k + 1];
        total = p[i + k + 2];
        part = p[i + k + 3];
      }
      k += len;
    }
    if (!total || !part || part > total || total > 255)
      goto bad;
  }
  if (encoding == 0) {
    unsigned skip = (header * 8 + 6) / 7;
    if (skip > udl)
      goto bad;
    text = gsm_text(p + i, bytes, skip, udl - skip);
  } else if (encoding == 2) {
    if ((bytes - header) % 2)
      goto bad;
    text = g_convert((const char *)p + i + header, bytes - header, "UTF-8",
                     "UTF-16BE", NULL, NULL, NULL);
  } else if (encoding == 1) {
    text = air_hex(p + i + header, bytes - header);
  }
  if (!text)
    goto bad;
  o = air_ok();
  air_text(o, "sender", sender);
  air_text(o, "text", text);
  air_num(o, "timestamp", timestamp);
  air_num(o, "timezone_minutes", offset);
  date = g_date_time_new_from_unix_utc(timestamp);
  char *iso = g_date_time_format(date, "%Y-%m-%dT%H:%M:%SZ");
  air_text(o, "time_iso", iso);
  g_free(iso);
  g_date_time_unref(date);
  air_num(o, "reference", ref);
  air_num(o, "parts", total);
  air_num(o, "part", part);
  air_num(o, "dcs", dcs);
  air_text(o, "encoding",
           encoding == 0   ? "gsm7"
           : encoding == 2 ? "utf16"
                           : "binary");
bad:
  if (b)
    g_byte_array_unref(b);
  g_free(sender);
  g_free(text);
  return o ? o
           : air_error("INVALID_PDU",
                       "Malformed, truncated or unsupported SMS-DELIVER PDU");
}
static json_object *gsm_submit(const char *phone, const char *text,
                               unsigned ref) {
  const char *alphabet =
      "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\033ÆæßÉ "
      "!\"#¤%&'()*+,-./"
      "0123456789:;<=>?"
      "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà";
  char number[22];
  if (sms_normalize_number(phone, number, sizeof(number)))
    return NULL;
  GByteArray *sept = g_byte_array_new();
  for (const char *p = text; *p; p = g_utf8_next_char(p)) {
    gunichar ch = g_utf8_get_char(p);
    int code = -1;
    for (unsigned i = 0; i < 128; i++)
      if (i != 27 &&
          g_utf8_get_char(g_utf8_offset_to_pointer(alphabet, i)) == ch) {
        code = i;
        break;
      }
    if (code >= 0) {
      guint8 c = code;
      g_byte_array_append(sept, &c, 1);
      continue;
    }
    for (unsigned i = 0; i < 128; i++)
      if (ext(i) == ch && ch != 0xfffd) {
        code = i;
        break;
      }
    if (code < 0) {
      g_byte_array_unref(sept);
      return NULL;
    }
    guint8 c[2] = {27, code};
    g_byte_array_append(sept, c, 2);
  }
  if (sept->len > 16 * 153) {
    g_byte_array_unref(sept);
    return NULL;
  }
  unsigned total = 0, pos = 0, limit = sept->len > 160 ? 153 : 160;
  while (pos < sept->len) {
    unsigned n = MIN(limit, sept->len - pos);
    if (pos + n < sept->len && sept->data[pos + n - 1] == 27)
      n--;
    pos += n;
    total++;
  }
  if (total > 16) {
    g_byte_array_unref(sept);
    return NULL;
  }
  json_object *o = air_ok(), *a = json_object_new_array();
  pos = 0;
  for (unsigned part = 1; part <= total; part++) {
    guint8 raw[256] = {0};
    unsigned k = 0, n = MIN(limit, sept->len - pos);
    if (pos + n < sept->len && sept->data[pos + n - 1] == 27)
      n--;
    raw[k++] = 0;
    raw[k++] = total > 1 ? 0x51 : 0x11;
    raw[k++] = 0;
    const char *digits = number + (number[0] == '+');
    unsigned length = strlen(digits);
    raw[k++] = length;
    raw[k++] = number[0] == '+' ? 0x91 : 0x81;
    for (unsigned i = 0; i < length; i += 2)
      raw[k++] = (digits[i] - '0') |
                 ((i + 1 < length ? digits[i + 1] - '0' : 15) << 4);
    raw[k++] = 0;
    raw[k++] = 0;
    raw[k++] = 0xb0;
    unsigned skip = total > 1 ? 7 : 0;
    raw[k++] = n + skip;
    if (total > 1) {
      raw[k] = 5;
      raw[k + 1] = 0;
      raw[k + 2] = 3;
      raw[k + 3] = ref;
      raw[k + 4] = total;
      raw[k + 5] = part;
    }
    for (unsigned i = 0; i < n; i++)
      for (unsigned bit = 0; bit < 7; bit++)
        if (sept->data[pos + i] & (1 << bit)) {
          unsigned at = (skip + i) * 7 + bit;
          raw[k + at / 8] |= 1 << (at % 8);
        }
    unsigned bytes = ((skip + n) * 7 + 7) / 8;
    char *hex = air_hex(raw, k + bytes);
    json_object_array_add(a, json_object_new_string(hex));
    g_free(hex);
    pos += n;
  }
  g_byte_array_unref(sept);
  air_num(o, "parts", total);
  air_text(o, "encoding", "gsm7");
  json_object_object_add(o, "pdus", a);
  return o;
}
json_object *air_sms_encode(const char *phone, const char *text, unsigned ref) {
  if (!phone || !text || !*text || !g_utf8_validate(text, -1, NULL) ||
      strlen(text) > 8192)
    return air_error("INVALID_SMS",
                     "Recipient and nonempty UTF-8 text required");
  json_object *gsm = gsm_submit(phone, text, ref);
  if (gsm)
    return gsm;
  unsigned char pdus[SMS_MAX_PARTS][SMS_MAX_PDU_LENGTH];
  int lengths[SMS_MAX_PARTS];
  int n = pdu_encode_ucs2_parts(phone, text, pdus, lengths, SMS_MAX_PARTS, ref);
  if (n < 1)
    return air_error("INVALID_SMS",
                     "Invalid recipient/text or message exceeds 16 parts");
  json_object *o = air_ok(), *a = json_object_new_array();
  air_num(o, "parts", n);
  air_text(o, "encoding", "utf16");
  for (int i = 0; i < n; i++) {
    char *h = air_hex(pdus[i], lengths[i]);
    json_object_array_add(a, json_object_new_string(h));
    g_free(h);
  }
  json_object_object_add(o, "pdus", a);
  return o;
}
