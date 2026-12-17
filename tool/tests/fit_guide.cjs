const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../web/adapters/fit_rules.js');
require('../web/adapters/fit_probe.js');
const {limits,band,seam,paired}=globalThis.SF3DFitRules;

//#GPT: The limit is measured on the enabled neighbour, not the item's name.
test('cuff edge limits the bracer in both editors and respects the selected side',async()=>{
  const T=await import('../web/front/node_modules/three/build/three.module.js');
  const state={kind:'bracer',sides:['L'],p:{...p}};
  const points=Array.from({length:32},(_,n)=>({v:new T.Vector3(.65+n*.005,.1,0)}));
  const layers=[{id:'heavy',kind:'glove',points}];
  const edge=seam(T,map,state,layers);
  assert.equal(edge.id,'heavy');
  const rules=limits(map,state);
  assert.equal(paired(rules,state,edge),false);
  assert.ok(rules.t1.max<75&&rules.t1.max>70);
  assert.equal(rules.t1.pair,'heavy');
  assert.equal(seam(T,map,state,[]),null);
  assert.equal(seam(T,map,{...state,sides:['R']},layers),null);
  const ready={...state,ready:true,p:{span:.44,wLen:1,wPos:.65,wThick:1}};
  const range=limits(map,ready);
  paired(range,ready,edge);
  assert.ok(range.wPos.max<.6);
  assert.equal(ready.p.wPos,.65);
  assert.equal(range.wLen.max>=ready.p.wLen,true);
  const low={...state,kind:'glove',p:{cuff:40}};
  const glove=limits(map,low);
  paired(glove,low,{fromStart:true,limit:.82,id:'arm',joint:'wrist'});
  assert.equal(Math.round(glove.cuff.max),18);
  for(const [kind,joint] of [['cuisse','hip'],['rerebrace','shoulder']]){
    const active={...state,kind};
    const controls=limits(map,active);
    paired(controls,active,{fromStart:true,limit:.32,id:'shell',joint});
    assert.equal(controls.t0.min,32);
    assert.equal(controls.t0.why,joint);
  }
});
test('overlap between fixed limits warns instead of applying an impossible adjustment',()=>{
  const state={kind:'rerebrace',p:{...p,t1:45}};
  const rules=limits(map,state);
  const prev={...rules.t0};
  assert.equal(paired(rules,state,{fromStart:true,limit:.44,id:'cap',joint:'shoulder'}),true);
  assert.deepEqual(rules.t0,prev);
});
const map={bones:{forearm_L:{pos:[0,0,0],radius:.25},hand_L:{pos:[1,0,0],radius:.2}},
  peaks:{elbow_L:2.4,wrist_L:2.2}};
const p={t0:5,t1:95,gap:3,thickness:6,flare:.3};

//#GPT: Regression cases for both editors and optional user overrides.
test('bending and underlying clothes reserve more clearance without changing inputs',()=>{
  const state={kind:'bracer',sides:['L'],p:{...p}};
  const initial=limits({...map,peaks:{}},state);
  const fitted=limits(map,{...state,layers:[{kind:'undercloth'}]});
  assert.ok(fitted.t0.min>initial.t0.min&&fitted.t1.max<initial.t1.max);
  assert.ok(fitted.gap.min>initial.gap.min);
  assert.deepEqual(state.p,p);
});
test('signed and fractional controls suggest reachable values only',()=>{
  const input={min:'-0.3',max:'1.2',step:'0.01'};
  const r={min:-.012,max:.343};
  assert.equal(band(r,input,.35).level,1);
  assert.equal(band(r,input,.34).level,0);
  assert.equal(band(r,input,-.3).target,-.01);
  assert.equal(band(r,input,1).level,2);
  assert.equal(band({min:.331,max:.339},input,1),null);
});
test('ready fit combines radial scale and length, omits missing controls',()=>{
  const state={kind:'bracer',ready:true,p:{span:.72,wThick:1.2,wLen:1.8,wPos:.5,wWall:1}};
  const r=limits(map,state);
  assert.ok(r.wLen.max<1&&r.wPos.min<=r.wPos.max);
  assert.ok(!r.wGap&&r.wWall);
});
test('actual preview points near layers are amber, deeply inside a joint are red',async()=>{
  const T=await import('../web/front/node_modules/three/build/three.module.js');
  const body={hips:[0,0,0],arm_L:[0,0,0],forearm_L:[1,0,0],hand_L:[2,0,0]};
  const bones={},transforms={};
  for(const [name,pos] of Object.entries(body)){
    bones[name]={pos,name,radius:.1};transforms[name]=[...pos,0,0,0,1];
  }
  const motion={bones,samples:[{transforms}]};
  const m=new T.Mesh(new T.BoxGeometry(.04,.04,.04));
  m.position.x=.5;
  const state={kind:'bracer',roots:[m],layers:[]};
  const probe=()=>globalThis.SF3DFitProbe(T,motion,state);
  const deep=await probe();
  assert.equal(deep.label,'arm_L');assert.ok(deep.hits.every(h=>h.level===2));
  m.position.x=1.5;
  assert.equal(await probe(),null);
  state.layers=[{kind:'bracer',id:'sleeve',roots:[m.clone()]}];
  const close=await probe();
  assert.equal(close.label,'sleeve');assert.ok(close.hits.every(h=>h.level===1));
});
