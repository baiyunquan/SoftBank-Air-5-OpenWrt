'use strict';
'require view';
'require poll';
'require ui';
'require ckb01.api as api';
'require ckb01.widgets as widgets';
/* Conversation/inbox layout follows QModem Next; native Air 5 RPC only.
 * Unlike the reference's fixed 500-message list, both sides paginate in SQLite.
 * PDU SCTS already includes its timezone; do not apply a second UTC+8 shift. */
return view.extend({
 load:function(){return Promise.all([api.smsStatus(),api.conversations('','',0,50)]);},
 render:function(data){
  widgets.styles();var readonly=!L.hasViewPermission(),status=data[0],iccid=status.iccid||((status.sims||[])[0]||{}).iccid||'',contact='',offset=0,messageOffset=0,total=0,messageTotal=0,generation=0,jobId='',submitting=false,request=null;
  var banner=E('p',{role:'status'}),sim=E('select',{'aria-label':'短信 SIM 历史'}),search=E('input',{type:'search',placeholder:'搜索号码或全部历史正文'}),contacts=E('div',{'class':'air5-contacts'}),thread=E('div',{'class':'air5-thread'}),title=E('h3',{},'请选择会话'),task=E('p',{role:'status'}),page=E('span'),messagePage=E('span');
  var recipient=E('input',{type:'tel',placeholder:'收件号码，例如 +861… 或 10086','aria-label':'收件号码'}),text=E('textarea',{placeholder:'输入短信正文，支持中文长短信','aria-label':'短信正文'}),hint=E('small');
  function note(e){ui.addNotification(null,E('p',{},e.message||String(e)));}
  function allowed(){return !readonly&&status.control_ready&&iccid===status.iccid;}
  function selectOptions(){var current=iccid;sim.replaceChildren();(status.sims||[]).forEach(function(s){sim.appendChild(E('option',{value:s.iccid},s.iccid+(s.iccid===status.iccid?'（当前）':'（历史）')+' · '+s.total+' 条 / 未读 '+s.unread));});if(status.iccid&&!(status.sims||[]).some(function(s){return s.iccid===status.iccid;}))sim.appendChild(E('option',{value:status.iccid},status.iccid+'（当前）'));sim.value=current;}
  function drawStatus(){selectOptions();banner.textContent=(status.control_ready?'WMS 控制链路已接通':'模块离线，仍可查看持久历史')+(status.history_mode==='volatile'?' · 当前为内存历史，重启不保留':' · 持久历史')+' · 当前历史 '+(iccid||'无 SIM')+(status.transport&&status.transport.storage_errors?' · 部分模块存储不支持读取，已保留错误证据':'');send.disabled=!allowed()||submitting;sync.disabled=!allowed()||status.busy;}
  function drawContacts(r){total=r.total||0;contacts.replaceChildren();(r.conversations||[]).forEach(function(c){contacts.appendChild(E('button',{'class':'air5-contact'+(contact===c.contact?' active':''),'data-contact':c.contact,click:function(){contact=c.contact;recipient.value=contact;messageOffset=0;return loadMessages(true).catch(note);}},[E('strong',{},c.contact),E('small',{style:'display:block'},c.count+' 条'+(c.unread?' · 未读 '+c.unread:'')+' · '+widgets.time(c.timestamp))]));});page.textContent=total?(offset+1)+'–'+Math.min(total,offset+50)+' / '+total+' 个会话':'暂无会话';prev.disabled=offset===0;next.disabled=offset+50>=total;}
  function removeMessage(m,sources){
   var execute=function(){return api.remove(iccid,m.id,sources).then(function(r){if(r.id)jobId=r.id;return refresh();}).catch(note).finally(function(){if(ui.hideModal)ui.hideModal();});};
   if(ui.showModal)ui.showModal(sources?'删除模块原件与本地记录':'删除本地记录',[E('p',{},sources?'将重新核对 SIM、存储索引和原始 PDU 后删除模块原件，再隐藏本地记录。':'只隐藏本地历史；模块原件保留，后续同步不会自动恢复这条记录。'),E('button',{'class':'btn',click:ui.hideModal},'取消'),E('button',{'class':'btn cbi-button-negative',click:execute},'确认删除')]);
  }
  function drawMessages(r,mark){
   messageTotal=r.total||0;title.textContent=contact+' · '+messageTotal+' 条';thread.replaceChildren();
   (r.messages||[]).slice().reverse().forEach(function(m){var incoming=m.direction!=='sent';
    var meta=widgets.time(m.timestamp)+(incoming?(m.is_read?' · 已读':' · 未读'):(' · '+({sent:'模块已接受',sending:'正在提交',queued:'等待提交',failed:'发送失败',partial:'部分分片已提交',unknown:'结果未知，未自动重发'}[m.state]||m.state)))+(m.parts>1?' · '+m.parts+' 个分片':'')+(!m.complete?' · 分片未齐全':'');
    var actions=[];if(!readonly){if(incoming)actions.push(E('button',{'class':'btn',click:function(){return api.markRead(iccid,m.id,!m.is_read).then(function(){return loadMessages(false);}).catch(note);}},m.is_read?'标为未读':'标为已读'));actions.push(E('button',{'class':'btn',click:function(){removeMessage(m,false);}},'删除本地'));if(allowed()&&incoming)actions.push(E('button',{'class':'btn',click:function(){removeMessage(m,true);}},'删除模块原件'));}
    thread.appendChild(E('article',{'class':'air5-bubble'+(incoming?'':' sent')},[E('div',{},m.text),E('small',{},meta),m.error?E('small',{},m.error):'',E('div',{},actions)]));
   });
   messagePage.textContent=messageTotal?(messageOffset+1)+'–'+Math.min(messageTotal,messageOffset+50)+' / '+messageTotal+' 条':'';
   older.disabled=messageOffset+50>=messageTotal;newer.disabled=messageOffset===0;
   /* Opening a conversation marks only displayed received records, never all history. */
   if(mark&&!readonly)return Promise.all((r.messages||[]).filter(function(m){return m.direction==='received'&&!m.is_read;}).map(function(m){return api.markRead(iccid,m.id,true);}));
  }
  function loadMessages(mark){if(!contact)return Promise.resolve();var g=generation,c=contact;return api.messages(iccid,'',contact,messageOffset,50).then(function(r){if(g!==generation||c!==contact)return;return drawMessages(r,mark);});}
  function refresh(){var g=generation;return Promise.all([api.smsStatus(),api.conversations(iccid,search.value,offset,50),jobId?api.job(jobId):Promise.resolve(null)]).then(function(r){if(g!==generation)return;status=r[0];drawStatus();drawContacts(r[1]);if(r[2]){var j=r[2];task.textContent=({queued:'排队',running:'执行中',complete:'完成',failed:'失败',cancelled:'已取消'}[j.state]||j.state)+' · '+(j.phase||'')+((j.result||{}).error?' · '+j.result.error:'');if(j.state!=='running'&&j.state!=='queued')jobId='';}return loadMessages(false);}).catch(note);}
  function sendMessage(){
   if(!recipient.value.trim()||!text.value.trim()){note(new Error('请输入收件号码和正文'));return Promise.resolve();}
   if(!allowed()||submitting)return Promise.resolve();
   var signature=iccid+'\n'+recipient.value+'\n'+text.value;
   if(!request||request.signature!==signature)request={signature:signature,id:api.requestId()};
   submitting=true;send.disabled=true;
   return api.send(iccid,recipient.value,text.value,request.id).then(function(r){if(r.id&&r.new!==false){jobId=r.id;text.value='';request=null;task.textContent='已提交短信任务；模块接受不等于对方已送达。';}else task.textContent='该请求已有记录：'+(r.state||'请查看历史')+'；未重复发送。';contact=recipient.value.replace(/[ \t()\-]/g,'');messageOffset=0;return refresh();}).catch(note).finally(function(){submitting=false;send.disabled=!allowed();});
  }
  var send=E('button',{id:'air5-send','class':'btn cbi-button-action',disabled:readonly,click:sendMessage},'发送短信');
  var sync=E('button',{'class':'btn',disabled:readonly,click:function(){return api.sync(iccid).then(function(r){jobId=r.id;task.textContent='同步已提交';return refresh();}).catch(note);}},'同步模块短信');
  var prev=E('button',{'class':'btn',click:function(){offset=Math.max(0,offset-50);return refresh();}},'上一页'),next=E('button',{'class':'btn',click:function(){offset+=50;return refresh();}},'下一页');
  var older=E('button',{'class':'btn',disabled:true,click:function(){messageOffset+=50;return loadMessages(true).catch(note);}},'更早记录'),newer=E('button',{'class':'btn',disabled:true,click:function(){messageOffset=Math.max(0,messageOffset-50);return loadMessages(true).catch(note);}},'较新记录');
  sim.onchange=function(){iccid=sim.value;contact='';generation++;offset=0;messageOffset=0;thread.replaceChildren();title.textContent='请选择会话';return refresh();};
  text.oninput=function(){hint.textContent='已输入 '+Array.from(text.value).length+' 个字符；实际分片由 GSM7 / UTF-16 编码决定。';};
  drawStatus();drawContacts(data[1]);poll.add(refresh,5);
  return E('div',{},[E('h2',{},'Air 5 短信信箱'),banner,E('div',{'class':'air5-toolbar'},[sim,search,E('button',{'class':'btn',click:function(){generation++;offset=0;return refresh();}},'搜索'),sync]),task,
   E('div',{'class':'air5-inbox'},[E('section',{},[contacts,E('div',{'class':'air5-toolbar'},[prev,page,next])]),E('section',{},[title,thread,E('div',{'class':'air5-toolbar'},[older,messagePage,newer]),E('div',{'class':'air5-compose'},[E('h3',{},'发送 / 回复'),recipient,text,hint,E('div',{},[send])])])]),
   E('p',{},'历史按 ICCID 隔离并存于 USB 根文件系统。未知或部分提交结果不会自动重发。发送成功表示模块接受，不能代替对方送达回执。')]);
 },handleSaveApply:null,handleSave:null,handleReset:null
});
