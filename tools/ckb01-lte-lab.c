/* SPDX-License-Identifier: GPL-2.0-only
 * Explicit, reversible CKB01 LTE validation. No MHI reset, direct NV/EFS access or DIAG masks.
 * Raw evidence stays on the test unit. This is not an always-on dialer.
 */
#include "modem.h"
#include <stdio.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static json_object *call(Modem *m,QmiMessage *q){GError *e=NULL;json_object *r=q?execute(m,q,false,&e):NULL;if(q)qmi_message_unref(q);if(!r)r=failure(e?e->message:"request unavailable");g_clear_error(&e);return r;}
static json_object *get(Modem *m,unsigned id){return call(m,request(m,3,id,NULL));}
static const char *field(json_object *o,const char *k){json_object *t=NULL;json_object_object_get_ex(o,"tlvs",&t);return jstr(t,k);}
static json_object *lte_set(Modem *m,unsigned pci,unsigned freq,bool clear){
 QmiMessage *q=request(m,3,0xaf,NULL);if(!q)return failure("no NAS client");
 guint8 b[]={clear?0:1,pci&255,pci>>8,freq&255,freq>>8};
 qmi_message_add_raw_tlv(q,1,b,clear?1:5,NULL);add8(q,0x10,1);return call(m,q);
}
static json_object *lab_probe(Modem *m){json_object *o=json_object_new_object();char *boot=NULL;if(g_file_get_contents("/proc/sys/kernel/random/boot_id",&boot,NULL,NULL))json_object_object_add(o,"host_boot_id",json_object_new_string(g_strstrip(boot)));g_free(boot);const unsigned ids[]={0xd7,0x15a,0x34,0x43,0x4d,0x31,0x4f,0x10f};for(unsigned i=0;i<G_N_ELEMENTS(ids);i++){char key[12];snprintf(key,sizeof(key),"0x%04x",ids[i]);json_object_object_add(o,key,get(m,ids[i]));}return o;}
static bool save(const char *path,json_object *o){if(json_object_to_file_ext(path,o,JSON_C_TO_STRING_PRETTY))return false;chmod(path,0600);int fd=open(path,O_RDONLY);bool ok=fd>=0&&fsync(fd)==0;if(fd>=0)close(fd);return ok;}
int main(int argc,char **argv){
 if(argc<2)return 2;
 json_object *d=discover();if(!good(d)){fprintf(stderr,"%s\n",json_object_to_json_string(d));return 1;}
 modem_signals();Modem m;GError *e=NULL;if(!modem_open(&m,jstr(d,"control"),&e)){fprintf(stderr,"%s\n",e?e->message:"open failed");return 1;}m.timeout_s=8;
 int fd=modem_radio_lock("/var/lock/ckb01-radio.lock",0);if(fd<0){modem_close(&m);return 75;}
 json_object *o=NULL;bool ok=true;
 if(!strcmp(argv[1],"probe"))o=lab_probe(&m);
 else if(!strcmp(argv[1],"enter")&&argc==3){
  if(access(argv[2],F_OK)==0){o=failure("baseline path already exists; refusing overwrite");ok=false;goto done;}
  o=lab_probe(&m);json_object *pref=NULL,*nr=NULL,*lte=NULL;
  json_object_object_get_ex(o,"0x0034",&pref);json_object_object_get_ex(o,"0x010f",&nr);json_object_object_get_ex(o,"0x00d7",&lte);
  if(!good(pref)||!good(nr)||!good(lte)||strcmp(field(lte,"10"),"00")||strlen(field(nr,"11"))!=148||!save(argv[2],o)){ok=false;goto done;}
  QmiMessage *q=request(&m,3,0x10e,NULL);add32(q,1,2);json_object *clear=call(&m,q);json_object_object_add(o,"temporary_nr_clear",clear);
  if(!good(clear)){ok=false;goto done;}
  q=request(&m,3,0x33,NULL);add16(q,0x11,0x10);add8(q,0x17,0);json_object *set=call(&m,q);json_object_object_add(o,"temporary_lte_only",set);ok=good(set);
  json_object *back=get(&m,0x34);ok=ok&&good(back)&&!strcmp(field(back,"11"),"1000");json_object_object_add(o,"mode_readback",back);
 }
 else if(!strcmp(argv[1],"set")&&argc==4){
  char *end=NULL;unsigned long pci=strtoul(argv[2],&end,10);if(!*argv[2]||*end||pci>503){ok=false;o=failure("PCI must be0..503");goto done;}
  unsigned long freq=strtoul(argv[3],&end,10);if(!*argv[3]||*end||freq>65535){ok=false;o=failure("u16 EARFCN required");goto done;}
  o=json_object_new_object();json_object *ack=lte_set(&m,pci,freq,false);ok=good(ack);json_object_object_add(o,"response",ack);json_object_object_add(o,"readback",get(&m,0xd7));
 }
 else if(!strcmp(argv[1],"clear")){o=lte_set(&m,0,0,true);ok=good(o);json_object_object_add(o,"readback",get(&m,0xd7));}
 else if(!strcmp(argv[1],"restore")&&argc==3){
  json_object *saved=json_object_from_file(argv[2]),*pref=NULL,*nr=NULL,*lte=NULL;
  if(!saved){o=failure("missing baseline");ok=false;goto done;}
  char *boot=NULL;bool same=g_file_get_contents("/proc/sys/kernel/random/boot_id",&boot,NULL,NULL)&&!strcmp(g_strstrip(boot),jstr(saved,"host_boot_id"));g_free(boot);
  if(!same){o=failure("baseline belongs to another/unknown host boot; no RF writes");ok=false;json_object_put(saved);goto done;}
  json_object_object_get_ex(saved,"0x0034",&pref);json_object_object_get_ex(saved,"0x010f",&nr);json_object_object_get_ex(saved,"0x00d7",&lte);
  if(!good(pref)||!good(nr)||!good(lte)||strcmp(field(lte,"10"),"00")||strlen(field(nr,"11"))!=148){o=failure("invalid baseline");ok=false;json_object_put(saved);goto done;}
  o=json_object_new_object();json_object *ack=lte_set(&m,0,0,true),*back=get(&m,0xd7);ok=good(ack)&&good(back)&&!strcmp(field(back,"10"),"00");json_object_object_add(o,"lte_clear",ack);json_object_object_add(o,"lte_readback",back);
  QmiMessage *q=request(&m,3,0x10e,NULL);add32(q,1,0);addhex(q,0x10,field(nr,"11"));ack=call(&m,q);back=get(&m,0x10f);ok=ok&&good(ack)&&good(back)&&!strcmp(field(nr,"11"),field(back,"11"));json_object_object_add(o,"nr_restore",ack);json_object_object_add(o,"nr_readback",back);
  q=request(&m,3,0x33,NULL);addhex(q,0x11,field(pref,"11"));add8(q,0x17,0);ack=call(&m,q);back=get(&m,0x34);ok=ok&&good(ack)&&good(back)&&!strcmp(field(pref,"11"),field(back,"11"));
  const char *keys[]={"12","15","23","2c","2d"};for(unsigned i=0;i<G_N_ELEMENTS(keys);i++)if(strcmp(field(pref,keys[i]),field(back,keys[i])))ok=false;
  json_object_object_add(o,"mode_restore",ack);json_object_object_add(o,"mode_readback",back);json_object_put(saved);
 }else {o=failure("usage: probe|enter NEW_BASELINE|set PCI EARFCN|clear|restore BASELINE");ok=false;}
 done:
 if(!o){o=failure("no result");}json_object_object_add(o,"ok",json_object_new_boolean(ok));puts(json_object_to_json_string_ext(o,JSON_C_TO_STRING_PRETTY));json_object_put(o);close(fd);modem_close(&m);json_object_put(d);return ok?0:1;
}
