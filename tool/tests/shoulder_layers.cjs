const {test}=require('node:test');
const assert=require('node:assert/strict');

//#GPT: Missing face joints only matter if they influence a vertex.
test('garment mapping ignores unused joint slots and rejects missing weighted ones', async()=>{
  const {missingJoint}=await import('../wear_arm_fit.mjs');
  const part={joints:[2,0,1],jn:[0,1,2,0],wt:[1,0,0,0]};
  assert.equal(missingJoint(part,[-1,-1,4]),null);
  part.wt[1]=.001;
  assert.equal(missingJoint(part,[-1,-1,4]),0);
});

//#GPT: Only a folded wrist close to its own rim can displace the cap.
test('wrist clearance is bounded, symmetric and preserves a distant cap',async()=>{
  const {wristClearance}=await import('../wear_head_fit.mjs');
  for(const sign of [-1,1]) for(const span of [.08,1,100]){
    const origin=[0,0,0],up=[0,1,0],wrist=[sign*.8*span,0,0];
    const panel=[[sign*.48*span,0,0]];
    const shift=wristClearance(panel,origin,wrist,up,span,origin);
    assert.ok(shift[0]*sign<0 && shift[1]>0 && Math.hypot(...shift)<=.235*span);
    assert.deepEqual(wristClearance(panel,origin,[span,0,0],up,span,origin),origin);
    assert.deepEqual(wristClearance([origin],origin,wrist,up,span,origin),origin);
    assert.deepEqual(wristClearance(panel,origin,null,up,span,origin),origin);
    const head=[0,span*.25,0];
    assert.deepEqual(wristClearance(panel,origin,wrist,up,span,head),head);
  }
});

//#GPT: Small caps remain anchored at moderate arm elevation.
test('early sliding only applies to long shells', async()=>{
  const {slideFactor}=await import('../wear_head_fit.mjs');
  assert.equal(slideFactor(.59,false),0);
  assert.ok(slideFactor(.59,true) > .6);
  assert.equal(slideFactor(1,true),1);
  assert.equal(slideFactor(-1,true),0);
});

//#GPT: A compact cap clears the upper arm in crossed poses, without a permanent rest offset.
test('short caps compensate inward roll on either side and track body scale',async()=>{
  const {seatCap}=await import('../wear_head_fit.mjs');
  for(const sign of [-1,1]) for(const span of [.08,1,100]) {
    const side=[sign,0,0], inward=[-sign,0,0], up=[0,1,0], origin=[0,0,0];
    const move=(arm,rolled)=>seatCap([],()=>[],origin,span,origin,side,arm,rolled,up);
    assert.deepEqual(move(side,up),origin);
    assert.deepEqual(move(inward,side),origin);
    assert.deepEqual(move(side,inward),origin);
    assert.ok(Math.abs(move(inward,inward)[0]/span-.19*sign)<1e-8);
  }
});

//#GPT: Raise the cap over a broad support. A lone stud or empty cell is not a contact.
test('compact shell clears chest hardware without an unconditional lift',async()=>{
  const {seatCap}=await import('../wear_head_fit.mjs');
  const cap=Array.from({length:14},(_,i)=>[0,0,i*.05]);
  const support=cap.map(([x,y,z])=>[.03,.07,z]);
  const lift=points=>seatCap(cap,()=>points,[0,0,0],1,[0,0,0],[1,0,0],[1,0,0],[0,1,0],[0,1,0]);
  assert.ok(lift(support)[1]>.05);
  assert.deepEqual(lift([]),[0,0,0]);
});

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

//#GPT: The added collar correction must stop at the seat limit and release without a hull.
test('collar slide keeps the previous correction and limits the additional shift', async()=>{
  const {collarSlide}=await import('../wear_head_fit.mjs');
  for(const s of [-1,1]){
    const axis=[.8*s,.6,0], row=d=>Array.from({length:16},(_,i)=>[axis[0]*d,axis[1]*d,i*.11]);
    const shift=d=>axis.map(v=>v*d), run=(h,d)=>collarSlide(row(0),h,[0,0,0],1,shift(d),[s,0,0],[0,1,0]);
    assert.equal(Math.hypot(...run([],0)),0);
    assert.deepEqual(run(row(.4),.25),shift(.25));
    assert.ok(Math.abs(Math.hypot(...run(row(.4),.10))-.14)<1e-8);
  }
});

//#GPT: Local pressure must not cross over to the opposite shoulder.
test('mail relief tapers along and around the axis', async()=>{
  const {fittedPoint}=await import('../wear_plate_fit.mjs');
  const fields=[{center:[0,0,0],axis:[0,0,1],shift:[0,0,.05],gain:[0,0,0],side:0,radius:1,limits:[-2,-1,1,2]}];
  assert.deepEqual(fittedPoint([0,0,0],fields),[0,0,.05]);
  assert.deepEqual(fittedPoint([1,0,0],fields),[1,0,0]);
  assert.ok(Math.abs(fittedPoint([.85,0,0],fields)[2]-.025)<1e-8);
  assert.deepEqual(fittedPoint([0,0,2],fields),[0,0,2]);
});
