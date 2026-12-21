// Run from the repository root with morph.glb, half.glb and end.glb.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const front=path.resolve('tool/web/front'),esbuild=require(front+'/node_modules/esbuild')
const mod={exports:{}}
const build=esbuild.buildSync({
  stdin:{contents:"export * from './glb';export * from './expressionFit';export * from 'three';"+
    "export {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js'",resolveDir:front+'/src/autoFit'},
  platform:'node',bundle:true,format:'cjs',write:false
})
new Function('module','require',build.outputFiles[0].text)(mod,require)
const {Glb,expressionDriver,Vector3,GLTFLoader,AnimationMixer}=mod.exports

//#GPT: test the actual loader's mappings, including primitives with sparse morphs.
async function read(file){
  const g=new Glb(Uint8Array.from(fs.readFileSync(file)).buffer)
  g.doc.materials=g.doc.materials.map(()=>({}))
  const gl=await new GLTFLoader().parseAsync(g.pack(),'')
  const meshes=new Map()
  gl.scene.traverse(m=>{
    if(!m.isSkinnedMesh)return
    const ref=gl.parser.associations.get(m)
    const key=ref.meshes+'/'+ref.primitives
    assert.ok(!meshes.has(key),key)
    meshes.set(key,m)
  })
  gl.scene.updateMatrixWorld(true)
  return {...gl,meshes,plan:g.doc.extras?.sf3dExpressions}
}

//#GPT: sample poses after skinning and check all exported clips for invalid positions.
function animate(gl){
  const mixer=new AnimationMixer(gl.scene),v=new Vector3()
  const bounds={}
  for(const clip of gl.animations){
    let bottom=Infinity,top=-Infinity
    mixer.stopAllAction()
    mixer.clipAction(clip).play()
    for(let i=0;i<16;i++){
      mixer.setTime(clip.duration*i/16)
      gl.scene.updateMatrixWorld(true)
      let floor=Infinity
      for(const m of gl.meshes.values()){
        for(const [name,index] of Object.entries(m.morphTargetDictionary||{})){
          m.morphTargetInfluences[index]=Number(i%2?name==='jawOpen':/^eyeBlink(Left|Right)$/.test(name))
        }
        for(let j=0;j<m.geometry.attributes.position.count;j++){
          m.getVertexPosition(j,v).applyMatrix4(m.matrixWorld)
          floor=Math.min(floor,v.y)
          if(!Number.isFinite(v.lengthSq()))throw Error(clip.name+' / '+i)
        }
      }
      bottom=Math.min(bottom,floor)
      top=Math.max(top,floor)
    }
    bounds[clip.name]=[bottom,top]
  }
  return bounds
}

//#GPT: a repeated or scrubbed frame must give the same facial positions as a baked GLB.
async function test(morph,half,end){
  const live=await read(morph),plan=live.plan
  assert.ok(plan?.scale>0&&plan.key)
  const driver=expressionDriver(plan)
  for(const [key,m] of live.meshes){
    driver.bind(Number(key.split('/')[0]),m.morphTargetDictionary,m.morphTargetInfluences)
  }
  for(const [t,file] of [[1,end],[.5,half]]){
    const baked=await read(file)
    assert.deepEqual(baked.animations.map(a=>a.name),live.animations.map(a=>a.name))
    const a=new Vector3(),b=new Vector3()
    let max=0
    for(const channel of ['jawOpen','jawExpress','eyeBlinkLeft','eyeBlinkRight']){
      driver.restore()
      let found=false
      for(const [key,m] of live.meshes){
        const copy=baked.meshes.get(key)
        for(const obj of [copy,m]){
          if(!obj.morphTargetInfluences)continue
          obj.morphTargetInfluences.fill(0)
          const index=obj.morphTargetDictionary[channel]
          if(index!==undefined){obj.morphTargetInfluences[index]=1;found=true}
        }
        m.morphTargetInfluences[m.morphTargetDictionary[plan.key]]=t
      }
      assert.ok(found,channel)
      for(const w of [0,.5,1,t,t,t]){driver.restore();driver.apply(w)}
      for(const [key,m] of live.meshes){
        const copy=baked.meshes.get(key)
        for(let i=0;i<m.geometry.attributes.position.count;i++){
          m.getVertexPosition(i,a).applyMatrix4(m.matrixWorld)
          copy.getVertexPosition(i,b).applyMatrix4(copy.matrixWorld)
          max=Math.max(max,a.distanceTo(b))
        }
      }
    }
    console.log(path.basename(file),'max deviation (m)',max,'clips',baked.animations.length)
    assert.ok(max<.00002)
    const {Run,Walk}=animate(baked)
    // The test fixtures use in-place locomotion on the y=0 plane.
    if(Run)assert.ok(Math.abs(Run[0])<.002&&Run[1]>.005,'lost contact or flight '+Run)
    if(Walk)assert.ok(Walk[0]>-.002&&Walk[1]<.003,'floating walk '+Walk)
  }
}
test(...process.argv.slice(2)).catch(err=>{console.error(err);process.exitCode=1})
