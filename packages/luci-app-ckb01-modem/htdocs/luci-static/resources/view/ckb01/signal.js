'use strict';
'require view';
'require poll';
'require ckb01.api as api';
'require ckb01.widgets as widgets';
return view.extend({
 load:function(){return api.metrics();},
 render:function(initial){
  widgets.styles();var grid=E('div',{'class':'air5-grid'}),banner=E('p',{role:'status'}),tables={},history=[],chart=E('div');
  function table(k){if(!tables[k]){tables[k]=new widgets.Table();tables[k].setTitle(k);grid.appendChild(tables[k].fieldset);}return tables[k];}
  function svg(){
   /* Separate units/scales and gaps for unknown samples; no interpolation over missing data. */
   chart.replaceChildren();
   [['RSRP','rsrp',-140,-40,'dBm'],['RSRQ','rsrq',-30,0,'dB'],['SINR','sinr',-20,40,'dB']].forEach(function(p){
    var lines=[],points=[];history.forEach(function(h,i){var v=h[p[1]];if(v==null){if(points.length)lines.push(points.join(' '));points=[];return;}points.push((i*600/119).toFixed(1)+','+(180-180*Math.max(0,Math.min(1,(v-p[2])/(p[3]-p[2])))).toFixed(1));});if(points.length)lines.push(points.join(' '));
    var node=document.createElementNS?document.createElementNS('http://www.w3.org/2000/svg','svg'):E('svg');
    if(node.setAttribute){node.setAttribute('viewBox','0 0 600 200');node.setAttribute('class','air5-chart');}
    lines.forEach(function(v){var line=document.createElementNS?document.createElementNS('http://www.w3.org/2000/svg','polyline'):E('polyline');if(line.setAttribute){line.setAttribute('points',v);line.setAttribute('stroke','#298bbd');}node.appendChild(line);});
    chart.appendChild(E('div',{},[E('strong',{},p[0]+' · '+p[2]+' ～ '+p[3]+' '+p[4]),node]));
   });
  }
  function draw(s){var a=s.antenna||{},sig=s.signal||{},rf=s.rf||{};
   banner.textContent='每 5 秒刷新 · 样本 '+widgets.age(s,a.observed_at)+' · 接收链编号来自 NAS；与外壳天线/连接器的对应关系尚未实测。未报告指标显示“未报告”。';
   table('无线信号').setData(widgets.rows([['频段',rf.band?'n'+rf.band:null],['ARFCN',rf.arfcn],['带宽',rf.bandwidth_mhz,'MHz'],['RSRP',sig.rsrp,'dBm'],['RSRQ',sig.rsrq,'dB'],['SINR',sig.sinr,'dB'],['RSSI',sig.rssi,'dBm']]));
   var present={};(a.rx||[]).forEach(function(r){var name='RX'+r.index;present[name]=true;table(name).setData(widgets.rows([['调谐',r.tuned==null?null:r.tuned?'是':'否'],['接收功率',r.power_dbm,'dBm'],['RSRP',r.rsrp_dbm,'dBm'],['Ec/Io',r.ecio_db,'dB'],['相位',r.phase_degrees,'°']]));});
   Object.keys(tables).filter(function(k){return /^RX/.test(k)&&!present[k];}).forEach(function(k){tables[k].setData(widgets.rows([['状态','本次未报告']]));});
   var tx=a.tx||{};table('TX').setData(widgets.rows([['业务发送中',tx.in_traffic==null?null:tx.in_traffic?'是':'否'],['发送功率',tx.power_dbm,'dBm'],['MIMO/物理天线映射',null],['CQI / MCS / BLER',null]]));
   if(!history.length||history[history.length-1].t!==sig.observed_at){history.push({t:sig.observed_at,rsrp:sig.rsrp,rsrq:sig.rsrq,sinr:sig.sinr});if(history.length>120)history.shift();svg();}
  }
  draw(initial);poll.add(function(){return api.metrics().then(draw).catch(function(e){banner.textContent=e.message;});},5);
  return E('div',{},[E('h2',{},'Air 5 信号与收发链'),banner,grid,E('h3',{},'最近 10 分钟（仅当前浏览器会话）'),chart]);
 },handleSaveApply:null,handleSave:null,handleReset:null
});
