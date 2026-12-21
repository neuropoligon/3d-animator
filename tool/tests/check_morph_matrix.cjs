// node tool/tests/check_morph_matrix.cjs <matrix directory> [sources...]
// SF3D_GROUND=1 tests neutral*.glb plus 121 sole samples per clip.
// SF3D_REPORT redirects metrics to an existing directory.
// Skin sampled poses using the actual GLB tracks. The 1.5x threshold is
// a diagnostic, not a proof of intersection or a reject rule.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const front=path.resolve('tool/web/front')
const {Matrix4,Quaternion,Vector3}=require(front+'/node_modules/three/build/three.cjs')
const mod={exports:{}}
new Function('module','require',require(front+'/node_modules/esbuild').buildSync({
  entryPoints:[front+'/src/autoFit/glb.ts'],platform:'node',bundle:true,format:'cjs',write:false
}).outputFiles[0].text)(mod,require)
const [dir,...only]=process.argv.slice(2)
const load=key=>new mod.exports.Glb(Uint8Array.from(fs.readFileSync(path.join(dir,key+'.glb'))).buffer)
const phases=12,clips=['Walk','Run','Punch','Squat']
const data=JSON.parse(fs.readFileSync(path.join(dir,'matrix.json'),'utf8'))

//#GPT: sample translation and rotation separately. Keys do not have to align.
function pose(g,clip){
  const doc=g.doc
  const rest=doc.nodes.map(n=>({p:new Vector3().fromArray(n.translation??[0,0,0]),
    q:new Quaternion().fromArray(n.rotation??[0,0,0,1]),s:new Vector3().fromArray(n.scale??[1,1,1])}))
  const tracks=clip.channels.map(c=>{
    const sam=clip.samplers[c.sampler],rot=c.target.path==='rotation'
    assert.ok(rot||c.target.path==='translation')
    assert.equal(sam.interpolation??'LINEAR','LINEAR')
    return {node:rest[c.target.node],rot,t:g.read(sam.input,1),v:g.read(sam.output,rot?4:3)}
  })
  const len=Math.max(...tracks.map(a=>a.t.at(-1)))
  const world=doc.nodes.map(()=>new Matrix4())
  function visit(i,parent){
    const {p,q,s}=rest[i],n=doc.nodes[i]
    if(n.matrix)world[i].fromArray(n.matrix)
    else world[i].compose(p,q,s)
    world[i].premultiply(parent)
    for(const j of n.children??[])visit(j,world[i])
  }
  return u=>{
    for(const {node,rot,t,v} of tracks){
      let k=0
      while(k+2<t.length&&t[k+1]<u*len)k++
      const f=t.length===1?0:Math.min(1,Math.max(0,(u*len-t[k])/(t[k+1]-t[k])))
      if(rot){
        node.q.fromArray(v,4*k)
        if(f)node.q.slerp(new Quaternion().fromArray(v,4*k+4),f)
      }else{
        node.p.fromArray(v,3*k)
        if(f)node.p.lerp(new Vector3().fromArray(v,3*k+3),f)
      }
    }
    for(const i of doc.scenes[doc.scene??0].nodes)visit(i,new Matrix4())
    return world
  }
}

//#GPT: evaluate actual weighted vertices between export keys. A planted
// action needs both feet. Flight in Run is allowed and must still exist.
function support(sample,skinIds,mac,mesh,V,J,W,lo,height){
 const vertices=[]
 for(let i=0;i<mesh.length/3;i++)if(mesh[i*3+1]<lo+.125*height)vertices.push(i)
 let min=Infinity,air=0,gap=0,both=0
 const frames=121
 for(let k=0;k<frames;k++){
   const world=sample(k/frames)
   const m=skinIds.map((id,i)=>world[id].clone().multiply(mac[i]).elements)
   const side=[Infinity,Infinity]
   for(const i of vertices){
     const x=V[3*i],y=V[3*i+1],z=V[3*i+2]
     let h=0
     for(let j=4*i;j<4*i+4;j++)if(W[j]){
       const a=m[J[j]]
       h+=W[j]*(a[1]*x+a[5]*y+a[9]*z+a[13])
     }
     const s=+(mesh[3*i]<0)
     side[s]=Math.min(side[s],h)
   }
   const low=Math.min(...side)
   if(low>.005)air++
   min=Math.min(min,low);gap=Math.max(gap,low);both=Math.max(both,...side)
 }
 assert.ok([min,gap,both].every(Number.isFinite))
 return {frames,min,air,gap,both}
}

//#GPT: follow both toe tracks. Test the actual tip angle at the reported
// right-profile toe-off frame and record the largest local rotation step.
function toeMotion(g,clip,sample){
 const id=n=>g.doc.nodes.findIndex(k=>k.name?.endsWith(n))
 const toe=id('LeftToeBase'),end=id('LeftToe_End')
 const world=sample(2/3)
 const point=i=>new Vector3().setFromMatrixPosition(world[i])
 if(toe<0 || end<0)return
 const d=point(end).sub(point(toe))
 const pitch=Math.atan2(d.y,Math.hypot(d.x,d.z))*180/Math.PI
 const steps=[]
 for(const c of clip.channels){
   if(!g.doc.nodes[c.target.node].name?.endsWith('ToeBase') || c.target.path!=='rotation')continue
   const s=clip.samplers[c.sampler],v=g.read(s.output,4),t=g.read(s.input,1)
   let max=0
   for(let i=1;i<t.length;i++){
     const a=new Quaternion().fromArray(v,i*4).normalize(),b=new Quaternion().fromArray(v,i*4-4).normalize()
     max=Math.max(max,a.angleTo(b)*180/Math.PI)
   }
   steps.push(max)
 }
 return {pitch,steps}
}

function distance(p,i,j){
 const x=p[3*i]-p[3*j],y=p[3*i+1]-p[3*j+1],z=p[3*i+2]-p[3*j+2]
 return Math.sqrt(x*x+y*y+z*z)
}

//#GPT: compare the same edges at rest and in each frame. Check inverse
// binds, the four weights and preservation of the source skin and topology.
function inspect(name,ref){
 const g=load(name),doc=g.doc,skin=doc.skins[0],ib=g.read(skin.inverseBindMatrices,16)
 const part=g.parts().sort((a,b)=>b.points.length-a.points.length)[0]
 const attr=doc.meshes[part.mesh].primitives[part.part].attributes
 const J=g.components(attr.JOINTS_0),W=g.components(attr.WEIGHTS_0),V=g.read(attr.POSITION,3)
 const mac=skin.joints.map((id,k)=>new Matrix4().fromArray(ib,k*16))
 let bind=0
 skin.joints.forEach((id,k)=>{
   const m=g.world[id].clone().multiply(mac[k])
   for(let j=0;j<16;j++)bind=Math.max(bind,Math.abs(m.elements[j]-part.matrix.elements[j]))
 })
 assert.ok(bind<.0001,name+' bind '+bind)
 const mesh=part.points,n=V.length/3,skinIds=skin.joints
 let lo=Infinity,hi=-Infinity,minX=Infinity,maxX=-Infinity
 const owner=new Uint16Array(n)
 for(let i=0;i<n;i++){
   let total=0,best=0
   for(let k=i*4;k<i*4+4;k++){
     assert.ok(J[k]<skinIds.length&&W[k]>=0)
     if(W[k]>best){best=W[k];owner[i]=J[k]}
     total+=W[k]
   }
   assert.ok(Math.abs(total-1)<.00001)
   lo=Math.min(lo,mesh[i*3+1]);hi=Math.max(hi,mesh[i*3+1])
   minX=Math.min(minX,mesh[i*3]);maxX=Math.max(maxX,mesh[i*3])
 }
 const height=hi-lo
 const tri=part.indices
 const edges=new Set()
 const aa=[],bb=[],dd=[]
 for(let i=0;i<tri.length;i+=3)for(let k=0;k<3;k++){
   let a=tri[i+k],b=tri[i+(k+1)%3]
   if(a>b)[a,b]=[b,a]
   const key=a*n+b
   if(edges.has(key))continue
   edges.add(key)
   const l=distance(mesh,a,b)
   if(l>height*.001){aa.push(a);bb.push(b);dd.push(l)}
 }
 const hips=doc.nodes.findIndex(n=>n.name?.endsWith('Hips'))
 const hipY=hips<0?lo+.51*height:g.world[hips].elements[13]
 const band=aa.map((a,i)=>Math.abs((mesh[3*a+1]+mesh[3*bb[i]+1])*.5-hipY)<.09*height)
 const stats={height,span:maxX-minX,bind,joints:skinIds.length,vertices:n,edges:aa.length,clips:{}}
 if(ref){
   assert.equal(n,ref.vertices)
   assert.equal(skinIds.length,ref.joints)
 }
 const dst=new Float32Array(mesh.length),point=new Vector3()
 for(const key of clips){
   const clip=doc.animations.find(a=>a.name===key)
   assert.ok(clip,name+' '+key)
   const sample=pose(g,clip)
   let hipMax=0,hipStretch=0
   let max=0,stretched=0,squashed=0,region='',frame=-1,ground=Infinity,peak=0
   for(let k=0;k<phases;k++){
     const world=sample(k/phases)
     const transforms=skinIds.map((id,i)=>world[id].clone().multiply(mac[i]))
     dst.fill(0)
     for(let i=0;i<n;i++){
       for(let j=i*4;j<i*4+4;j++)if(W[j]){
         point.fromArray(V,i*3).applyMatrix4(transforms[J[j]])
         dst[i*3]+=W[j]*point.x;dst[i*3+1]+=W[j]*point.y;dst[i*3+2]+=W[j]*point.z
       }
       ground=Math.min(ground,dst[i*3+1]/height)
     }
     let count=0
     for(let j=0;j<aa.length;j++){
       const r=distance(dst,aa[j],bb[j])/dd[j]
       if(band[j]){
         hipMax=Math.max(hipMax,r)
         if(r>1.5)hipStretch++
       }
       if(r>1.5)count++
       if(r<.5)squashed++
       if(r>max){max=r;region=doc.nodes[skinIds[owner[aa[j]]]].name;frame=k}
       assert.ok(Number.isFinite(r))
     }
     stretched+=count;peak=Math.max(peak,count)
   }
   const contact=process.env.SF3D_GROUND? support(sample,skinIds,mac,mesh,V,J,W,lo,height):undefined
   const toes=key==='Run'||key==='Walk'?toeMotion(g,clip,sample):undefined
   stats.clips[key]={max,region,frame,ground,peak,stretched,squashed,hipMax,hipStretch,contact,toes}
 }
 console.log(name,stats.joints,stats.span.toFixed(2),...Object.values(stats.clips).map(c=>c.peak+'/'+c.max.toFixed(1)))
 return stats
}
for(const i of (only.length?only:[0,1,2,3])){
 const start=process.env.SF3D_GROUND?'neutral'+i:'base'+i
 const results={},base=results[start]=inspect(start)
 for(let j=0;j<4;j++)if(j!==+i){
   const pair=i+'_'+j
   assert.deepEqual(data.pairs[pair]?.checked,data.levels)
   for(const k of data.levels){
     const key=pair+'_'+k
     results[key]=inspect(key,base)
   }
 }
 fs.writeFileSync(path.join(process.env.SF3D_REPORT||dir,'skin'+i+'.json'),JSON.stringify({phases,results},null,2))
}
