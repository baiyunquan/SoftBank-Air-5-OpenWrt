'use strict';
'require view';
'require rpc';
'require poll';
'require ui';
'require ckb01.widgets as widgets';
var status=rpc.declare({object:'ckb01.cell',method:'status'});
var job=rpc.declare({object:'ckb01.cell',method:'job'});
var cancel=rpc.declare({object:'ckb01.job',method:'cancel',params:['id']});
var start=rpc.declare({object:'ckb01.cell',method:'start',params:['action','pci','arfcn','scs','band','rat']});
return view.extend({
 load:function(){return Promise.all([status(),job()]);},
 render:function(data){
  if(typeof widgets!=='undefined')widgets.styles();
  var readonly=!L.hasViewPermission(),current=data[0],currentJob=data[1],cached={},busy=false,selectedRat='',selectedBand=0;
  var summary=E('div'),task=E('p',{role:'status'}),selection=E('p'),scanNote=E('p'),raw=E('pre',{style:'white-space:pre-wrap;max-height:25em;overflow:auto'});
  var pci=E('input',{type:'number',min:0,max:1007,placeholder:'PCI 0–1007'}),arfcn=E('input',{type:'number',min:0,max:3279165,placeholder:'32 位 NR-ARFCN'});
  var band=E('input',{type:'number',min:1,max:512,'aria-label':'NR 频段'});
  var scs=E('select',{'aria-label':'SCS'},[E('option',{value:''},'选择 SCS')].concat([15,30,60,120,240].map(function(v){return E('option',{value:v},v+' kHz');})));
  var nrFields=E('span',{},['频段 n',band,' SCS ',scs]),targetTitle=E('h3'),cells=E('table',{'class':'table'});
  var filter=E('input',{type:'search',placeholder:'筛选 PCI / 频点 / PLMN / 小区 ID',input:function(){drawCells();}});
  var sorter=E('select',{change:function(){drawCells();}},[E('option',{value:'rsrp'},'按信号强度'),E('option',{value:'arfcn'},'按频点'),E('option',{value:'pci'},'按 PCI')]);
  function rat(){return (current.serving||{}).rat||current.rat||'nr';}
  function isLte(){return rat()==='lte';}
  function sameMode(j){return (j.rat||'nr')===rat();}
  function scan(){return cached[rat()]||null;}
  function evidenceFor(cell){
   var c=current.serving||{},now=current.observed_at||Date.now()/1000;
   var records=(current.scs_evidence||[]).filter(function(r){return r.pci===cell.pci&&r.arfcn===cell.arfcn&&(!r.band||!cell.band||r.band===cell.band)&&(cell.ncis||[]).indexOf(r.nci)!==-1&&(cell.plmns||[]).indexOf(r.plmn)!==-1&&r.plmn===c.plmn&&now-r.observed_at>=0&&now-r.observed_at<=604800;});
   if(records.length&&!records.some(function(r){return r.scs_khz!==records[0].scs_khz;}))return records[0];return null;
  }
  function select(cell){
   pci.value=cell.pci;arfcn.value=cell.arfcn;band.value=cell.band||(current.serving||{}).band||'';
   var e=evidenceFor(cell);scs.value=e?e.scs_khz:'';
   selection.textContent='已选择 PCI '+cell.pci+' / '+(isLte()?'EARFCN ':'NR-ARFCN ')+cell.arfcn;
  }
  function drawCells(){
   var c=current.serving||{},t=(current.lock||{}).target||{},r=scan(),rows=((r||{}).result||{}).cells||[];
   if(c.ok&&!rows.some(function(x){return x.pci===c.pci&&x.arfcn===c.arfcn;}))rows=rows.concat([{ pci:c.pci,arfcn:c.arfcn,band:c.band,plmns:[c.plmn],ncis:[c.nci||c.eci],rsrp:c.rsrp}]);
   var query=String(filter.value||'').trim().toLowerCase();var list=rows.filter(function(x){return [x.pci,x.arfcn,(x.plmns||[]).join(' '),(x.ncis||[]).join(' ')].join(' ').toLowerCase().indexOf(query)!==-1;});
   list.sort(function(a,b){if(sorter.value==='pci'||sorter.value==='arfcn')return a[sorter.value]-b[sorter.value];return (b.rsrp==null?-Infinity:b.rsrp)-(a.rsrp==null?-Infinity:a.rsrp)||a.arfcn-b.arfcn||a.pci-b.pci;});
   scanNote.textContent=r?'共 '+rows.length+' 个小区，显示 '+list.length+' 个'+(r.finished_at?' · '+new Date(r.finished_at*1000).toLocaleString():''):'当前服务小区';
   var headings=['状态',isLte()?'EARFCN':'NR-ARFCN','PCI','频段','PLMN',isLte()?'ECI':'NCI','RSRP (dBm)'];if(!isLte())headings.push('SCS (kHz)');headings.push('操作');
   cells.replaceChildren(E('tr',{'class':'tr table-titles'},headings.map(function(x){return E('th',{'class':'th'},x);})));
   list.forEach(function(cell){
    var observed=c.ok&&cell.pci===c.pci&&cell.arfcn===c.arfcn,locked=(current.lock||{}).lock_state==='cell'&&cell.pci===t.pci&&cell.arfcn===t.arfcn;
    var e=evidenceFor(cell),values=[[observed?'当前驻留':'',locked?'锁定目标':''].filter(Boolean).join(' / '),cell.arfcn,cell.pci,cell.band?(isLte()?'B':'n')+cell.band:'—',(cell.plmns||[]).join(', '),(cell.ncis||[]).join(', ')||'—',cell.rsrp==null?'—':cell.rsrp];
    if(!isLte())values.push(e?e.scs_khz:'—');values.push(E('button',{'class':'btn',click:function(){select(cell);}},'选择'));
    cells.appendChild(E('tr',{'class':'tr'},values.map(function(x){return E('td',{'class':'td'},typeof x==='object'?[x]:String(x));})));
   });
  }
  function show(s,j){
   current=s;currentJob=j;var c=s.serving||{},l=s.lock||{},lte=isLte();
   if(selectedRat!==rat()||(!pci.value&&selectedBand!==c.band)){selectedRat=rat();selectedBand=c.band;band.value=c.band||'';pci.value='';arfcn.value='';scs.value='';selection.textContent='';}
   if(!nrFields.style)nrFields.style={};nrFields.style.display=lte?'none':'';
   pci.max=lte?503:1007;arfcn.max=lte?65535:3279165;pci.placeholder=lte?'PCI 0–503':'PCI 0–1007';arfcn.placeholder=lte?'EARFCN':'32 位 NR-ARFCN';targetTitle.textContent=lte?'LTE 锁定':'NR SA 锁定';
   var lines=[];lines.push(E('p',{},c.ok?[(lte?'LTE':'NR SA'),c.band?(lte?'B':'n')+c.band:'','PLMN '+c.plmn,(lte?'EARFCN ':'NR-ARFCN ')+c.arfcn,'PCI '+c.pci,(lte?'ECI ':'NCI ')+(c.eci||c.nci||'—'),!lte?'SCS '+(c.scs_khz||'—')+' kHz':'','RSRP '+(c.rsrp==null?'—':c.rsrp)+' dBm'].filter(Boolean).join(' · '):'正在读取连接状态'));
   var t=l.target||{};lines.push(E('p',{},l.lock_state==='cell'?'已锁定 PCI '+t.pci+' / '+t.arfcn:l.lock_state==='unlocked'?'自动选网':s.last_operation&&s.last_operation.clear_accepted?'自动选网':'正在读取锁定状态'));summary.replaceChildren.apply(summary,lines);
   busy=j.state==='queued'||j.state==='running';var phases={temporarily_unlocking:'正在暂时清除原锁',scanning:'正在扫描',restoring_lock:'正在恢复并核对原锁',cancelling_and_restoring:'正在取消并恢复',starting:'正在启动任务'};
   task.textContent=busy?(phases[j.phase]||phases[(s.last_operation||{}).phase]||'正在执行'):j.state==='failed'?'任务失败：'+((j.result||{}).error||'请查看详情'):j.state==='complete'?'操作完成':'';
   actions.forEach(function(b){b.disabled=readonly||busy||!c.ok;});cancelButton.disabled=readonly||!busy;recoverButton.disabled=readonly||busy||!(s.recovery||{}).pending;
   if(s.last_scan&&sameMode(s.last_scan))cached[rat()]=s.last_scan;if(!busy&&j.action==='scan'&&sameMode(j)&&Array.isArray((j.result||{}).cells))cached[rat()]=j;
   raw.textContent=JSON.stringify(j,null,2);drawCells();
  }
  function notify(e){ui.addNotification(null,E('p',{},e.message||String(e)));}
  function submit(action){
   var p=Number(pci.value),a=Number(arfcn.value),s=Number(scs.value),b=Number(band.value),lte=isLte();
   if(action==='lock'&&(pci.value===''||arfcn.value===''||!Number.isInteger(p)||p<0||p>(lte?503:1007)||!Number.isInteger(a)||a<0||a>(lte?65535:3279165)||(!lte&&(!scs.value||!b)))){notify(new Error('请填写完整有效的小区参数'));return;}
   if(action==='lock'&&!lte){var c=current.serving||{},rows=(((scan()||{}).result||{}).cells||[]).slice();if(c.ok)rows.push({pci:c.pci,arfcn:c.arfcn,band:c.band,ncis:[c.nci],plmns:[c.plmn]});if(!rows.some(function(x){var e=evidenceFor(x);return x.pci===p&&x.arfcn===a&&(!x.band||x.band===b)&&e&&(!e.band||e.band===b)&&e.scs_khz===s;})){notify(new Error('SCS 与小区观测不符'));return;}}
   actions.forEach(function(x){x.disabled=true;});return start(action,p||0,a||0,lte?0:s,lte?0:b,action==='recover'?'':rat()).then(function(r){if(!r.ok)throw new Error(r.error||'操作失败');return job();}).then(function(j){show(current,j);}).catch(function(e){notify(e);show(current,currentJob);});
  }
  var actions=[['scan','扫描小区'],['lock','锁定目标小区'],['clear','清除锁定']].map(function(x){return E('button',{'class':'btn cbi-button-action',click:function(){return submit(x[0]);}},x[1]);});
  var cancelButton=E('button',{'class':'btn',click:function(){return cancel(currentJob.id).catch(notify);}},'取消任务');
  var recoverButton=E('button',{'class':'btn',click:function(){return submit('recover');}},'恢复原配置');
  var root=E('div',{},[E('h2',{},'小区扫描与锁定'),summary,E('section',{'class':'cbi-section'},[targetTitle,pci,' ',arfcn,' ',nrFields,selection,E('div',{'class':'air5-toolbar'},actions.concat([cancelButton,recoverButton]))]),task,E('section',{'class':'cbi-section'},[E('h3',{},'小区列表'),E('div',{'class':'air5-toolbar'},[filter,sorter]),scanNote,cells]),E('details',{},[E('summary',{},'任务详情'),raw])]);
  show(data[0],data[1]);poll.add(function(){return Promise.all([status(),job()]).then(function(d){show(d[0],d[1]);}).catch(function(e){task.textContent='状态刷新失败：'+e.message;});},5);return root;
 },handleSaveApply:null,handleSave:null,handleReset:null
});
