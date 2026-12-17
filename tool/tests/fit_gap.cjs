const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../web/adapters/fit_gap.js');
const {solve}=SF3DGap;
const grid=value=>Array.from({length:12},()=>Array(24).fill(value));

//#GPT: Local, circular and bounded corrections, including the 0/360 seam.
test('local clearance protects the adjacent layer, rim and edited cells',()=>{
  const shell=grid(120),body=grid(100),edited=grid(0);
  body[4][23]=125; edited[5][6]=1;
  const r=solve(shell,body,3,{edited});
  assert.equal(r[4][0],120);
  assert.equal(r[4][12],115.5);
  assert.equal(r[0][12],120);
  assert.equal(r[5][6],120);
  assert.ok(r[4][23]>120&&r[4][23]<=125);
  assert.equal(shell[4][23],120);
  body[4][23]=null;
  assert.equal(solve(shell,body,3)[4][0],120);
});
test('opposing severe errors need an axis correction',()=>{
  let warned=false;
  const wall=grid(100).map(row=>row.map((_,j)=>j<12?85:125));
  assert.deepEqual(solve(wall,grid(100),3,{onConflict:()=>{warned=true}}),wall);
  assert.equal(warned,true);
});
test('ceiling and requested clearance override local smoothing',()=>{
  assert.equal(solve(grid(99),grid(100),3,{ceiling:grid(100)})[6][0],100);
  assert.equal(solve(grid(110),grid(100),10)[6][0],110);
});
test('ready preview traces an inner cylinder and leaves missing cells alone',async()=>{
  const T=await import('../web/front/node_modules/three/build/three.module.js');
  const geo=new T.CylinderGeometry(120,120,400,48,1,true);
  const old=T.BufferGeometry.prototype.computeBoundsTree;
  T.BufferGeometry.prototype.computeBoundsTree=()=>{};
  try{
    const L={A:new T.Vector3(0,-200,0),u:new T.Vector3(0,1,0),p1:new T.Vector3(1,0,0),p2:new T.Vector3(0,0,1),len:400};
    const factors=grid(1),r=grid([120]);
    r[6][4]=[];
    SF3DGap.ready(T,[{geo}],new T.Matrix4(),L,grid(100),factors,grid(0),grid(0),r,3,0,1);
    assert.ok(factors[6][0]<1&&factors[6][0]>.95);
    assert.equal(factors[6][4],1);
  }finally{T.BufferGeometry.prototype.computeBoundsTree=old;geo.dispose()}
});
