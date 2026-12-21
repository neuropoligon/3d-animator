// Run from the repository root with two skinned GLBs (base, reference).
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const esbuild=require(path.resolve('tool/web/front/node_modules/esbuild'))
const mod={exports:{}}
const build=esbuild.buildSync({
  stdin:{contents:"export * from './glb';export * from './convert';export * from './rig';export * from './slits'",
    resolveDir:path.resolve('tool/web/front/src/autoFit')},
  platform:'node',bundle:true,format:'cjs',write:false
})
new Function('module','require',build.outputFiles[0].text)(mod,require)
const {Glb,checkRig,convert,bake}=mod.exports
const load=file=>Uint8Array.from(fs.readFileSync(file)).buffer
const [source,goal]=process.argv.slice(2).map(load)

//#GPT: exercise the exact browser path on arbitrary rig pairs, including
// rejecting a detached armature on either side before surface matching.
function test(a,b) {
  const input=new Glb(a)
  checkRig(input)
  const missing=new Glb(a)
  delete missing.doc.skins
  assert.throws(()=>convert(missing.pack(),b),/a_rig/)
  assert.throws(()=>convert(b,missing.pack()),/b_rig/)
  const fit=convert(a,b)
  assert.equal(fit.folds,0)
  assert.ok(Number.isInteger(fit.creases) && fit.creases>=0)
  assert.ok(fit.size.every(v=>Number.isFinite(v) && v<3*fit.a[0]),'unbounded projection')
  if(process.env.SF3D_CHECK_CREASES==='1') assert.equal(fit.creases,0)
  for(const s of Object.values(fit.ratios)) assert.ok(s>=.72 && s<=1.18)
  if(!fit.fingers && !fit.demo) assert.equal(bake(a,fit,0),a)
  const zero=new Glb(bake(a,fit,0))
  const morph=new Glb(fit.model)
  const output=new Glb(bake(a,fit,1))
  assert.equal(output.doc.animations?.length,input.doc.animations?.length)
  assert.equal(output.doc.skins.length,input.doc.skins.length)
  // Bind offsets must preserve the whole rest transform, including the
  // rotation from Blender's Z-up mesh to Mixamo's Y-up joint hierarchy.
  for(const [k,skin] of input.doc.skins.entries()) {
    const before=input.read(skin.inverseBindMatrices,16)
    const after=output.read(output.doc.skins[k].inverseBindMatrices,16)
    for(const [i,id] of skin.joints.entries()) {
      const rest=(g,inv)=>g.world[id].clone().multiply(g.world[id].clone().fromArray(inv,i*16)).elements
      const a=rest(input,before),b=rest(output,after)
      a.forEach((v,j)=>assert.ok(Math.abs(v-b[j])<1e-5*Math.max(1,Math.abs(v)), 'bind drift at '+id))
    }
  }
  for(const s of fit.shifts) {
    const orig=input.world[s.node].elements
    const mapped=output.world[s.node].elements
    for(let i=0;i<3;i++) assert.ok(Math.abs(mapped[12+i]-orig[12+i]-s.world[i])<1e-5)
  }
  for(const {mesh,part} of input.parts()) {
    const src=input.doc.meshes[mesh].primitives[part]
    const dst=output.doc.meshes[mesh].primitives[part]
    const live=morph.doc.meshes[mesh]
    const target=live.primitives[part].targets.at(-1)
    assert.equal(live.extras.targetNames.at(-1),fit.key)
    assert.equal(live.weights.at(-1),0)
    if(!fit.patches || dst.indices===src.indices) assert.equal(dst.indices,src.indices)
    else {
      const after=output.read(dst.indices,1,true)
      const before=src.indices===undefined?Uint32Array.from({length:input.doc.accessors[src.attributes.POSITION].count},(_,i)=>i):input.read(src.indices,1,true)
      assert.deepEqual(after.subarray(0,before.length),before)
      assert.deepEqual(morph.read(live.primitives[part].indices,1,true),after)
    }
    assert.equal(dst.attributes.TEXCOORD_0,src.attributes.TEXCOORD_0)
    if(src.attributes.WEIGHTS_0!==dst.attributes.WEIGHTS_0) {
      assert.ok(fit.fingers>0)
      const weights=output.components(dst.attributes.WEIGHTS_0)
      const ids=output.components(dst.attributes.JOINTS_0)
      const skin=input.doc.skins[input.doc.nodes.find(n=>n.mesh===mesh).skin]
      const raw=input.components(src.attributes.WEIGHTS_0),joints=input.components(src.attributes.JOINTS_0)
      for(const field of ['WEIGHTS_0','JOINTS_0']) {
        const baked=output.components(dst.attributes[field])
        for(const ref of [morph,zero]) assert.deepEqual(baked,ref.components(ref.doc.meshes[mesh].primitives[part].attributes[field]))
      }
      for(let i=0;i<weights.length;i+=4) {
        const row=weights.subarray(i,i+4)
        assert.ok(row.every(w=>w>=0 && w<=1) && Math.abs(row.reduce((x,y)=>x+y,0)-1)<1e-5)
        for(let k=i;k<i+4;k++) {
          assert.ok(ids[k]<skin.joints.length)
          if(!input.doc.accessors[src.attributes.WEIGHTS_0].normalized && (weights[k]!==raw[k] || ids[k]!==joints[k])) {
            for(const [id,w] of [[ids[k],weights[k]],[joints[k],raw[k]]]) if(w)
              assert.match(input.doc.nodes[skin.joints[id]].name,/hand|wrist|index|thumb|ring|pinky|middle|little|finger/i)
          }
        }
      }
    } else assert.equal(dst.attributes.JOINTS_0,src.attributes.JOINTS_0)
    const offset=morph.read(target.POSITION,3)
    const p0=input.read(src.attributes.POSITION,3),p1=output.read(dst.attributes.POSITION,3)
    for(let i=0;i<p0.length;i++) assert.ok(Math.abs(p0[i]+offset[i]-p1[i])<1e-5*Math.max(1,Math.abs(p1[i])))
  }
  console.log('Auto fit OK',fit.vertices,'vertices,',fit.shifts.length,'joints,',fit.clips.length,'clips',fit.fingers,'corrected',fit.creases,'creases',fit.patches,'patches')
}
//#GPT: a narrow open slit can be patched without changing vertices.
// The same boundary at the mouth, and wide holes, must remain open.
function holes() {
  const shape={local:p=>p,frame:{arm:{x:.13},head:{y:.88,z:0}}}
  const indices=Uint32Array.from([0,1,3,1,2,3,2,0,3])
  function count(y,width){
    const points=Float32Array.from([0,y,.04,.012,y,.04,.005,y+width,.04,0,y,.03])
    return mod.exports.slitPatches({points,indices},shape)
  }
  const slit=count(.32,.0005)
  assert.equal(slit.closed,1)
  assert.deepEqual(slit.patches.slice(0,3),slit.patches.slice(3).reverse())
  assert.equal(count(.88,.0005).closed,0)
  assert.equal(count(.32,.008).closed,0)
}
holes()
test(source,goal)
