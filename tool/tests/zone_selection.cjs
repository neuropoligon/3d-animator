const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const local=require('node:module').createRequire(path.resolve(__dirname,'../web/front/package.json'));
const T=local('three'),ts=local('typescript');
const source=fs.readFileSync(path.resolve(__dirname,'../web/front/src/screens/zoneSelection.ts'),'utf8');
const lib={};
Function('exports','require',ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(lib,local);

function part(points,faces){
  const pos=new T.Float32BufferAttribute(points.flat(),3);
  const geo=new T.BufferGeometry().setAttribute('position',pos).setIndex(faces);
  geo.computeVertexNormals();
  return {mesh:new T.Mesh(geo),pos,labels:new Uint8Array(pos.count)};
}

test('connected triangles include UV twins but stop at a perpendicular flange',()=>{
  const s=part([[0,0,0],[1,0,0],[0,1,0],[1,0,0],[1,1,0],[0,1,0],[1,1,1]],
    [0,1,2,3,4,5,3,6,4]);
  const grow=lib.reliefLookup(s);
  assert.deepEqual(grow(0,new T.Vector3(),5,24),new Set([0,1,2,3,4,5]));
  assert.equal(grow(0,new T.Vector3(),.4,24).has(4),false);
});

test('angle limit separates a shallow bevel from a flat face',()=>{
  const s=part([[0,0,0],[1,0,0],[0,1,0],[1,1,.4]],[0,1,2,1,3,2]);
  const grow=lib.reliefLookup(s);
  assert.equal(grow(0,new T.Vector3(),5,10).size,3);
  assert.equal(grow(0,new T.Vector3(),5,40).size,4);
});

test('matching topology maps offset twins by index',()=>{
  const a=part([[1,0,0],[1,1,0],[2,1,0]],[0,1,2]);
  const b=part([[-1.2,0,0],[-1.2,1,0],[-2.2,1,0]],[0,2,1]);
  const match=lib.mirrorLookup([a,b]);
  assert.deepEqual(match(a,1),[b,1]);
  assert.deepEqual(match(b,1),[a,1]);
});

test('one-piece mirror ignores missing and back-facing targets',()=>{
  const s=part([[1,0,0],[1,1,0],[2,1,0],[-1,0,0],[-1,1,0],[-2.5,1,0]],
    [0,1,2,3,5,4]);
  const match=lib.mirrorLookup([s]);
  assert.deepEqual(match(s,0),[s,3]);
  assert.equal(match(s,2),undefined);
  s.mesh.geometry.attributes.normal.setXYZ(3,0,0,1);
  assert.equal(match(s,0),undefined);
});
