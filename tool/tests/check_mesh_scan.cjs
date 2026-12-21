// Run from the repository root with node tool/tests/check_mesh_scan.cjs.
const assert=require('node:assert/strict')
const path=require('node:path')
const front=path.resolve('tool/web/front')
const esbuild=require(front+'/node_modules/esbuild')
const mod={exports:{}}
new Function('module',esbuild.buildSync({entryPoints:[front+'/src/components/meshCheck.ts'],
  platform:'node',bundle:true,format:'cjs',write:false}).outputFiles[0].text)(mod)
const {scanMesh}=mod.exports
const scan=(coords,index)=>scanMesh({name:'mesh',points:Float32Array.from(coords.flat()),
  indices:index&&Uint32Array.from(index)})
const a=[0,0,0],b=[1,0,0],c=[0,1,0],d=[0,0,1]
const tet=scan([a,b,c,d],[0,2,1,0,1,3,1,2,3,0,3,2])
for(const k of ['boundary','multiple','duplicate','degenerate','winding','crossings'])assert.equal(tet[k],0,k)
// Two nonindexed triangles have a matching UV seam.
assert.equal(scan([a,b,c,b,a,d]).boundary,4)
assert.equal(scan([a,b,c,a,b,d]).winding,1)
assert.equal(scan([a,b,c,c,b,a]).duplicate,1)
assert.equal(scan([a,b,c,a,b,d,a,b,[0,0,-1]]).multiple,1)
assert.equal(scan([a,b,[.5,0,0]]).degenerate,1)
const hit=scan([a,b,c,[.1,.1,-1],[.1,.1,1],[.5,.1,0]])
assert.equal(hit.crossings,1)
assert.equal(hit.examples.length,1)
assert.equal(scan([a,b,c,[.1,.1,0],[.1,.1,1],[.5,.1,1]]).crossings,0)
assert.throws(()=>scan([a,b,c],[0,1,9]))
console.log('Mesh scan fixtures passed')
