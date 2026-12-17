const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../web/adapters/fit_gap.js');
require('../web/adapters/fit_axis.js');
const times=Array.from({length:16},(_,i)=>(i+.5)/16);
const grid=f=>times.map(t=>Array.from({length:24},(_,j)=>f(t,j*Math.PI/12)));
const skin=grid(()=>1);
const wall=grid((t,a)=>1.1+(.05+.12*(t-.5))*Math.cos(a));

//#GPT: Protect cutouts and avoid changing a well-centred tube.
test('no guess for unilateral, short or centred samples',()=>{
  for(const w of [grid((t,a)=>a<Math.PI?1.2:0),grid(t=>t<.3?1.2:0),skin])
    assert.equal(SF3DAxis.profile(w,skin,times,4,.1),w);
});
test('recover offset and tilt without increasing penetration or losing samples',()=>{
  const q=SF3DAxis.estimate(wall,skin,times,4);
  assert.ok(q.x<-.04&&q.dx<-.09&&Math.abs(q.dy)<1e-6);
  const out=SF3DAxis.profile(wall,skin,times,4,.1);
  assert.deepEqual(out[0],wall[0]);assert.deepEqual(out.at(-1),wall.at(-1));
  assert.ok(Math.max(...out.slice(3,-3).flat().map(x=>Math.abs(x-1.1)))<.02);
  for(const x of [0,.9,NaN]){
    const bad=grid(()=>1.1);bad[5][4]=x;
    assert.equal(SF3DAxis.accept(wall,bad,skin,1,.1),false);
  }
});
test('conflicting profiles stay blocked and protected layers only gain space',()=>{
  const mixed=grid((t,a)=>1+.3*Math.cos(a));
  assert.equal(SF3DAxis.profile(mixed,skin,times,4,.03),mixed);
  const out=SF3DAxis.profile(wall,skin,times,4,.1,null,true);
  assert.notEqual(out,wall);
  assert.ok(out.every((row,i)=>row.every((r,j)=>r>=wall[i][j])));
});
test('rigid mesh recast preserves reflection, placement input and repeatability',async()=>{
  const T=await import('../web/front/node_modules/three/build/three.module.js');
  T.BufferGeometry.prototype.computeBoundsTree=()=>{};
  const v=(...a)=>new T.Vector3(...a);
  const L={A:v(0,-2,0),u:v(0,1,0),len:4,p1:v(1,0,0),p2:v(0,0,1)};
  const parts=[{geo:new T.CylinderGeometry(1.1,1.1,5,96,1,true)}];
  const M=new T.Matrix4().makeRotationZ(.035).scale(v(-1,1,1)).setPosition(.05,0,0);
  const src=M.clone(),fit=()=>SF3DAxis.ready(T,parts,M,L,()=>1,.1);
  const result=fit();
  assert.ok(Math.abs(result.elements[12])<.015&&Math.abs(result.elements[4])<.01);
  assert.ok(Math.abs(result.determinant()+1)<1e-8);
  assert.deepEqual(result,fit());assert.deepEqual(src,M);
});
