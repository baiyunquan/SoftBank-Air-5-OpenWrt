/* Actual Air 5 LuCI module, minimal DOM/RPC adapter; no modem writes. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
class El{constructor(tag,attrs={},children=[]){this.tag=tag;this.attrs=attrs;this.children=[];this.style={};this.value='';this.disabled=!!attrs.disabled;this.replaceChildren(...[].concat(children||[]));}replaceChildren(...c){this.children=c.flat();}appendChild(c){this.children.push(c);}}
function E(t,a,c){if(Array.isArray(a)||typeof a==='string'){c=a;a={};}return new El(t,a||{},c);}
function find(n,f){if(n instanceof El&&f(n))return n;for(const c of n.children||[]){if(c instanceof El){const r=find(c,f);if(r)return r;}}}
let poller,latestJob={state:'idle'},latestRead;const calls=[],notifications=[];
const rpc={declare:s=>(...args)=>{calls.push([s.method,...args]);return Promise.resolve(s.method==='read'?latestRead:s.method==='get'?latestJob:{ok:true,id:'radio-job'});}};
const src=fs.readFileSync(path.join(__dirname,'../../packages/luci-app-ckb01-modem/htdocs/luci-static/resources/view/ckb01/radio.js'),'utf8');
const view=new Function('view','rpc','poll','ui','widgets','E','L',src)({extend:x=>x},rpc,{add:f=>poller=f},{addNotification:(a,b)=>notifications.push(b)},{styles(){}},E,{hasViewPermission:()=>true});
const initial=latestRead={ok:true,config:{ok:true,mode:'auto',nr_mode:'sa',order:['nr','lte'],lte_bands:'all',nr_sa_bands:[41],nr_nsa_bands:'all'},capabilities:{lte_bands:[1,3,8,41,42],nr_bands:[1,3,8,41,77,78]},serving:{ok:true,rat:'nr',band:41,plmn:'46000',rsrp:-80},modem:{rf:{bandwidth_mhz:100},data_session:{up:true}},job:{state:'idle'}};
(async()=>{
 const root=view.render(initial),mode=find(root,x=>x.attrs['aria-label']==='网络模式'),nr=find(root,x=>x.attrs['aria-label']==='5G 组网策略'),apply=find(root,x=>x.tag==='button'&&x.children[0]==='应用');
 assert.equal(mode.value,'auto');assert.equal(nr.value,'sa');assert(src.includes('TDD 3300–3800 MHz'));assert(src.includes('上行 880–915'));
 mode.value='lte';mode.attrs.change();await apply.attrs.click();let last=calls.filter(x=>x[0]==='apply').at(-1);assert.equal(last[1].mode,'lte');assert.equal(last[2],false);
 latestJob={state:'failed',result:{ok:false,code:'CELL_LOCK_CONFLICT',error:'conflict'}};await poller();
 const clear=find(root,x=>x.tag==='button'&&x.children[0]==='清除小区锁并应用');assert.equal(clear.style.display,'');
 mode.value='sa';mode.attrs.change();assert.equal(nr.value,'sa');await clear.attrs.click();last=calls.filter(x=>x[0]==='apply').at(-1);assert.equal(last[1].mode,'lte','clear must apply the exact conflicted request');assert.equal(last[2],true);
 latestJob={state:'complete',result:{ok:true,steps:['applying','readback','registered','data_restored','complete']}};latestRead={...initial,config:{...initial.config,mode:'lte'}};await poller();assert.equal(mode.value,'lte');
 const choice=find(root,x=>x.attrs['aria-label']==='5G NR SA选择方式');choice.value='custom';choice.attrs.change();
 const nrSection=find(root,x=>x.tag==='section'&&find(x,n=>n.tag==='h3'&&n.children[0]==='5G NR SA'));function visit(n){if(n.tag==='input')n.checked=false;(n.children||[]).forEach(c=>{if(c instanceof El)visit(c);});}visit(nrSection);await apply.attrs.click();assert.equal(notifications.length,1);
 assert(!calls.some(x=>x[0]==='send_at'));console.log('Air 5 radio UI: mode/band controls, exact conflict confirmation, phases, empty-mask rejection passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
