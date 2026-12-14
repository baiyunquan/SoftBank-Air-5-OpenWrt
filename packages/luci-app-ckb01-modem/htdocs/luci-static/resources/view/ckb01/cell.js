'use strict';
'require view';
'require rpc';
'require poll';
'require ui';
'require ckb01.widgets as widgets';

var status = rpc.declare({ object: 'ckb01.cell', method: 'status' });
var job = rpc.declare({ object: 'ckb01.cell', method: 'job' });
var cancel = rpc.declare({ object: 'ckb01.job', method: 'cancel', params: ['id'] });
var start = rpc.declare({ object: 'ckb01.cell', method: 'start', params: ['action', 'pci', 'arfcn', 'scs', 'band'] });

return view.extend({
 load: function() { return Promise.all([status(), job()]); },
 render: function(data) {
  if (typeof widgets !== 'undefined') widgets.styles();
  this.readonly = !L.hasViewPermission();
  var current = data[0], currentJob = data[1], cachedScan = null, busy = false;
  var summary = E('div'), taskNote = E('p', { role: 'status' }), result = E('pre', { style: 'white-space:pre-wrap;max-height:25em;overflow:auto' });
  var pci = E('input', { type: 'number', min: 0, max: 1007, placeholder: 'PCI 0–1007' });
  var arfcn = E('input', { type: 'number', min: 1, max: 3279165, placeholder: '32 位 NR-ARFCN' });
  var scs = E('select', {}, [ E('option', { value: '' }, '请选择实测 SCS'), E('option', { value: 15 }, '15 kHz'), E('option', { value: 30 }, '30 kHz') ]);
  var cells = E('table', { 'class': 'table' }), buttons = [];
  var scanNote = E('p'), selected = E('p', {id:'air5-cell-selection','aria-live':'polite'});
  var filter = E('input', {type:'search',placeholder:'筛选 PCI / ARFCN / PLMN / NCI',input:function(){renderCells();}});
  var sorter = E('select', {change:function(){renderCells();}}, [E('option',{value:'rsrp'},'按信号强度'),E('option',{value:'arfcn'},'按 ARFCN'),E('option',{value:'pci'},'按 PCI')]);
  function evidenceFor(cell) {
   var c=current.serving||{};
   var now=current.observed_at||Date.now()/1000;
   var records=(current.scs_evidence||[]).filter(function(r){return r.pci===cell.pci&&r.arfcn===cell.arfcn&&(cell.ncis||[]).indexOf(r.nci)!==-1&&(cell.plmns||[]).indexOf(r.plmn)!==-1&&r.plmn===c.plmn&&now-r.observed_at>=0&&now-r.observed_at<=604800;});
   if(records.length&&!records.some(function(r){return r.scs_khz!==records[0].scs_khz;}))return {scs_khz:records[0].scs_khz,source:(records[0].source==='NAS-0x004d-0x5d-three-serving-samples'?'连续服务实测 ':'已验证锁定实测 ')+new Date(records[0].observed_at*1000).toLocaleString()};
   return null;
  }
  function renderCells() {
   var c = current.serving || {}, t = (current.lock || {}).target || {}, raw = ((cachedScan || {}).result || {}).cells || [];
   var query = String(filter.value || '').trim().toLowerCase();
   var list = raw.filter(function(cell){return [cell.pci,cell.arfcn,(cell.plmns||[]).join(' '),(cell.ncis||[]).join(' ')].join(' ').toLowerCase().indexOf(query)!==-1;});
   list.sort(function(a,b){if(sorter.value==='pci'||sorter.value==='arfcn')return a[sorter.value]-b[sorter.value];return (b.rsrp==null?-Infinity:b.rsrp)-(a.rsrp==null?-Infinity:a.rsrp)||a.arfcn-b.arfcn||a.pci-b.pci;});
   scanNote.textContent = cachedScan ? '最近扫描：'+raw.length+' 个小区，显示 '+list.length+' 个；'+(cachedScan.finished_at?new Date(cachedScan.finished_at*1000).toLocaleString():'已保留结果')+'。扫描结果不代表当前驻留，也不会自动锁定。' : '尚无扫描记录。扫描会短暂解除活动锁，再恢复并核对原配置。';
   cells.replaceChildren(E('tr',{'class':'tr table-titles'},['状态','ARFCN','PCI','频段','PLMN','NCI','RSRP (dBm)','SCS / 来源','操作'].map(function(h){return E('th',{'class':'th'},h);})));
   list.forEach(function(cell){
    var observed = c.ok && cell.arfcn===c.arfcn && cell.pci===c.pci && (cell.ncis||[]).indexOf(c.nci)!==-1;
    var locked = (current.lock||{}).lock_state==='cell' && cell.arfcn===t.arfcn && cell.pci===t.pci;
    var evidence=evidenceFor(cell), measured=evidence?evidence.scs_khz:null;
    var choose = E('button',{'class':'btn cbi-button',click:function(){pci.value=cell.pci;arfcn.value=cell.arfcn;scs.value=measured||'';selected.textContent='已选择 PCI '+cell.pci+' / ARFCN '+cell.arfcn+(measured?' / SCS '+measured+' kHz':'；尚无目标 SCS 证据，暂不允许锁定。');}},'选择');
    var fields=[[observed?'当前驻留':'',locked?'锁定目标':''].filter(Boolean).join(' / '),cell.arfcn,cell.pci,cell.band?'n'+cell.band:'未知',(cell.plmns||[]).join(', '),(cell.ncis||[]).join(', '),cell.rsrp==null?'未报告':cell.rsrp,measured?measured+' kHz / '+evidence.source:'未报告 / 待确认',choose];
    cells.appendChild(E('tr',{'class':'tr'+(observed?' air5-serving':'')},fields.map(function(v){return E('td',{'class':'td'},typeof v==='object'?[v]:String(v));})));
   });
  }
  function show(s, j) {
   current = s; currentJob = j;
   var c = s.serving || {}, l = s.lock || {};
   var target = l.target || {}, state = '查询未确定';
   if (l.lock_state === 'cell') state = '配置已锁定 PCI ' + target.pci + ' / ARFCN ' + target.arfcn;
   else if (l.lock_state === 'unlocked') state = '已读回自动选网';
   else if (s.last_operation && s.last_operation.operation === 'clear' && s.last_operation.clear_accepted)
    state = '清除命令已接受；空配置 GET 返回 ' + l.protocol_error;
   summary.replaceChildren(E('p', {}, c.ok ? ('PLMN ' + c.plmn + ' · NR SA · ARFCN ' + c.arfcn + ' · PCI ' + c.pci + ' · NCI ' + c.nci + ' · SCS ' + (c.scs_khz || '未知') + ' kHz · RSRP ' + c.rsrp + ' dBm') : '尚未取得有效 NR SA 服务小区'), E('p', {}, state));
   busy = j.state === 'queued' || j.state === 'running';
   var phases = { temporarily_unlocking: '正在暂时清除原锁', scanning: '正在扫描', restoring_lock: '正在恢复并核对原锁', cancelling_and_restoring: '正在取消扫描并恢复原锁', starting: '正在启动任务' };
   if (busy && j.action === 'scan') taskNote.textContent = phases[j.phase] || phases[(s.last_operation || {}).phase] || '扫描任务已提交';
   else if (j.state === 'failed') taskNote.textContent = '任务失败：' + ((j.result || {}).error || '请查看原始结果');
   else if (j.state === 'complete' && j.action === 'scan') taskNote.textContent = '扫描完成：' + ((j.result || {}).cells || []).length + ' 个小区' + ((j.result || {}).restore ? '；原锁已恢复并验证' : '');
   else taskNote.textContent = '';
   buttons.forEach(function(b) { b.disabled = busy || this.readonly; }, this);
   cancelButton.disabled = !busy || this.readonly;
   recoveryButton.disabled = busy || this.readonly || !(s.recovery || {}).pending;
   result.textContent = JSON.stringify(j, null, 2);
   if (s.last_scan && Array.isArray((s.last_scan.result || {}).cells)) cachedScan = s.last_scan;
   if (!busy && j.action==='scan' && Array.isArray((j.result||{}).cells)) cachedScan=j;
   renderCells();
  }
  var self = this;
  function submit(action) {
   var p = Number(pci.value), a = Number(arfcn.value), s = Number(scs.value);
   if (action === 'lock' && (pci.value === '' || arfcn.value === '' || !scs.value || !Number.isInteger(p) || p<0 || p>1007 || !Number.isInteger(a) || a<1 || a>3279165)) {
    ui.addNotification(null, E('p', {}, '请填写有效 PCI、NR-ARFCN 和实测 SCS。'));return;
   }
   if(action==='lock') {
    var c=current.serving||{}, rows=(((cachedScan||{}).result||{}).cells||[]).slice();
    if(c.ok)rows.push({pci:c.pci,arfcn:c.arfcn,ncis:[c.nci],plmns:[c.plmn]});
    var matched=rows.some(function(cell){var e=evidenceFor(cell);return cell.pci===p&&cell.arfcn===a&&e&&e.scs_khz===s;});
    if(!matched){ui.addNotification(null,E('p',{},'SCS 未确认或与实测不符，未发送锁定命令。请刷新扫描并选择已有实测证据的目标。'));return;}
   }
   buttons.forEach(function(b) { b.disabled = true; });
   return start(action, p || 0, a || 0, s || 0, 41).then(function(r) {
    if (!r.ok) throw new Error(r.error || '提交失败');
    return job();
   }).then(function(j) { show.call(self, current, j); }).catch(function(e) {
    buttons.forEach(function(b) { b.disabled = self.readonly; });
    ui.addNotification(null, E('p', {}, e.message));
   });
  }
  [['scan','扫描 n41 小区'],['lock','锁定目标小区'],['clear','清除锁定']].forEach(function(v) {
   buttons.push(E('button', { 'class': 'btn cbi-button cbi-button-action', disabled: self.readonly, click: function() { return submit(v[0]); } }, v[1]));
  });
  var recoveryButton = E('button', { 'class':'btn cbi-button-action', disabled:true, click:function() { return submit('recover'); } }, '恢复中断前的原锁');
  var cancelButton = E('button', { 'class': 'btn', disabled: true, click: function() { return cancel(currentJob.id).catch(function(e) { ui.addNotification(null,E('p',{},e.message)); }); } }, '取消扫描并恢复');
  var placeholders = E('div', { 'class': 'air5-toolbar' }, ['LTE 小区锁定（待实现）','NR NSA 锁定（待实现）','其他 NR 频段（待实现）'].map(function(t) { return E('button', { 'class':'btn',disabled:true },t); }));
  var node = E('div', {}, [E('h2', {}, 'CKB01 小区扫描与锁定'), E('p', {}, '本版已实测 n41 / NR SA。按 PCI + ARFCN 锁定，并核对 NCI；同一 PCI 可能复用。SCS 从连续服务观测或已验证锁定历史自动填充，无证据时不发送锁定。'), summary,
   E('div', { 'class': 'cbi-section' }, [E('h3', {}, '目标（n41）'), pci, ' ', arfcn, ' ', scs, E('p', {}, '锁定后会读回配置，并连续核对实际驻留；失败时尝试回滚。目标不会在重启时自动重施加。'), selected, E('div', {}, buttons.concat([cancelButton,recoveryButton]))]), placeholders,
   E('p', {}, '扫描会暂时解除活动的小区锁，完成或失败后自动恢复原配置并核对驻留；期间蜂窝连接可能短暂波动。'),
   taskNote,
   E('div', { 'class': 'cbi-section' }, [E('h3', {}, '真实 NR PCI 扫描结果'), E('div',{'class':'air5-toolbar'},[filter,sorter]), scanNote, cells]),
   E('details', {}, [E('summary', {}, '任务结果与原始 QMI 证据'), result])]);
  show.call(this, data[0], data[1]);
  poll.add(function() { return Promise.all([status(), job()]).then(function(d) { show.call(self, d[0], d[1]); }).catch(function(e){taskNote.textContent='状态刷新失败：'+e.message;}); }, 5);
  return node;
 },
 handleSaveApply: null, handleSave: null, handleReset: null
});
