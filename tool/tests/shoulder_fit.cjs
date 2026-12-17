const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const src = fs.readFileSync(path.join(__dirname, '../shoulder_fit.js'), 'utf8');
const { measuredSkin, pauldronEnvelope, shoulderCrown, shoulderAngle, upperArmSupport, shoulderPlateShare } =
  new Function('inArcs',src + '\nreturn { measuredSkin, pauldronEnvelope, shoulderCrown, shoulderAngle, upperArmSupport, shoulderPlateShare };')((arcs,a)=>arcs.some(([lo,hi])=>lo<=a && a<=hi));

test('preview pressure is excluded and worn pressure is applied once, in display order', () => {
  const restPos = Float32Array.of(1,2,3,4,5,6);
  const o = {userData:{restPos, pressed:true}};
  const sample = () => measuredSkin(o, [[1,0,0],[0,2,0]], (mask,x) => x === 1 ? mask : null);
  assert.deepEqual(sample(), Float32Array.of(2,2,3,4,5,6));
  assert.deepEqual(sample(), sample());
  assert.equal(measuredSkin(o, []), restPos);
  assert.equal(restPos[0], 1);
  o.userData.pressed = false;
  assert.equal(measuredSkin(o, []), null);
});

test('shoulder envelope clears the source profile, wraps the seam and respects an outer wall', () => {
  const inner = Array.from({length:40}, () => Array(72).fill(1));
  inner[12][0] = 1.4;
  const P = {inner, R:1, ceil:()=>null};
  const grid = pauldronEnvelope(P);
  assert.equal(inner[12][1],1);
  assert.ok(grid[12][1] > 1.3);
  assert.ok(Math.abs(grid[12][1] - grid[12][71]) < 1e-10);
  grid.forEach((row,i)=>row.forEach((r,j)=>assert.ok(r>=inner[i][j] && Number.isFinite(r))));
  const wall = inner.map(row=>row.map(()=>Infinity));
  wall[12][1] = 1.02;
  assert.equal(pauldronEnvelope({...P,ceil:()=>wall})[12][1],1);
});

test('only the first plate gets a crown, scaled to the wearer', () => {
  assert.equal(shoulderCrown(0,0,1,4,2,1),0);
  assert.equal(shoulderCrown(.4,0,1,4,2,1),0);
  assert.equal(shoulderCrown(.2,0,1,4,2,2),.3);
  assert.equal(shoulderCrown(.5,0,1,1,1,1),.15);
});

test('rounded corners keep the opposite sides symmetric and do not narrow full rings', () => {
  const arc = [-2,2,false];
  assert.ok(shoulderAngle(-2,arc,0,.4)>-2);
  assert.equal(shoulderAngle(-2,arc,0,.4),-shoulderAngle(2,arc,1,.4));
  assert.equal(shoulderAngle(-2,arc,.5,.4),-2);
  assert.equal(shoulderAngle(-2,[-2,2,true],0,.4),-2);
});

//#GPT: Exercise all slider positions, including single plates and guard-specific weights.
test('plate weights are bounded, ordered and continuous across the default setting', () => {
  for (const guarded of [0,1,2]) for (let n=1;n<=12;n++) {
    const last = Array(n).fill(0);
    for (let s=0;s<=100;s++) {
      let prev = 0;
      for (let k=0;k<n;k++) {
        const x = shoulderPlateShare(s/100,k,n,guarded);
        assert.ok(x>=prev && x<=1 && x>=last[k] && x-last[k]<.03);
        if (s===0 || s===100 || n===1) assert.equal(x,s/100);
        if (k) assert.ok(x-prev<=.250001);
        prev = last[k] = x;
      }
    }
  }
  for (const guard of [0,1,2]) {
    const weights = [0,1,2,3].map(k=>Math.round(100*shoulderPlateShare(.7,k,4,guard)));
    assert.deepEqual(weights,[[20,40,60,80],[20,45,70,95],[80,85,90,95]][guard]);
  }
});

const T = require(require.resolve('three',{paths:[path.join(__dirname,'../web/front')]}));
test('only contact on the matching arm in the covered arc drives the stack', () => {
  const arm={}, other={};
  const attr = values=>({count:1,getComponent:(_,k)=>values[k]});
  const mesh={skeleton:{bones:[arm,other]},matrixWorld:new T.Matrix4(),geometry:{attributes:{
    position:new T.Float32BufferAttribute([1,.25,0],3),
    skinIndex:attr([0,1,0,0]),skinWeight:attr([.1,.9,0,0])
  }}};
  const limb={a:new T.Vector3(),len:1,u:new T.Vector3(0,1,0),angOf:p=>Math.atan2(p.z,p.x)};
  const sh={limb,ta:-.5,tb:.3,arcs:[[-1,1]],r:()=>1.1};
  const check=(bone,change={},outer=false)=>upperArmSupport(
    [{on:true,piece:'rerebrace',meshes:[mesh],...change}],bone,()=>outer,sh);
  assert.equal(check(other),1);
  assert.ok(!check(arm) && !check({}) && !check(null));
  assert.ok(!check(other,{on:false}) && !check(other,{piece:'bracer'}) && !check(other,{},true));
  mesh.matrixWorld.makeTranslation(.2,0,0);
  assert.equal(check(other),2);
  mesh.matrixWorld.makeTranslation(0,.3,0);
  assert.equal(check(other),0);
  mesh.matrixWorld.makeTranslation(-2,0,0);
  assert.equal(check(other),0);
});

//#GPT: Protect the joint, user overrides and clearance limits.
const {shoulderLapShare,shoulderSpan,shoulderStart} = new Function(src +
  '\nreturn {shoulderLapShare,shoulderSpan,shoulderStart};')();
test('the buried edge follows the previous plate and the exposed rim stays rigid', () => {
  for (const [a,b] of [[0,0],[.2,.4],[.45,.7],[.9,1]]) {
    assert.equal(shoulderLapShare(a,b,0),a);
    let last = a;
    for (let i=0;i<100;i++) {
      const w=shoulderLapShare(a,b,i/100);
      assert.ok(w>=last-1e-12 && w<=b+1e-12);
      if (i>=52) assert.ok(Math.abs(w-b)<1e-12);
      last=w;
    }
  }
});
test('cap limits keep full rings and manual spans unchanged', () => {
  assert.equal(shoulderSpan(360,1,true,true),360);
  assert.equal(shoulderSpan(240,.95,false,true),240);
  assert.equal(shoulderSpan(150,.95,true,false),150);
  assert.equal(shoulderSpan(240,.9,true,false),168);
  assert.equal(shoulderSpan(240,.15,true,true),180);
  assert.equal(shoulderSpan(240,.15,true,false),200);
  assert.equal(shoulderStart(-.53,.27,.9,.45),-.53);
  assert.equal(shoulderStart(-.1,.27,.1,.45),-.1);
  assert.ok(shoulderStart(-.53,.27,.1,.45)>-.3);
  assert.ok(shoulderStart(-.6,-.3,.1,.1)<=-.44);
});
test('shoulder clearance samples only relevant layers and respects the ceiling', () => {
  const solve = new Function('VERT_KIND','inArcs','castAll','kindOfHit','TAU',src+'\nreturn shoulderLayerFloor;')(
    [[1,'cuirass']],()=>true,()=>[{distance:1.28,kind:'cuirass'},{distance:1.3,kind:'helmet'}],h=>h.kind,2*Math.PI);
  const P={R:1,inner:[[1,1],[1,1]],ts:[0,1],NA:2,t0:0,t1:1,limb:{axis:()=>0,out:()=>0},
    ceil:()=>[[1,Infinity],[Infinity,Infinity]]};
  solve(P,[],2,1,.25,0);
  assert.equal(P.inner[0][0],1);
  assert.ok(Math.abs(P.inner[0][1]-1.08)<1e-8);
  assert.equal(P.inner[1][0],1.22);
});
