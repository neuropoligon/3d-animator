// node tool/tests/check_ground_preview.cjs <base1.glb> <base0.glb>
// Use the actual hook, GLTFLoader, associations and mixer without a WebGL context.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const front=path.resolve('tool/web/front'),es=require(front+'/node_modules/esbuild')
const mod={exports:{}}
let stop
const code=es.buildSync({
  stdin:{contents:`export * from './convert';export * from './glb';export * from './useFitPreview'
    export {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js'
    export {AnimationMixer} from 'three'`,resolveDir:front+'/src/autoFit'},
  external:['react'],platform:'node',bundle:true,format:'cjs',write:false
}).outputFiles[0].text
new Function('module','require',code)(mod,id=>id==='react'?{
  useRef:current=>({current}),useEffect:f=>{stop=f()}
}:require(id))
const {Glb,convert,bake,morphFile,GLTFLoader,AnimationMixer,useFitPreview}=mod.exports
const load=name=>Uint8Array.from(fs.readFileSync(name)).buffer
async function scene(bytes){
 const g=new Glb(bytes)
 for(const mesh of g.doc.meshes)for(const p of mesh.primitives)delete p.material
 delete g.doc.materials;delete g.doc.images;delete g.doc.textures
 return new GLTFLoader().parseAsync(g.pack(),'')
}

//#GPT: sample a paused frame, scrub and change the morph in place. The
// loaded preview's joint transforms must match the standalone export.
async function test(){
 const [src,target]=process.argv.slice(2).map(load)
 const fit=convert(src,target)
 assert.equal(fit.demo,true)
 const live=await scene(fit.model),ctx={current:{fitScene:live}}
 const baked=await Promise.all([0,.5,1].map(t=>scene(bake(src,fit,t))))
 const neutral=new Glb(morphFile(fit))
 assert.ok(neutral.doc.meshes[0].extras.targetNames.includes(fit.key))
 assert.ok(!neutral.doc.animations.some(c=>c.extras?.sf3dDemo))
 for(let i=0;i<4;i++){
   const state={fit,clip:i,paused:true,value:0,seek:0}
   const clip=live.animations[i],duration=clip.duration
   const mixers=[]
   const ref=baked.map(g=>{
     const mixer=new AnimationMixer(g.scene),a=mixer.clipAction(g.animations[i]).play()
     mixers.push(mixer)
     return time=>{a.time=time;mixer.update(0);g.scene.updateMatrixWorld(true);return g.scene}
   })
   useFitPreview(ctx,live,state)
   let drift=0
   for(const k of [0,2,1,0,1,2])for(const u of [.25,.5,.75,0]){
     state.seek=duration*u/(duration-1e-6);state.value=k*.5
     ctx.current.animateRig()
     live.scene.updateMatrixWorld(true)
     const compare=ref[k](u*duration)
     let checked=0
     live.scene.traverse(n=>{
       if(!n.isBone || !/(Hips|UpLeg|Leg|Foot|ToeBase)$/.test(n.name))return
       const other=compare.getObjectByName(n.name)
       for(let j=0;j<16;j++)drift=Math.max(drift,Math.abs(n.matrixWorld.elements[j]-other.matrixWorld.elements[j]))
       checked++
     })
     assert.equal(checked,9)
   }
   stop()
   for(const mixer of mixers)mixer.stopAllAction()
   console.log(clip.name,'max matrix difference',drift)
   assert.ok(drift<.0001)
 }
}
test().catch(e=>{console.error(e);process.exitCode=1})
