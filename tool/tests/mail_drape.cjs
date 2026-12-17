const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../web/adapters/mail_drape.js');

//#GPT: Distinct cuts keep their own weights while both surfaces use the same normalized result.
test('drape smooths bends, keeps pins and cannot bridge a slit',async()=>{
  const {Vector3}=await import('../web/front/node_modules/three/build/three.module.js');
  const grid=Array.from({length:5},(_,i)=>Array.from({length:14},(_,j)=>({
    p:new Vector3(j,i,j===4?1:0),free:i===0?0:1,edge:i===4,gap:0,
    w:[[j,0,0,0],[1,0,0,0]],blocked:()=>j===3
  })));
  SF3DMail.relax(grid,false,p=>({d:p.z,n:new Vector3(0,0,1)}),.5);
  assert.equal(grid[0][4].p.z,1);
  assert.ok(grid[2][4].p.z<1&&grid[2][4].p.z>=.5);
  assert.equal(grid[2][3].p.z,0);
  assert.ok(!grid[2][0].w[0].includes(13));
  for(const q of grid.flat())assert.ok(Math.abs(q.w[1].reduce((a,b)=>a+b)-1)<1e-6);
});
test('coif seam repeats by whole tiles on rows of unequal circumference',()=>{
  const uv=Array.from({length:9},(_,j)=>[[(j-4)*.68,0],[(j-4)*1.12,1]]);
  SF3DMail.alignUV(uv,[[{y:0},{y:0}]],0,1);
  for(let i=0;i<2;i++){
    const span=uv.at(-1)[i][0]-uv[0][i][0];
    assert.ok(Number.isInteger(span)&&span>0);
    assert.equal(uv[0][0][0],uv[0][1][0]);
  }
});
