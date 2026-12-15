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

//#GPT: Regression cases for an inverted shirt fold and a ridge between strap rows.
test('folds follow the nearby band, distant vertices retain their normal',()=>{
  const normal=new Function('MM',code+'\nreturn shoulderPressNormal;')(x=>x/1000);
  const c=new T.Vector3(), band=[{c,points:[c],n:FRONT}];
  const q={W:new T.Vector3(0,0,-.005),n:FRONT.clone().negate()};
  assert.equal(normal(q,band,.01),FRONT);
  q.W.z=-.1;
  assert.equal(normal(q,band,.01),q.n);
});
test('a ridge between rows raises both rows and their centre anchors',()=>{
  const cast=(g,p)=>g && p.x===.5 && p.y===0 ? {distance:p.z-.008} : null;
  const seat=new Function('V3','castOn','bodyGeo','MM',code+'\nreturn seatShoulderBand;')(
    T.Vector3,cast,null,x=>x/1000);
  const rows=[0,1].map(x=>{
    const points=[-1,0,1].map(y=>new T.Vector3(x,y,0));
    return {points,c:points[1],n:FRONT};
  });
  seat(rows,{},.004);
  for(const row of rows) for(const p of row.points) assert.ok(Math.abs(p.z-.010)<1e-7);
});

test('shoulder rays pass through hair but keep the closest shoulder',()=>{
  const hair={head:.8}, shoulder={head:.03};
  const hit=new Function('castOn','castAll','skinOf','bodyGeo',code+'\nreturn shoulderHit;')(
    ()=>hair,()=>[hair,shoulder,{}],h=>h.head,{});
  assert.equal(hit(null,null,.1),shoulder);
});
