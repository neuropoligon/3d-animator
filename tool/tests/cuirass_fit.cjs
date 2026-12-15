const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const T = require(require.resolve('three',{paths:[path.join(__dirname,'../web/front')]}));
const code = fs.readFileSync(path.join(__dirname,'../cuirass_fit.js'),'utf8');
const FRONT = new T.Vector3(0,0,1);
class Limb {
  constructor(a,b) { this.a=a; this.b=b; }
  axis(t) { return this.a.clone().lerp(this.b,t); }
  out() { return FRONT.clone(); }
  angOf() { return 0; }
}
const limb = new Limb(new T.Vector3(),new T.Vector3(0,.3,0));
const median = xs => xs.sort((a,b)=>a-b)[Math.floor(xs.length/2)];
const load = hits => new Function('Limb','FRONT','HEIGHT','median','castAll','skinOf',
  code+'\nreturn {cuirassAxis,torsoOutside};')(Limb,FRONT,1,median,()=>hits,h=>h.arm?1:0);

test('waist centre follows the dress even when both walls lie in front of the spine',()=>{
  const {cuirassAxis} = load([{distance:.221},{distance:.323},{distance:.36,arm:true}]);
  const fitted = cuirassAxis(limb);
  assert.ok(Math.abs(fitted.a.z-.052)<1e-8);
  assert.equal(fitted.b.z,fitted.a.z);
  assert.equal(limb.a.z,0);
});
test('centred or incomplete sections keep the original torso axis',()=>{
  for (const hits of [[.16,.28],[.29],[],[.33,.4]]) {
    assert.equal(load(hits.map(distance=>({distance}))).cuirassAxis(limb),limb);
  }
});
test('torso follows adjacent layers but stops at a detached surface or an arm',()=>{
  const first={distance:.05}, outer={distance:.073};
  for (const next of [{distance:.14},{distance:.085,arm:true}]) {
    const {torsoOutside}=load([first,outer,next,{distance:.16}]);
    assert.equal(torsoOutside(null,null,first,['Arm']),outer);
  }
});
