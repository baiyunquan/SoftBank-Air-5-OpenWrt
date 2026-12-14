'use strict';
'require baseclass';
'require rpc';
/* Air 5 only. No AT, QModem backend or ModemManager dependency. */
var status=rpc.declare({object:'ckb01.modem',method:'status'});
var metrics=rpc.declare({object:'ckb01.modem',method:'metrics'});
var cell=rpc.declare({object:'ckb01.cell',method:'start',params:['action','pci','arfcn','scs','band','rat']});
var job=rpc.declare({object:'ckb01.job',method:'get',params:['id']});
var cancel=rpc.declare({object:'ckb01.job',method:'cancel',params:['id']});
var sms=rpc.declare({object:'ckb01.sms',method:'status'});
var list=rpc.declare({object:'ckb01.sms',method:'list',params:['iccid','search','contact','offset','limit']});
var contacts=rpc.declare({object:'ckb01.sms',method:'conversations',params:['iccid','search','offset','limit']});
var sync=rpc.declare({object:'ckb01.sms',method:'sync',params:['iccid']});
var send=rpc.declare({object:'ckb01.sms',method:'send',params:['iccid','recipient','text','request_id']});
var mark=rpc.declare({object:'ckb01.sms',method:'mark_read',params:['iccid','id','read']});
var remove=rpc.declare({object:'ckb01.sms',method:'delete',params:['iccid','id','remove_sources']});
function check(r){if(r.ok===false)throw new Error((r.code?r.code+': ':'')+(r.error||'请求失败'));return r;}
return baseclass.extend({
 status:function(){return status();},metrics:function(){return metrics();},
 startCell:function(action,t){t=t||{};if((t.rat&&t.rat!=='nr')||(t.band&&t.band!==41))return Promise.reject(new Error('该网络的锁定尚未实现'));return cell(action,t.pci||0,t.arfcn||0,t.scs||0,41,'nr').then(check);},
 job:function(id){return job(id).then(check);},cancel:function(id){return cancel(id).then(check);},
 smsStatus:function(){return sms().then(check);},
 messages:function(iccid,query,contact,offset,limit){return list(iccid||'',query||'',contact||'',offset||0,limit||50).then(check);},
 conversations:function(iccid,query,offset,limit){return contacts(iccid||'',query||'',offset||0,limit||50).then(check);},
 sync:function(iccid){return sync(iccid).then(check);},
 send:function(iccid,to,text,request){to=String(to).replace(/[ \t()\-]/g,'');if(!/^\+?[0-9]{1,20}$/.test(to)||!text.trim())return Promise.reject(new Error('请输入有效号码和短信正文'));return send(iccid,to,text,request).then(check);},
 markRead:function(iccid,id,read){return mark(iccid,String(id),!!read).then(check);},
 remove:function(iccid,id,sources){return remove(iccid,String(id),!!sources).then(check);},
 requestId:function(){if(typeof crypto!=='undefined'&&crypto.randomUUID)return crypto.randomUUID();return 'web-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);}
});
