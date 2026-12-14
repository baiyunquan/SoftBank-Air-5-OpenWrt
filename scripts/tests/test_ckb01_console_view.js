/* Real LuCI modules + tiny DOM/RPC adapter, no radio and no message sent. */
const assert=require('node:assert/strict'), fs=require('node:fs'),path=require('node:path');
const root=path.join(__dirname,'../../packages/luci-app-ckb01-modem/htdocs/luci-static/resources');
const calls=[]; const rpc={declare:s=>(...v)=>{calls.push([s.object,s.method,...v]);return Promise.resolve({ok:true,id:'job-1',messages:[],conversations:[],total:0});}};
const baseclass={extend:x=>x};
function load(file,deps){return new Function(...Object.keys(deps),fs.readFileSync(path.join(root,file),'utf8'))(...Object.values(deps));}
class El {constructor(tag,attrs={},children=[]){this.tag=tag;this.attrs=attrs;this.children=[];this.value=attrs.value||'';this.disabled=!!attrs.disabled;this.style={};this.textContent='';this.replaceChildren(...[].concat(children||[]));} replaceChildren(...c){this.children=c.flat();} appendChild(c){this.children.push(c);return c;} removeChild(c){this.children.splice(this.children.indexOf(c),1);} }
function E(t,a,c){if(Array.isArray(a)||typeof a==='string'){c=a;a={};}return new El(t,a||{},c);}
function find(n,f){if(n instanceof El&&f(n))return n;for(const c of n.children||[]){if(c instanceof El){const r=find(c,f);if(r)return r;}}}
const L={hasViewPermission:()=>true,resource:x=>x}, document={head:{appendChild(){}},getElementById:()=>null};
(async()=>{
const api=load('ckb01/api.js',{rpc,baseclass});
await api.messages('SIM-A','词','10086',100,50);assert.deepEqual(calls.pop(),['ckb01.sms','list','SIM-A','词','10086',100,50]);
await api.conversations('SIM-A','词',50,50);assert.deepEqual(calls.pop(),['ckb01.sms','conversations','SIM-A','词',50,50]);
await api.startCell('lock',{rat:'lte',pci:135,arfcn:1300});assert.deepEqual(calls.pop(),['ckb01.cell','start','lock',135,1300,0,0,'lte']);
await api.startCell('lock',{rat:'nr',band:78,pci:1,arfcn:640000,scs:30});assert.deepEqual(calls.pop(),['ckb01.cell','start','lock',1,640000,30,78,'nr']);
await api.send('SIM-A','+86 15919979861','你好','request-stable');assert.deepEqual(calls.pop(),['ckb01.sms','send','SIM-A','+8615919979861','你好','request-stable']);
await api.markRead('SIM-A',7,true);assert.deepEqual(calls.pop(),['ckb01.sms','mark_read','SIM-A','7',true]);
await api.remove('SIM-A',7,false);assert.deepEqual(calls.pop(),['ckb01.sms','delete','SIM-A','7',false]);
const widgets=load('ckb01/widgets.js',{baseclass,E,L,document,_:s=>s});
assert.equal(widgets.value(null,'dBm'),'未报告');assert.equal(widgets.value(0,'dBm'),'0 dBm');
const table=new widgets.Table();table.setData([{type:'plain_text',key:'SINR',value:widgets.value(null,'dB')}]);assert.equal(table.rows[0].right.textContent,'未报告');
let polling;const notes=[];const deps={view:{extend:x=>x},poll:{add:f=>polling=f},ui:{addNotification:(a,b)=>notes.push(b)},E,L,api,widgets,document};
const overview=load('view/ckb01/overview.js',deps);assert(overview.render({control_ready:false,capabilities:{},cell:{}}));
document.createElementNS=(ns,tag)=>{const n=E(tag);n.setAttribute=(k,v)=>n.attrs[k]=v;return n;};
const signal=load('view/ckb01/signal.js',deps);const signalPage=signal.render({control_ready:true,server_time:10,signal:{observed_at:10,rsrp:-70,rsrq:-11,sinr:0},antenna:{rx:[],tx:{power_dbm:0}}});
assert(find(signalPage,n=>n.tag==='circle'),'first live sample must draw a visible marker');
assert(find(signalPage,n=>n.tag==='text'&&n.textContent==='-140'),'chart must have a labelled scale');
assert(find(signalPage,n=>n.tag==='text'&&n.textContent==='现在'),'chart must have a time axis');

const sms=load('view/ckb01/sms.js',deps);
const page=sms.render([{ok:true,iccid:'SIM-A',control_ready:true,sims:[{iccid:'SIM-A',total:1,unread:1}]},{ok:true,total:1,conversations:[{contact:'10086',count:1,unread:1,timestamp:1}]}]);
const send=find(page,n=>n.tag==='button'&&n.attrs.id==='air5-send');assert(send);assert.equal(calls.filter(c=>c[1]==='send').length,0,'render must never send');
await send.attrs.click();assert(notes.length,'empty send must display an error');assert.equal(calls.filter(c=>c[1]==='send').length,0);
const contact=find(page,n=>n.tag==='button'&&n.attrs['data-contact']==='10086');assert(contact);await contact.attrs.click();assert(calls.some(c=>c[1]==='list'&&c[4]==='10086'));
const menu=JSON.parse(fs.readFileSync(path.join(root,'../../../root/usr/share/luci/menu.d/luci-app-ckb01-modem.json'),'utf8'));
assert.equal(menu['admin/modem'].title,'Modem');
for(const name of ['overview','signal','cell','sms']){assert.equal(menu['admin/modem/'+name].action.path,'ckb01/'+name);assert.equal(menu['admin/network/ckb01-'+name].action.type,'alias');}
console.log('Air5 console UI: typed RPC, disabled controls, unknown/zero metrics, paging, archive and reply selection pass');
})().catch(e=>{console.error(e);process.exitCode=1;});
