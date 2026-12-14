/* Exercise the actual LuCI view with a small DOM/RPC adapter; no browser. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
class Element {
 constructor(tag, attrs, children) { this.tag=tag;this.attrs=attrs||{};this.children=[];this.value='';this.disabled=!!this.attrs.disabled;this.replaceChildren(...(children||[])); }
 replaceChildren(...nodes) { this.children=nodes.flat(); }
 appendChild(node) { this.children.push(node); }
}
function E(tag, attrs, children) { if(Array.isArray(attrs)||typeof attrs==='string'){children=attrs;attrs={};}return new Element(tag,attrs,Array.isArray(children)?children:[children].filter(x=>x!==undefined)); }
function find(root, predicate) { if(predicate(root))return root;for(const child of root.children||[]){if(child instanceof Element){const r=find(child,predicate);if(r)return r;}} }
const calls=[],notices=[];let polling;let mockStatus={},mockJob={state:"queued"};
const view={extend:x=>x},rpc={declare:spec=>(...args)=>{calls.push([spec.method,...args]);return Promise.resolve(spec.method==='start'?{ok:true,id:'next'}:spec.method==='job'?mockJob:mockStatus);}};
const source=fs.readFileSync(path.join(__dirname,'../../packages/luci-app-ckb01-modem/htdocs/luci-static/resources/view/ckb01/cell.js'),'utf8');
const app=new Function('view','rpc','poll','ui','E','L',source)(view,rpc,{add:fn=>{polling=fn;}},{addNotification:(a,b)=>notices.push(b)},E,{hasViewPermission:()=>true});
const serving={ok:true,plmn:'46000',pci:0,arfcn:533070,nci:'21965684747',scs_khz:30,rsrp:-90};
const evidence=[{plmn:serving.plmn,nci:serving.nci,pci:serving.pci,arfcn:serving.arfcn,scs_khz:30,observed_at:Math.floor(Date.now()/1000),source:'verified-lock-and-serving'}];
const root=app.render([{serving,scs_evidence:evidence,lock:{lock_state:'unknown'}},{state:'complete',id:'scan1',action:'scan',result:{cells:[{pci:0,arfcn:533070,band:41,ncis:[serving.nci],plmns:['46000'],rsrp:null,scs_khz:null}]}}]);
const choose=find(root,x=>x.tag==='button'&&x.children[0]==='选择');assert(choose);choose.attrs.click();
const pci=find(root,x=>x.tag==='input'&&x.attrs.placeholder==='PCI 0–1007');assert.equal(pci.value,0);
const scs=find(root,x=>x.tag==='select');assert.equal(scs.value,30);
const apply=find(root,x=>x.tag==='button'&&x.children[0]==='锁定目标小区');
(async()=>{await apply.attrs.click();assert.deepEqual(calls[0],['start','lock',0,533070,30,41,'nr']);scs.value='15';await apply.attrs.click();assert.equal(notices.length,1);assert.equal(calls.filter(x=>x[0]==='start').length,1);scs.value='';await apply.attrs.click();assert.equal(notices.length,2);assert.equal(calls.filter(x=>x[0]==='start').length,1);mockStatus={serving,lock:{lock_state:'cell'},last_operation:{phase:'restoring_lock'}};mockJob={state:'running',action:'scan'};await polling();assert.equal(find(root,x=>x.attrs.role==='status').textContent,'正在恢复并核对原锁');mockJob={state:'complete',action:'lock',id:'lock-after-scan',result:{ok:true}};await polling();assert(find(root,x=>x.tag==='button'&&x.children[0]==='选择'),'lock task must not erase scan results');const filter=find(root,x=>x.tag==='input'&&x.attrs.type==='search');filter.value='no-match';filter.attrs.input();assert(!find(root,x=>x.tag==='button'&&x.children[0]==='选择'));filter.value='';filter.attrs.input();assert(find(root,x=>x.tag==='button'&&x.children[0]==='选择'));mockJob={state:'failed',action:'scan',id:'failed-scan',result:{error:'restoration failed',cells:[]}};await polling();assert.equal(find(root,x=>x.attrs.role==='status').textContent,'任务失败：restoration failed');// Switching RAT must clear old target and omit SCS from LTE requests.
mockStatus={serving:{ok:true,rat:'lte',band:3,plmn:'46000',pci:135,arfcn:1300,eci:'260938880',rsrp:-82},lock:{lock_state:'unlocked'}};mockJob={state:'idle'};await polling();
assert.equal(find(root,x=>x.tag==='h3').textContent,'LTE 锁定');
assert.equal(find(root,x=>x.tag==='span').style.display,'none');
find(root,x=>x.tag==='button'&&x.children[0]==='选择').attrs.click();await apply.attrs.click();
assert.deepEqual(calls.filter(x=>x[0]==='start').at(-1),['start','lock',135,1300,0,0,'lte']);
const n78={ok:true,rat:'nr',band:78,plmn:'46001',pci:42,arfcn:640000,nci:'12345',scs_khz:30,rsrp:-85};
mockStatus={serving:n78,lock:{lock_state:'unlocked'},scs_evidence:[{...n78,observed_at:Math.floor(Date.now()/1000)}]};mockJob={state:'idle'};await polling();
assert.equal(find(root,x=>x.tag==='h3').textContent,'NR SA 锁定');assert.equal(find(root,x=>x.tag==='span').style.display,'');
find(root,x=>x.tag==='button'&&x.children[0]==='选择').attrs.click();await apply.attrs.click();
assert.deepEqual(calls.filter(x=>x[0]==='start').at(-1),['start','lock',42,640000,30,78,'nr']);
mockStatus={serving:{ok:false,rat:'unknown'},recovery:{pending:true}};mockJob={state:'idle'};await polling();
const recover=find(root,x=>x.tag==='button'&&x.children[0]==='恢复原配置');assert.equal(recover.disabled,false);await recover.attrs.click();assert.equal(calls.filter(x=>x[0]==='start').at(-1).at(-1),'');
assert(!source.includes('待实现'));assert(!source.includes('n41'));assert(!source.includes('未测试'));
console.log('LuCI view: render, PCI zero, measured SCS, RPC arguments, missing-SCS rejection passed');})().catch(e=>{console.error(e);process.exitCode=1;});
