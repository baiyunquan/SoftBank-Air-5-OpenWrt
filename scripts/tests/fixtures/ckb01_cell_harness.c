#include "modem.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static const char *scenario;
static unsigned sets, clears;
static guint8 identity[74];
static bool active;
static guint8 lte_list[5];
static unsigned lte_len=1;
static QmiMessage *scan_indication(unsigned cid) {
 guint8 wire[]={1,23,0,0x80,3,1,4,0,0,0x85,0,11,0,1,4,0,0,0,0,0,0x17,1,0,0};
 wire[5]=cid;GByteArray *raw=g_byte_array_new();g_byte_array_append(raw,wire,sizeof(wire));
 QmiMessage *q=qmi_message_new_from_raw(raw,NULL);g_byte_array_unref(raw);assert(q);return q;
}
QmiMessage *__wrap_request(Modem *m,guint8 s,guint16 id,GError **e) {
 (void)e;if(modem_stopping&&!m->shutting_down)return NULL;return qmi_message_new(s,1,1,id);
}
static json_object *response(bool ok) {
 json_object *r=json_object_new_object();json_object_object_add(r,"ok",json_object_new_boolean(ok));
 json_object_object_add(r,"tlvs",json_object_new_object());if(!ok)json_object_object_add(r,"protocol_error",json_object_new_int(3));return r;
}
static void field(json_object *r,const char *k,const char *s) {
 json_object *t;json_object_object_get_ex(r,"tlvs",&t);json_object_object_add(t,k,json_object_new_string(s));
}
json_object *__wrap_execute(Modem *m,QmiMessage *q,bool pdc,GError **e) {
 (void)m;(void)pdc;(void)e;unsigned id=qmi_message_get_message_id(q);
 if(id==0xaf){guint16 n=0;const guint8 *v=qmi_message_get_raw_tlv(q,1,&n);assert(n==1||n==5);guint16 en=0;const guint8 *enforce=qmi_message_get_raw_tlv(q,0x10,&en);assert(en==1&&enforce[0]==1);if(v[0])sets++;else clears++;if(strcmp(scenario,"lte-set-fail")){memcpy(lte_list,v,n);lte_len=n;return response(true);}return response(!v[0]);}
 if(id==0xd7){json_object *r=response(true);char *hex=hex_encode(lte_list,lte_len);field(r,"10",hex);g_free(hex);return r;}
 if(id==0x10e){guint16 n=0;const guint8 *v=qmi_message_get_raw_tlv(q,1,&n);assert(n==4);
  if(v[0]==2){clears++;active=false;return response(strcmp(scenario,"clear-empty")!=0);}
  assert(v[0]==0);sets++;v=qmi_message_get_raw_tlv(q,0x10,&n);assert(n==74);memcpy(identity,v,74);
  active=strcmp(scenario,"set-fail")!=0&&strcmp(scenario,"scan-restore-fail")!=0;return response(active);
 }
 if(id==0x85){
  guint16 n=0;const guint8 *mask=qmi_message_get_raw_tlv(q,0x1c,&n);assert(n==64);unsigned band=!strcmp(scenario,"scan-n78")?78:41;for(unsigned i=0;i<64;i++)assert(mask[i]==(i==(band-1)/8?(1U<<((band-1)%8)):0));
  if(active||!strcmp(scenario,"scan-reject"))return response(false);
  if(!strcmp(scenario,"scan-cancel")){modem_stopping=1;return response(true);}
  g_queue_push_tail(&m->indications,scan_indication(99));
  g_queue_push_tail(&m->indications,scan_indication(1));return response(true);
 }
 if(id==0xc2)return response(true);
 if(id==0x10f){json_object *r=response(active);if(active){field(r,"10","00000000");char *s=hex_encode(identity,74);field(r,"11",s);g_free(s);}return r;}
 if(id==0x4d){json_object *r=response(true);if(g_str_has_prefix(scenario,"lte-")&&strcmp(scenario,"lte-wrong-rat")){field(r,"14","020000");return r;}field(r,"4a","020000");field(r,"5d","01000000");return r;}
 if(id==0x43){json_object *r=response(true);if(g_str_has_prefix(scenario,"lte-")&&strcmp(scenario,"lte-wrong-rat")){field(r,"13","0164f000d4b8809c8d0f140587000318162a038700abffcdfcf2fd2e00880079ff65fc56fd2300860071ff3bfc56fd1f00");return r;}field(r,"2e",!strcmp(scenario,"lock-n78")?"00c40900":"4e220800");field(r,"2f","64f00040047e0420470105000000bf0192ff9afc5a00");return r;}
 if(id==0x31){json_object *r=response(true);field(r,"11",!strcmp(scenario,"lock-n78")?"010c0d0100c40900":"010c03014e220800");return r;}
 if(id==0x45){json_object *r=response(true);json_object *a=json_object_new_array();json_object_array_add(a,json_object_new_int(41));json_object_array_add(a,json_object_new_int(78));json_object_object_add(r,"nr_bands",a);return r;}
 return response(false);
}
int main(int argc,char **argv) {
 if(argc>=2&&!strcmp(argv[1],"encode")) {guint8 b[74];if(argc!=6||!cell_identity(b,atoi(argv[2]),atoi(argv[3]),atoi(argv[4]),atoi(argv[5])))return 1;char *s=hex_encode(b,74);puts(s);g_free(s);return 0;}
 if(argc==3&&!strcmp(argv[1],"lte")){GByteArray *b=hex_decode(argv[2],NULL);assert(b);json_object *r=cell_lte_decode(b->data,b->len);puts(json_object_to_json_string(r));int rc=good(r)?0:1;json_object_put(r);g_byte_array_unref(b);return rc;}
 if(argc==3&&!strcmp(argv[1],"scan")){GByteArray *b=hex_decode(argv[2],NULL);assert(b);json_object *r=cell_scan_decode(b->data,b->len);puts(json_object_to_json_string(r));int rc=good(r)?0:1;json_object_put(r);g_byte_array_unref(b);return rc;}
 assert(argc==2);scenario=argv[1];Modem m={0};m.cancel=g_cancellable_new();
 if(!strcmp(scenario,"lock-wrong-nci"))setenv("CKB01_EXPECTED_NCI","1",1);
 if(g_str_has_prefix(scenario,"lte-")){
  char *args[]={"lte-lock",!strcmp(scenario,"lte-bad-pci")?"504":"135",!strcmp(scenario,"lte-bad-freq")?"65536":"1300"};
  if(!strcmp(scenario,"lte-clear")){lte_list[0]=1;lte_list[1]=135;lte_list[3]=0x14;lte_list[4]=5;lte_len=5;args[0]="lte-clear";}
  json_object *r=cell_control(&m,!strcmp(scenario,"lte-clear")?1:3,args);json_object_object_add(r,"test_sets",json_object_new_int(sets));json_object_object_add(r,"test_clears",json_object_new_int(clears));puts(json_object_to_json_string(r));json_object_put(r);g_object_unref(m.cancel);return 0;
 }
 if(!strcmp(scenario,"scan-n78"))setenv("CKB01_SCAN_NR_BAND","78",1);
 bool scan=!strncmp(scenario,"scan-",5);
 if(scan && strcmp(scenario,"scan-unlocked")){active=true;assert(cell_identity(identity,447,533070,30,41));}
 bool recovery=!strncmp(scenario,"recover-",8);
 char *recovery_path=g_strdup_printf("%s/recovery.json",g_get_tmp_dir());
 if(recovery){
  json_object *saved=json_object_new_object(),*before=response(true),*serving=json_object_new_object();
  assert(cell_identity(identity,447,533070,30,41));char *hex=hex_encode(identity,74);field(before,"11",hex);g_free(hex);
  json_object_object_add(before,"config_type",json_object_new_int(0));
  char *bid=NULL;g_file_get_contents("/proc/sys/kernel/random/boot_id",&bid,NULL,NULL);
  json_object_object_add(saved,"host_boot_id",json_object_new_string(!strcmp(scenario,"recover-stale")?"other-boot":g_strstrip(bid)));g_free(bid);
  json_object_object_add(saved,"restoration_pending",json_object_new_boolean(true));
  json_object_object_add(saved,"before",before);json_object_object_add(saved,"serving_before",serving);
  json_object_to_file(recovery_path,saved);json_object_put(saved);
 }
 char *recover_args[]={"recover",recovery_path};
 char *lock[]={"lock","447",!strcmp(scenario,"lock-n78")?"640000":"533070",!strcmp(scenario,"lock-bad-scs")?"60":"30",!strcmp(scenario,"lock-n78")?"78":"41"};char *clear[]={"clear"};
 char *scan_args[]={"scan"};bool c=!strncmp(scenario,"clear",5);json_object *r=cell_control(&m,recovery?2:(c||scan)?1:5,recovery?recover_args:scan?scan_args:c?clear:lock);
 json_object_object_add(r,"test_sets",json_object_new_int(sets));json_object_object_add(r,"test_clears",json_object_new_int(clears));puts(json_object_to_json_string(r));
 g_queue_clear_full(&m.indications,(GDestroyNotify)qmi_message_unref);
 if(recovery){unlink(recovery_path);}g_free(recovery_path);
 json_object_put(r);g_object_unref(m.cancel);return 0;
}
