/* Exercise the actual private LTE SET encoder, not a copy of its wire format. */
#define main unused_lte_lab_main
#include "../../../tools/ckb01-lte-lab.c"
#undef main
static char *captured;
QmiMessage *request(Modem *m,guint8 service,guint16 id,GError **e){(void)m;(void)e;return qmi_message_new(service,1,1,id);}
json_object *execute(Modem *m,QmiMessage *q,bool pdc,GError **e){
 (void)m;(void)pdc;(void)e;
 if(qmi_message_get_service(q)!=3||qmi_message_get_message_id(q)!=0xaf)return failure("wrong message");
 guint16 n=0;const guint8 *v=qmi_message_get_raw_tlv(q,1,&n);captured=hex_encode(v,n);
 const guint8 *enforce=qmi_message_get_raw_tlv(q,0x10,&n);
 if(!enforce||n!=1||enforce[0]!=1)return failure("enforce must be present and equal1");
 json_object *o=json_object_new_object();json_object_object_add(o,"ok",json_object_new_boolean(true));return o;
}
int main(int argc,char **argv){if(argc!=4)return 2;Modem m={0};json_object *o=lte_set(&m,atoi(argv[1]),atoi(argv[2]),atoi(argv[3]));json_object_object_add(o,"encoded_list",json_object_new_string(captured));puts(json_object_to_json_string(o));json_object_put(o);g_free(captured);return 0;}
