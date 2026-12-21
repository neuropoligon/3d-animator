// Run from the repo root, passing one or more equipped GLBs.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const front=path.resolve('tool/web/front')
const {Vector3,Matrix4,Quaternion}=require(front+'/node_modules/three/build/three.cjs')
const mod={exports:{}}
const build=require(front+'/node_modules/esbuild').buildSync({
  entryPoints:[front+'/src/autoFit/glb.ts'],platform:'node',bundle:true,format:'cjs',write:false
})
new Function('module','require',build.outputFiles[0].text)(mod,require)
const files=process.argv.slice(2)
assert.ok(files.length,'pass fitted IK GLBs')

//#GPT: sample between keys too. Measure both sockets in weapon space and
// compare to the actual animated string vertices, not just a nominal draw.
for(const file of files) {
  const g=new mod.exports.Glb(Uint8Array.from(fs.readFileSync(file)).buffer)
  const {nodes,animations,meshes,extras}=g.doc
  const meta=extras.sf3dIK,bow=meta.kind==='bow'
  const id=name=>nodes.findIndex(n=>n.name===name)
  const item=id(bow?'IK_Bow':'IK_Spear'),left=id('SF3D_Grip_Left'),right=id('SF3D_Grip_Right')
  assert.equal(g.parent[item],bow?left:right)
  assert.deepEqual(animations.map(a=>a.name),meta.actions)
  const string=bow?meshes[nodes[item].mesh].primitives[2]:null
  const base=bow?g.read(string.attributes.POSITION,3):null
  const shapes=bow?string.targets.map(s=>g.read(s.POSITION,3)):[]
  const origin=m=>new Vector3().setFromMatrixPosition(m)
  for(const clip of animations) {
    const tracks=new Map()
    const time=g.read(clip.samplers[0].input,1)
    for(const c of clip.channels) {
      const {node,path}=c.target,s=clip.samplers[c.sampler]
      const key=node+path
      assert.ok(!tracks.has(key))
      assert.equal(s.input,clip.samplers[0].input)
      const w=path==='weights'?shapes.length:path==='rotation'?4:3
      const data=g.read(s.output,path==='weights'?1:w)
      assert.equal(data.length,time.length*w)
      assert.ok(data.every(Number.isFinite))
      if(w===4) for(let j=0;j<data.length;j+=4) {
        const q=new Quaternion().fromArray(data,j)
        assert.ok(Math.abs(q.length()-1)<1e-5)
        if(j && /Arm$|Hand$/.test(nodes[node].name))
          assert.ok(q.angleTo(new Quaternion().fromArray(data,j-4))<Math.PI/4,'arm rotation jump')
      }
      tracks.set(key,data)
    }
    let peak=0,low=Infinity,high=-Infinity
    for(let i=0;i<2*time.length-1;i++) {
      const k=Math.min(i>>1,time.length-2),t=i/2-k,world=[]
      const visit=(j,parent)=>{
        const n=nodes[j],r=tracks.get(j+'rotation'),p=tracks.get(j+'translation')
        const q=r?new Quaternion().fromArray(r,4*k).slerp(new Quaternion().fromArray(r,4*k+4),t)
          :new Quaternion().fromArray(n.rotation??[0,0,0,1])
        const v=p?new Vector3().fromArray(p,3*k).lerp(new Vector3().fromArray(p,3*k+3),t)
          :new Vector3().fromArray(n.translation??[0,0,0])
        const local=n.matrix?new Matrix4().fromArray(n.matrix)
          :new Matrix4().compose(v,q,new Vector3().fromArray(n.scale??[1,1,1]))
        world[j]=parent.clone().multiply(local)
        for(const child of n.children??[])visit(child,world[j])
      }
      for(const root of g.doc.scenes[g.doc.scene??0].nodes)visit(root,new Matrix4())
      const inv=world[item].clone().invert()
      const primary=origin(world[bow?left:right]).applyMatrix4(inv)
      assert.ok(primary.distanceTo(new Vector3(0,0,-meta.rear))<1e-5)
      const actual=origin(world[bow?right:left]).applyMatrix4(inv)
      let goal=new Vector3(0,0,meta.spacing-meta.rear)
      if(bow) {
        const weights=tracks.get(item+'weights'),size=shapes.length
        const ring=j=>{
          const point=new Vector3()
          for(let index=j*30;index<(j+1)*30;index+=3) {
            point.add(new Vector3().fromArray(base,index))
            shapes.forEach((s,l)=>point.addScaledVector(new Vector3().fromArray(s,index),
              weights[k*size+l]*(1-t)+weights[(k+1)*size+l]*t))
          }
          return point.multiplyScalar(.1)
        }
        const [a,b,c,d]=[0,1,2,3].map(ring)
        const length=a.distanceTo(b)+b.distanceTo(c)+c.distanceTo(d)
        assert.ok(Math.abs(length-2.02)<.012,'string length changed')
        goal=b.lerp(c,.5)
        low=Math.min(low,-goal.y);high=Math.max(high,-goal.y)
      }
      peak=Math.max(peak,actual.distanceTo(goal))
    }
    console.log(path.basename(file),clip.name,'max deviation mm',(peak*1000).toFixed(3))
    assert.ok(peak<.002,'secondary grip slipped')
    if(bow)assert.ok(high-low>.3 && Math.abs(high-meta.draw)<1e-4)
  }
}
