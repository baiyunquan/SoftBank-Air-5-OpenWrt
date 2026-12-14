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
   chart.replaceChildren();
   function el(tag,attrs,text){var n=document.createElementNS('http://www.w3.org/2000/svg',tag);Object.keys(attrs||{}).forEach(function(k){n.setAttribute(k,String(attrs[k]));});if(text!=null)n.textContent=String(text);return n;}
   var latest=history.length?history[history.length-1].t:0;
   [['RSRP','rsrp',-140,-40,'dBm'],['RSRQ','rsrq',-30,0,'dB'],['SINR','sinr',-20,40,'dB']].forEach(function(p){
    var node=el('svg',{viewBox:'0 0 660 250',width:'100%',height:250,role:'img','aria-label':p[0]+' 历史曲线，横轴时间，纵轴 '+p[4],style:'display:block;min-height:250px;overflow:visible'});
    var left=65,right=630,top=20,bottom=205;
    function y(v){return bottom-(bottom-top)*Math.max(0,Math.min(1,(v-p[2])/(p[3]-p[2])));}
    for(var k=0;k<=4;k++){
     var v=p[2]+(p[3]-p[2])*k/4,yy=y(v);
     node.appendChild(el('line',{x1:left,y1:yy,x2:right,y2:yy,stroke:'#888',opacity:.25}));
     node.appendChild(el('text',{x:left-10,y:yy+4,'text-anchor':'end',fill:'currentColor','font-size':12},v));
    }
    [600,450,300,150,0].forEach(function(seconds){var x=right-seconds/600*(right-left);
     node.appendChild(el('line',{x1:x,y1:top,x2:x,y2:bottom,stroke:'#888',opacity:.15}));
     node.appendChild(el('text',{x:x,y:bottom+20,'text-anchor':'middle',fill:'currentColor','font-size':11},seconds===0?'现在':seconds/60+' 分钟前'));
    });
    node.appendChild(el('path',{d:'M'+left+','+top+' V'+bottom+' H'+right,stroke:'currentColor',fill:'none','stroke-width':1}));
    node.appendChild(el('text',{x:10,y:14,fill:'currentColor','font-size':12},p[4]));
    node.appendChild(el('text',{x:(left+right)/2,y:245,'text-anchor':'middle',fill:'currentColor','font-size':12},'时间（最近 10 分钟）'));
    var lines=[],points=[],valid=0;
    history.forEach(function(h){var v=h[p[1]];if(v==null||!Number.isFinite(v)){if(points.length)lines.push(points.join(' '));points=[];return;}
     var x=right-Math.max(0,Math.min(600,latest-h.t))/600*(right-left),yy=y(v);
     points.push(x.toFixed(2)+','+yy.toFixed(2));valid++;
     node.appendChild(el('circle',{cx:x,cy:yy,r:3,fill:'#168ac2'}));
    });
    if(points.length)lines.push(points.join(' '));
    lines.forEach(function(points){node.appendChild(el('polyline',{points:points,stroke:'#168ac2',fill:'none','stroke-width':2}));});
    if(!valid)node.appendChild(el('text',{x:330,y:110,'text-anchor':'middle',fill:'currentColor'},'模块未报告该指标'));
    var last=history.length?history[history.length-1][p[1]]:null;
    chart.appendChild(E('section',{'class':'air5-card'},[E('h3',{},p[0]+' · 当前 '+widgets.value(last,p[4])),node,E('small',{},valid+' 个实测样本；每 5 秒采样，刷新页面后重新积累。')]));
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
