// node tool/tests/measure_species_faces.cjs <output> face 0_1 1_0 0_2 2_0 1_2 2_1
// Set SF3D_STEPS=1 for the 21-frame sequence. Each raw tile is 480x480 RGBA.
const fs=require('node:fs'),path=require('node:path')
const front=path.resolve('tool/web/front'),es=require(front+'/node_modules/esbuild')
const mod={exports:{}}
new Function('module','require',es.buildSync({loader:{'.jpg':'dataurl'},
 stdin:{contents:['anatomy','glb','rig','faceMap','faceSurface','faceShade'].map(s=>"export * from './"+s+"'").join(';'),resolveDir:front+'/src/autoFit'},platform:'node',bundle:true,format:'cjs',write:false
}).outputFiles[0].text)(mod,require)
const {Glb,checkRig,anatomy}=mod.exports

const {faceMap,projectHead,shade}=mod.exports
const load=name=>Uint8Array.from(fs.readFileSync(name+'.glb')).buffer
const [dest,mode,...pairs]=process.argv.slice(2)
const paths=[dest+'/goblin','work/body_morph/orc/evolved','work/body_morph/human/male']

//#GPT: keep the original world frame, including all eyelids, eyes,
// gums, teeth and tusks. Compare identical cameras in target units.
function prep(bytes){
 const g=new Glb(bytes),parts=g.parts()
 return {g,parts,shape:anatomy(parts,checkRig(g)),map:faceMap(bytes)}
}
function values(parts,anchor){
 const p=parts.find(f=>f.mesh===anchor.mesh && f.part===anchor.part),point=new (require(front+'/node_modules/three/build/three.cjs').Vector3)()
 for(let j=0;j<3;j++)point.addScaledVector(point.clone().fromArray(p.points,3*p.indices[3*anchor.triangle+j]),anchor.weights[j])
 return point
}
function surface(parts,frame,unit){
 const faces=[],tmp=frame.frame.head.clone()
 for(const p of parts){
  const vs=[]
  for(let i=0;i<p.points.length;i+=3){
    const v=frame.local(tmp.fromArray(p.points,i))
    if(v.y<1-1.6*unit||Math.abs(v.x)>unit*1.35)continue
    vs[i/3]=v.clone().setY(1-v.y).divideScalar(unit)
  }
  for(let k=0;k<p.indices.length;k+=3){
    const a=vs[p.indices[k]],b=vs[p.indices[k+1]],c=vs[p.indices[k+2]]
    if(a&&b&&c)faces.push({a,b,c,mesh:p.mesh,part:p.part})
  }
 }
 return {faces}
}

//#GPT: one rest-space interpolant across all the skinned primitives,
// including the independent, jaw-bound tusks when they are present.
function frames(id,unit,frame){
 const g=new Glb(load(dest+'/morph'+id)),parts=g.parts()
 const dst=new Glb(load(dest+'/face'+id)).parts()
 const pose=parts.map((p,i)=>{
   const q=dst[i],pr=g.doc.meshes[p.mesh].primitives[p.part]
   const delta=g.read(pr.targets.at(-1).POSITION,3),v=frame.frame.head.clone()
   const origin=v.clone().setFromMatrixPosition(p.matrix)
   let drift=0
   for(let j=0;j<delta.length;j+=3){
     v.fromArray(delta,j).applyMatrix4(p.matrix).sub(origin).toArray(delta,j)
     for(let k=j;k<j+3;k++)drift=Math.max(drift,Math.abs(p.points[k]+delta[k]-q.points[k]))
   }
   if(drift>1e-5)throw Error('baked mesh drift '+id+' '+drift)
   return {...p,start:p.points,points:p.points.slice(),delta}
 })
 const stream=fs.openSync(dest+'/steps'+id+'.raw','w')
 for(let k=0;k<=20;k++){
   const t=k/20
   for(const p of pose)for(let l=0;l<p.points.length;l++)p.points[l]=p.start[l]+t*p.delta[l]
   const h=surface(pose,frame,unit)
   for(const angle of [0,Math.PI/2,Math.PI/4]){
     const v=projectHead(h,size,angle,0,.58,span,.32)
     const pixels=shade(v)
     for(let i=0;i<v.face.length;i++)if(v.face[i]>=0){
       const f=h.faces[v.face[i]],pr=g.doc.meshes[f.mesh].primitives[f.part]
       if(g.doc.materials[pr.material]?.name!=='tusk_ivory')continue
       const light=pixels[i*4]
       pixels.set([light*1.25,light*1.15,light*.87],i*4)
     }
     fs.writeSync(stream,Buffer.from(pixels))
   }
 }
 fs.closeSync(stream)
}

//#GPT: sample the same pixels on all three meshes. A ray reaching
// the far side of the skull around the eyelid counts as a gap.
function tissueRegions(heads,unit,height){
 const size=480
 const [before,after,target]=heads.map(h=>projectHead(h,size,0,0,.5,1.2).z)
 const regions={}
 for(const [name,x0,x1,y0,y1] of [
   ['brow',.025,.23,.33,.447],['eye',.065,.205,.447,.53],['nose',0,.068,.53,.69],
   ['cheek',.10,.23,.53,.72],['lip',0,.14,.72,.84],['jaw',0,.15,.84,.93]
 ]){
   let first=0,second=0,count=0,oldGaps=0,gaps=0
   for(let i=0;i<target.length;i++){
     const x=Math.abs((i%size-size/2)/400),y=(Math.floor(i/size)-size/2)/400+.5
     if(x<x0||x>x1||y<y0||y>y1||target[i]<.17)continue
     if(before[i]<0)oldGaps++
     if(after[i]<0)gaps++
     if(!Number.isFinite(before[i]+after[i]+target[i]))continue
     first+=Math.abs(before[i]-target[i]);second+=Math.abs(after[i]-target[i]);count++
   }
   if(!count)throw Error('empty tissue region '+name)
   const scale=unit*height*1000/count
   regions[name]={count,old:first*scale,now:second*scale,oldGaps,gaps}
 }
 return regions
}

//#GPT: sample complete trapezius silhouettes, including pixels where
// the subject has a shoulder but the target shows only background.
function collarRegions(heads,unit,height){
 const n=480,scale=unit*height*1000
 const front=heads.map(h=>projectHead(h,n,0,0,.58,1.77,.32))
 const side=heads.map(h=>projectHead(h,n,Math.PI/2,0,.58,1.77,.32))
 const left=heads.map(h=>projectHead(h,n,-Math.PI/2,0,.58,1.77,.32))
 const error=rows=>{
   const mean=i=>rows.reduce((s,r)=>s+Math.abs(r[i]-r[2]),0)*scale/rows.length
   if(!rows.length)throw Error('missing collar')
   return [mean(0),mean(1)]
 }
 const top=[],neck=[],ear=[]
 for(let i=0;i<n;i++){
   const x=(i/n-.5)*1.77,y=.58+x
   if(Math.abs(x)>.4&&Math.abs(x)<.79){
     const rows=front.map(v=>{
       for(let j=0;j<n;j++)if(v.face[j*n+i]>=0)return j*1.77/n
     })
     if(rows.every(Number.isFinite))top.push(rows)
   }
   if(y>.75&&y<1.32){
     const rows=front.map(v=>{
       let width=0
       for(let j=0;j<n;j++)if(v.face[i*n+j]>=0)width++
       return width*1.77/n
     })
     neck.push(rows)
   }
   if(y>.414&&y<.71)for(const views of [side,left]){
     for(let j=0;j<n;j++){
       if(Math.abs((j/n-.5)*1.77-(views===side?.29:-.29))>.105)continue
       const row=views.map(v=>v.z[i*n+j])
       if(row.every(Number.isFinite))ear.push(row)
     }
   }
 }
 return {trapezius:error(top),width:error(neck),ears:error(ear)}
}

const size=480,span=1.77
const basesData=paths.map((_,i)=>prep(load(dest+'/base'+i))),targets=paths.map(p=>prep(load(p)))
for(const id of pairs){
 const [i,j]=id.split('_').map(Number)
 const src=basesData[i],ref=targets[j],a=src.shape,b=ref.shape
 const control=new Glb(load(dest+'/body'+id)).parts()
 const g=new Glb(load(dest+'/'+mode+id)),end=g.parts()
 const unit=ref.map.head.unit*ref.map.cy*2
 const name=dest+'/'+mode+id
 if(process.env.SF3D_STEPS)frames(id,Math.max(unit,src.map.head.unit*src.map.cy*2),a)
 const stream=fs.openSync(name+'.raw','w')
 const marks=new Map(ref.map.marks.map(m=>[m.name,m]))
 const distances=src.map.marks.filter(m=>marks.has(m.name)).map(m=>{
  const goal=b.local(values(ref.parts,marks.get(m.name)))
  const error=p=>a.local(values(p,m)).distanceTo(goal)*b.height*1000
  return {name:m.name,region:m.region,old:error(control),now:error(end)}
 })
 const heads=[surface(control,a,unit),surface(end,a,unit),surface(ref.parts,b,unit)]
 if(process.env.SF3D_TISSUE){
   const previous=new Glb(load(dest+'/oldface'+id)).parts()
   const trio=[surface(previous,a,unit),heads[1],heads[2]]
   const zones=tissueRegions(trio,unit,b.height)
   fs.writeFileSync(dest+'/collar'+id+'.json',JSON.stringify(collarRegions(trio,unit,b.height)))
   fs.writeFileSync(dest+'/zones'+id+'.json',JSON.stringify(zones,null,2))
 }
 const metrics=[]
 for(const angle of [0,Math.PI/2,Math.PI/4]){
   const views=heads.map(h=>projectHead(h,size,angle,0,.58,span,.32))
   const scores=[]
   for(const [k,v] of views.entries()){
     const pixels=shade(v)
     let common=0,total=0,error=0,teeth=0,tusks=0
     for(let q=0;q<v.z.length;q++){
       const z=v.z[q],goal=views[2].z[q]
       if(v.face[q]>=0){
         const f=heads[k].faces[v.face[q]]
         const mesh=(k===2?ref.g:g).doc.meshes[f.mesh]
         if(mesh.name?.startsWith('Teeth')){
            if((k===2?ref.g:g).doc.materials[mesh.primitives[f.part].material]?.name==='tusk_ivory')tusks++;else teeth++
            const light=pixels[q*4]
            pixels.set([light*1.25,light*1.15,light*.87],q*4)
         }
       }
       if(.58+(Math.floor(q/size)/size-.5)*span>1)continue
       if(isFinite(z)||isFinite(goal))total++
       if(isFinite(z+goal)){common++;error+=Math.abs(z-goal)}
     }
     fs.writeSync(stream,Buffer.from(pixels))
     scores.push({mm:error*unit*b.height*1000/common,iou:common/total,teeth,tusks})
   }
   metrics.push({angle:angle*180/Math.PI,scores})
 }
 fs.closeSync(stream)
 const mean=k=>distances.reduce((s,m)=>s+m[k],0)/distances.length
 console.log(id,distances.length,mean('old').toFixed(2),mean('now').toFixed(2),metrics.map(m=>m.scores.map(s=>s.mm.toFixed(1)).slice(0,2).join('/')).join(' '),'teeth',metrics[0].scores[1].teeth,'tusks',metrics[0].scores[1].tusks)
 fs.writeFileSync(name+'.json',JSON.stringify({distances,metrics,old:mean('old'),now:mean('now'),height:b.height},null,2))
}