'use strict';
'require view';
'require poll';
'require ckb01.api as api';
'require ckb01.widgets as widgets';
return view.extend({
 load:function(){return api.status();},
 render:function(initial){
  widgets.styles();
  var banner=E('div',{role:'status'}),grid=E('div',{'class':'air5-grid'}),tables={};
  ['设备与控制链路','SIM 与网络','服务小区','数据连接'].forEach(function(k){var t=tables[k]=new widgets.Table();t.setTitle(k);grid.appendChild(t.fieldset);});
  function draw(s){var c=(s.cell||{}).serving||{},sig=s.signal||{},rf=s.rf||{},data=s.data_session||{},v4=data.ipv4||{},v6=data.ipv6||{};
   banner.replaceChildren(E('p',{},s.control_ready?'SDX55 控制链路已接通 · 信号样本 '+widgets.age(s,sig.observed_at):'正在等待 SDX55 控制链路；历史短信仍可查看'));
   tables['设备与控制链路'].setData(widgets.rows([['设备','SoftBank Air 5 / OPPO CKB01'],['模块',s.model||'SDX55'],['基带版本',s.revision],['IMEI',s.imei],['管理方式','原生 C / libqmi / QMI14'],['数据会话所有者',s.data_owner]]));
   tables['SIM 与网络'].setData(widgets.rows([['ICCID',s.iccid],['PLMN',c.plmn],['网络',c.ok&&c.sa?'5G NR SA':null],['频段',rf.band?'n'+rf.band:null],['带宽',rf.bandwidth_mhz,'MHz'],['RSRP',sig.rsrp,'dBm'],['RSRQ',sig.rsrq,'dB'],['SINR',sig.sinr,'dB']]));
   tables['服务小区'].setData(widgets.rows([['NR-ARFCN',c.arfcn],['PCI',c.pci],['NCI',c.nci],['TAC',c.tac],['SCS',c.scs_khz,'kHz'],['锁定状态',((s.cell||{}).lock||{}).lock_state],['状态样本',widgets.age(s,(s.cell||{}).observed_at)]]));
   tables['数据连接'].setData(widgets.rows([['状态',data.up?'已连接':'未连接'],['接口',data.ifname],['IPv4',v4.address],['IPv4 网关',v4.gateway],['DNS',v4.dns1],['IPv6',v6.address6],['IPv6 DNS',v6.dns6_1],['MTU',v4.mtu]]));
  }
  draw(initial);poll.add(function(){return api.status().then(draw).catch(function(e){banner.replaceChildren(widgets.notice(e));});},5);
  return E('div',{},[E('h2',{},'Air 5 蜂窝概览'),banner,grid]);
 },handleSaveApply:null,handleSave:null,handleReset:null
});
