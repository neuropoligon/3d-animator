const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const src = fs.readFileSync(path.join(__dirname, '../shoulder_fit.js'), 'utf8');
const { measuredSkin, pauldronEnvelope, shoulderCrown, shoulderAngle } =
  new Function(src + '\nreturn { measuredSkin, pauldronEnvelope, shoulderCrown, shoulderAngle };')();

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
