const {test}=require('node:test');
const assert=require('node:assert/strict');

//#GPT: Contact samples use the same local frame, taper and side as the Godot clearance profile.
test('turn only the bent leg, independent of character scale and yaw',async()=>{
  const {thighTurn}=await import('../wear_thigh_fit.mjs');
  const {Q}=await import('../anim_fix_core.mjs');
  for(const size of [.1,1,2]) {
    const rest=[0,-size,0], side=[1,0,0], q=[0,0,0,1];
    const bend=a=>[0,-size*Math.cos(a),size*Math.sin(a)];
    for(const a of [-1,0,.8,1.05]) assert.equal(Math.hypot(...thighTurn(rest,bend(a),q,side,.024)),0);
    const v=thighTurn(rest,bend(1.5),q,side,.024);
    assert.ok(Math.abs(Math.hypot(...v)-.024)<1e-8);
    const yaw=[0,Math.sin(.6),0,Math.cos(.6)];
    const turned=thighTurn(rest,Q.rot(yaw,bend(1.5)),yaw,Q.rot(yaw,side),.024);
    Q.rot(yaw,v).forEach((x,i)=>assert.ok(Math.abs(x-turned[i])<1e-7));
  }
});

//#GPT: Do not pivot the leading leg away from its own cloth on a backward stride.
test('pelvic relief distinguishes a stride, landing and raised knee',async()=>{
  const {pelvicRelief}=await import('../wear_thigh_fit.mjs');
  const {Q}=await import('../anim_fix_core.mjs');
  const side=[1,0,0],q=[0,0,0,1],limit=.024;
  const up=a=>[0,-Math.cos(a),Math.sin(a)];
  const legs=[up(-.6),up(0)];
  const stride=pelvicRelief(legs,q,side,limit);
  assert.ok(Math.hypot(...stride[0])>0);
  for(const turn of stride) assert.ok(Math.abs(Math.hypot(...turn)-limit)<1e-8);
  const partial=pelvicRelief([up(-.6),up(.1)],q,side,limit);
  assert.ok(Math.hypot(...partial[0])>0 && Math.hypot(...partial[0])<limit);
  for(const pair of [[up(0),up(0)],[up(1.3),up(-.65)]])
    assert.ok(pelvicRelief(pair,q,side,limit).every(v=>Math.hypot(...v)===0));
  const wide=[[.6,-.8,0],[-.6,-.8,0]];
  const turns=pelvicRelief(wide,q,side,limit);
  assert.ok(turns[0][2]*turns[1][2]<0);
  const yaw=[0,Math.sin(.6),0,Math.cos(.6)];
  const rotated=pelvicRelief(wide.map(x=>Q.rot(yaw,x)),yaw,Q.rot(yaw,side),limit);
  turns.forEach((v,i)=>Q.rot(yaw,v).forEach((x,j)=>assert.ok(Math.abs(rotated[i][j]-x)<1e-7)));
});

test('roll preserves old tracks when timing differs or no contact is present',async()=>{
  const {hingeTracks}=await import('../wear_plate_fit.mjs');
  const base={fps:30,start:0,offsets:[[[1,0,0],[0,0,0]]]};
  const raw={...base,hinges:[[[1,2,3,0,.1,0],[1,2,3,0,0,0]]]};
  const result=hingeTracks({walk:base,other:base,rest:base},{walk:raw,other:{...raw,fps:24},rest:base});
  assert.equal(result.other,base);
  assert.equal(result.rest,base);
  assert.deepEqual(result.walk.hinges[0][0].slice(0,3),[1,2,3]);
  assert.ok(result.walk.hinges[0][0][4] < .1);
  assert.deepEqual(result.walk.offsets[0][1],[0,0,0]);
});

test('apply shell shape once on the collision copy',async()=>{
  const {fittedPoint}=await import('../wear_plate_fit.mjs');
  const field={center:[1,2,0],axis:[0,1,0],side:1,gain:[0,0,.1],shift:[-.1,.2,0],limits:[-2,-1,1,2]};
  const p=[1,2,3];
  assert.deepEqual(fittedPoint(p,[field]),[.9,2.2,3.3]);
  assert.deepEqual(p,[1,2,3]);
  assert.deepEqual(fittedPoint([-1,2,3],[field]),[-1,2,3]);
  assert.deepEqual(fittedPoint([1,0,3],[field]),[1,0,3]);
  assert.deepEqual(fittedPoint([1,.5,3],[field]),[.95,.6,3.15]);
});

test('sample clavicle-led vertices but skip low torso',async()=>{
  const {collarSamples}=await import('../wear_plate_fit.mjs');
  assert.deepEqual(collarSamples([{pos:[0,.2,0,0,.95,0]},{pos:[0,1.1,0]}],1,.2),[[0,1],[1,0]]);
});

test('the inner shoulder edge lifts symmetrically only on contact',async()=>{
  const {crownTurn}=await import('../wear_plate_fit.mjs');
  const up=[0,1,0], zero=[0,0,0];
  for(const size of [.08,1,10]) for(const sign of [-1,1]){
    const side=[sign,0,0], arm=[0,0,1], lift=[0,size*.1,0];
    const turn=crownTurn(arm,side,up,lift,size);
    assert.ok(turn[2]*sign<0 && Math.hypot(...turn)<=.12);
    assert.equal(Math.hypot(...crownTurn(arm,side,up,zero,size)),0);
    assert.equal(Math.hypot(...crownTurn(side,side,up,lift,size)),0);
  }
});
