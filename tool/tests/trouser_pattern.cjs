const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const THREE = require('../web/front/node_modules/three/build/three.cjs');
const V3 = THREE.Vector3;
const read = file => fs.readFileSync(path.join(__dirname, '..', file), 'utf8');
const editor = read('armour_gen_editor.html');
const joints = {hips:[0,.55,0],upleg_L:[.08,.54,0],upleg_R:[-.08,.54,0],leg_L:[.095,.32,0],leg_R:[-.095,.32,0]};
const boneNames = Object.keys(joints);
const env = {THREE,V3,PLATE:0,TAU:Math.PI*2,boneNames,
  PB:Object.fromEntries(boneNames.map(name=>[name,{name}])),
  joint:name=>new V3(...joints[name]), smooth:(lo,hi,x)=>THREE.MathUtils.smoothstep(x,lo,hi),
  lin:(a,b,n)=>Array.from({length:n},(_,i)=>a+(b-a)*i/(n-1)),
  prepShell:()=>{}, garbFront:limb=>limb.angOf(new V3(0,0,1)),
  pt:(sh,t,a,r)=>sh.limb.axis(t).addScaledVector(sh.limb.out(a),r)
};
vm.runInNewContext(editor.slice(editor.indexOf('class Acc {'),editor.indexOf('function box(acc,'))+
  editor.slice(editor.indexOf('class Limb {'),editor.indexOf('function centred('))+
  read('trouser_pattern.js')+';this.api={Acc,Limb,trouserPattern}',env);
const {Acc,Limb,trouserPattern}=env.api;

//#GPT: Recreate the bake weld and verify both topology and weights at chart boundaries.
for (const length of [.56,1]) test('joined trousers at length '+length,()=>{
  const shell=(a,b,R,ta,tb)=>({limb:new Limb(a,b),R,ta,tb,thick:.05*R,r:()=>R,uv:(t,u)=>[u,t]});
  const acc=new Acc();
  acc.w=()=>[[0,0,0,0],[1,0,0,0]];
  const leg=trouserPattern(acc,shell(env.joint('hips'),new V3(0,.84,0),.14,-.2,.08),
    {cuffs:true,loose:.7,folds:.45,rigidity:.1,seed:13});
  for(const key of ['L','R'])leg(shell(env.joint('upleg_'+key),new V3(key==='L'?.12:-.12,.08,0),.075,0,length),key);
  assert.ok(acc.uv.every(Number.isFinite));
  const byPosition=new Map(),edges=new Map(),ids=[];
  for(let i=0;i<acc.v.length/3;i++){
    const xyz=acc.v.slice(i*3,i*3+3);
    assert.ok(xyz.every(Number.isFinite));
    const key=xyz.map(x=>Math.round(x*1e6)).join(',');
    const weights=boneNames.map(()=>0);
    for(let k=4*i;k<4*i+4;k++) weights[acc.bi[k]]+=acc.bw[k];
    assert.ok(Math.abs(weights.reduce((a,b)=>a+b)-1)<1e-6);
    if(!byPosition.has(key))byPosition.set(key,{id:i,weights});
    const old=byPosition.get(key);
    assert.ok(old.weights.every((w,k)=>Math.abs(w-weights[k])<1e-6));
    ids.push(old.id);
  }
  for(const face of acc.f)face.forEach((v,k)=>{
    const a=ids[v],b=ids[face[(k+1)%face.length]];
    assert.notEqual(a,b);
    const key=[Math.min(a,b),Math.max(a,b)].join('/');
    const edge=edges.get(key)||[];
    edge.push(Math.sign(b-a));edges.set(key,edge);
  });
  for(const pair of edges.values()){
    assert.equal(pair.length,2);
    assert.equal(pair[0]+pair[1],0);
  }
  assert.equal(byPosition.size-edges.size+acc.f.length,-2);
});
