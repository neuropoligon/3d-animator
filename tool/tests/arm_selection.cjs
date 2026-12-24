const {test}=require('node:test');
const assert=require('node:assert/strict');

//#GPT: one side cannot justify degrading its own bracer in a drinking motion.
test('accept genuine savings only when every surface holds its peak and total',async()=>{
  const {improves}=await import('../wear_arm_selection.mjs');
  const base=[[5,2],[4,2]];
  assert.equal(improves(base,[[4,2],[4,2]]),true);
  assert.equal(improves(base,[[0,3],[0,0]]),false);
  assert.equal(improves([[6,0],[0,2]],[[3,1],[4,2]]),false);
  assert.equal(improves([[6,0],[0,2]],[[2,1],[2,2]]),false);
  assert.equal(improves([[6,0],[0,2]],[[2,0],[2,3]]),false);
  assert.equal(improves(base,base),false);
  assert.equal(improves(base,[[0,0],[NaN,0]]),false);
  assert.equal(improves([],[]),false);
  assert.equal(improves(base,[[0,0]]),false);
  assert.equal(improves([[2],[5]],[[1],[4]]),true);
});

//#GPT: a model with no proposed rotations must not trigger a geometry pass.
test('leave an empty bake intact',async()=>{
  const {selectTracks}=await import('../wear_arm_selection.mjs');
  const result={clips:{},stats:{}};
  assert.equal(selectTracks(null,null,[],result),result);
  assert.deepEqual(result,{clips:{},stats:{}});
});
