const {test}=require('node:test');
const assert=require('node:assert/strict');

//#GPT: The same local overlap must generate a bounded shift for either arm at any scale.
test('shoulder clearance is symmetric, bounded and starts after head clearance',async()=>{
  const {shellSlide}=await import('../wear_head_fit.mjs');
  for(const sign of [-1,1]) for(const span of [.1,1,100]) {
    const axis=[sign,0,0], origin=[0,0,0];
    const row=x=>Array.from({length:12},(_,i)=>[sign*x*span,i*.12*span,0]);
    const gap=(panel,hull,shift=0)=>shellSlide(panel,hull,axis,origin,span,[sign*shift*span,0,0]);
    assert.ok(Math.abs(gap(row(.02),row(.1))-.08*span)<1e-7);
    assert.ok(Math.abs(gap(row(0),row(.4))-.11*span)<1e-7);
    assert.equal(gap(row(.02),row(.1),.12),0);
    assert.equal(gap(row(.3),row(.1)),0);
    assert.equal(gap(row(0),row(.2).slice(0,3)),0);
    assert.equal(gap(row(0),[]),0);
  }
});
