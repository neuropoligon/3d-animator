// Run from the project root with GLBs imported from the Mixamo samples.
// First argument: reduced rig. Optional arguments: fitted GLBs to inspect.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const esbuild=require(path.resolve('tool/web/front/node_modules/esbuild'))
const mod={exports:{}}
const build=esbuild.buildSync({
  stdin:{contents:"export * from './glb';export * from './handRig'",
    resolveDir:path.resolve('tool/web/front/src/autoFit')},
  platform:'node',bundle:true,format:'cjs',write:false
})
new Function('module','require',build.outputFiles[0].text)(mod,require)
const {Glb,completeHands}=mod.exports
const load=file=>Uint8Array.from(fs.readFileSync(file)).buffer
const [src,...rest]=process.argv.slice(2)

//#GPT: ensure added digits actually drive the skin and both actions,
// without duplicate joint names, broken rest binds or overlapping channels.
function check(bytes) {
  const g=new Glb(bytes),doc=g.doc
  assert.equal(completeHands(bytes),bytes)
  const skin=doc.skins[0],ib=g.read(skin.inverseBindMatrices,16)
  const attr=doc.meshes[0].primitives[0].attributes
  const indices=g.components(attr.JOINTS_0),weight=g.components(attr.WEIGHTS_0)
  const used=new Set()
  for(let i=0;i<indices.length;i+=4) {
    let sum=0
    for(let k=i;k<i+4;k++) {
      assert.ok(indices[k]<skin.joints.length && weight[k]>=0)
      sum+=weight[k]
      if(weight[k]>.2) used.add(skin.joints[indices[k]])
    }
    assert.ok(Math.abs(sum-1)<.00001)
  }
  const clips=['Fist','Grip'].map(name=>doc.animations.find(a=>a.name===name))
  const names=doc.nodes.map(n=>n.name)
  const id=name=>{
    const i=names.indexOf(name)
    assert.ok(i>=0 && names.lastIndexOf(name)===i,name)
    return i
  }
  const matrix=g.parts()[0].matrix
  for(const side of ['Left','Right']) {
    const wrist=id('mixamorig'+side+'Hand')
    const socket=id('SF3D_Grip_'+side)
    assert.equal(g.parent[socket],wrist)
    assert.ok(doc.nodes[socket].extras.radius>0)
    for(const f of ['Thumb','Index','Middle','Ring','Pinky']) {
      let parent=wrist
      for(let j=1;j<=3;j++) {
        const node=id('mixamorig'+side+'Hand'+f+j),index=skin.joints.indexOf(node)
        assert.equal(g.parent[node],parent)
        assert.ok(index>=0 && used.has(node),names[node])
        const bind=g.world[node].clone().multiply(matrix.clone().fromArray(ib,index*16))
        bind.elements.forEach((v,k)=>assert.ok(Math.abs(v-matrix.elements[k])<.00005))
        for(const clip of clips) {
          const channels=clip.channels.filter(c=>c.target.node===node && c.target.path==='rotation')
          assert.equal(channels.length,1)
          const keys=g.read(clip.samplers[channels[0].sampler].output,4)
          assert.ok(keys.length>=24)
          for(let k=0;k<keys.length;k+=4)
            assert.ok(Math.abs(Math.hypot(...keys.subarray(k,k+4))-1)<.00001)
        }
        parent=node
      }
    }
  }
  console.log('Finger rig OK',skin.joints.length,doc.animations.map(a=>a.name).join(' '))
}
const base=load(src),expanded=completeHands(base)
assert.notEqual(base,expanded)
assert.deepEqual(new Glb(base).parts()[0].indices,new Glb(expanded).parts()[0].indices)
check(expanded)
for(const file of rest) check(load(file))
