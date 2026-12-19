// Run from the repository root with two skinned GLBs (base, reference).
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const esbuild=require(path.resolve('tool/web/front/node_modules/esbuild'))
const mod={exports:{}}
const build=esbuild.buildSync({
  stdin:{contents:"export * from './glb';export * from './convert';export * from './rig'",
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
  assert.equal(bake(a,fit,0),a)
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
    assert.equal(dst.indices,src.indices)
    for(const k of ['TEXCOORD_0','WEIGHTS_0','JOINTS_0']) assert.equal(dst.attributes[k],src.attributes[k])
    const offset=morph.read(target.POSITION,3)
    const p0=input.read(src.attributes.POSITION,3),p1=output.read(dst.attributes.POSITION,3)
    for(let i=0;i<p0.length;i++) assert.ok(Math.abs(p0[i]+offset[i]-p1[i])<1e-5*Math.max(1,Math.abs(p1[i])))
  }
  console.log('Auto fit OK',fit.vertices,'vertices,',fit.shifts.length,'joints,',fit.clips.length,'clips')
}
test(source,goal)
