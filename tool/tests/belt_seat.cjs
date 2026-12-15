const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const T = require(require.resolve('three',{paths:[path.join(__dirname,'../web/front')]}));
const code = fs.readFileSync(path.join(__dirname,'../belt_seat.js'),'utf8');
const V = T.Vector3, angle = Math.PI*2;
const limb = {a:new V(), u:new V(0,1,0),len:1,
  axis:y=>new V(0,y,0),out:a=>new V(Math.cos(a),0,Math.sin(a)),angOf:v=>Math.atan2(v.z,v.x)};
const value = a=>a.slice().sort((x,y)=>x-y)[Math.floor(a.length/2)];
const cylinder = radius=>new T.Mesh(new T.CylinderGeometry(radius,radius,.06,72,2,true).translate(0,.35,0));
const band = (_,meshes)=>Array.from(meshes[0].geometry.toNonIndexed().attributes.position.array);
const THREE={...T,BufferGeometry:class extends T.BufferGeometry {
  computeBoundsTree(){this.mesh=new T.Mesh(this,new T.MeshBasicMaterial({side:T.DoubleSide}));}
}};
const castOn=(g,o,d,far)=>new T.Raycaster(o,d,0,far).intersectObject(g.mesh)[0];
const layer={piece:'cuirass',item:'plate',layer:2};
const worn=new Map([['plate',{meshes:[cylinder(.13)]}]]);
const seat=Function('THREE','V3','HEIGHT','TAU','median','limbOf','bodyGeo','layerOfW','CINCHERS',
  'SOFT_KINDS','CINCH_LAYER','MM','WORN','castOn','castAll','kindOfHit','skinOf','snugRow','beltBand',
  code+';return {seatSavedBelt,beltBounds,buckleMoves}')(THREE,V,1.75,angle,value,()=>({limb}),{},w=>w.layer,
    ['belt'],['tunic'],2.5,w=>w/1000,worn,castOn,()=>[{distance:.1}],()=>null,()=>0,row=>row,band);

//#GPT: the manual arc takes priority over auto. Zero width restores a fully flexible band.
test('a fused buckle keeps its shape and leaves the opposite side flexible',()=>{
  const points=[-10,0,10,90,180].map(a=>new V(Math.sin(a*Math.PI/180),0,Math.cos(a*Math.PI/180)));
  const P=new T.Float32BufferAttribute(points.flatMap(p=>p.toArray()),3);
  const move=p=>p.clone().multiplyScalar(.02);
  const b={auto:{cx:0,cz:0,angle:0,width:36}};
  const out=seat.buckleMoves(P,points,move,b);
  for(const i of [1,2]) assert.ok(out[i].distanceTo(out[0])<1e-8);
  assert.deepEqual(out[4],move(points[4]));
  b.manual={angle:0,width:0};
  assert.deepEqual(seat.buckleMoves(P,points,move,b),points.map(move));
  b.manual={angle:170,width:30};
  assert.deepEqual(seat.buckleMoves(P,points,move,b)[0],move(points[0]));
});

//#GPT: the body is the fallback after removing the last layer. A re-equipped plate expands the belt again.
test('belt follows lower layers and keeps the separate buckle rigid',()=>{
  const belt=cylinder(.14), buckle=new T.Mesh(new T.BoxGeometry(.012,.02,.03).translate(.15,.35,0));
  const meshes=[belt,buckle], original=buckle.geometry.attributes.position.array.slice();
  assert.ok(Math.abs(seat.beltBounds({},meshes,limb)[0]-.35)<.001);
  for (const [layers,r] of [[[layer],.1312],[[{...layer,layer:3}],.1012],
    [[{...layer,piece:'bracer'}],.1012],[[{...layer,piece:'tunic'}],.1037],[[],.1012],[[{...layer,layer:5}],.1012],[[layer],.1312]]) {
    for(const m of meshes) if(m.userData.cinch0) m.geometry.attributes.position.array.set(m.userData.cinch0);
    seat.seatSavedBelt({item:{},L:3,meshes,pts:band({},meshes)},layers);
    const pos=belt.geometry.attributes.position;
    for(let i=0;i<pos.count;i++) assert.ok(Math.abs(Math.hypot(pos.getX(i),pos.getZ(i))-r)<.0003);
    const result=buckle.geometry.attributes.position.array;
    for(let i=0;i<result.length;i++) assert.ok(Math.abs(result[i]-original[i]-(result[i%3]-original[i%3]))<1e-6);
  }
});
