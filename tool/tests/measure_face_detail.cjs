const fs=require('node:fs'),path=require('node:path')
const front=path.resolve('tool/web/front'),es=require(front+'/node_modules/esbuild')
const mod={exports:{}}
new Function('module','require',es.buildSync({loader:{'.jpg':'dataurl'},
 stdin:{contents:['anatomy','glb','rig','faceMap','faceSurface','faceShade'].map(s=>"export * from './"+s+"'").join(';'),resolveDir:front+'/src/autoFit'},platform:'node',bundle:true,format:'cjs',write:false
}).outputFiles[0].text)(mod,require)
const {Glb,checkRig,anatomy,faceMap,projectHead}=mod.exports,dir=process.argv[2]
const {Vector3}=require(front+'/node_modules/three/build/three.cjs')
const prep=name=>{const bytes=Uint8Array.from(fs.readFileSync(dir+'/'+name+'.glb')).buffer,g=new Glb(bytes),parts=g.parts();return {parts,g,map:faceMap(bytes),s:anatomy(parts,checkRig(g))}}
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



//#GPT: one common window per view, in reference head lengths. Use both
// profiles to expose residuals in the helix, concha and tragus.
const target=prep('base2'),h=target.map.head.unit*2*target.map.cy
const focus=process.argv.includes('--neck')?'neck':'brow'
const cameras=[
 ['neck',0,0,1.005,.84,.285,.218,.193],
 ['neck',Math.PI/2,0,.98,.79,.227,.221,.177],
 ['neck',Math.PI/4,.049,1,.84,.33,.23,.184],
 ['brow',0,0,.443,.555,.49,.221,.092],
 ['brow',Math.PI/2,0,.444,.37,.467,.098,.095],
 ['brow',Math.PI/4,.125,.441,.385,.48,.115,.095],
 ['ear',0,.323,.55,.44,.046,.069,.154],
 ['ear',Math.PI/2,0,.55,.445,.046,.105,.15],
 ['ear',Math.PI/4,.337,.55,.445,.046,.099,.15],
 ['ear',-Math.PI/2,0,.55,.445,.046,.105,.15]
]
for(const id of [1,0]){
 const a=prep('base'+id).s,pair=id+'_2'
 const surfaces=['oldface','face'].map(name=>surface(new Glb(Uint8Array.from(fs.readFileSync(dir+'/'+name+pair+'.glb')).buffer).parts(),a,h))
 surfaces.push(surface(target.parts,target.s,h))
 const measures=[]
 for(const zone of ['ear',focus]){
   const out=fs.openSync(dir+'/'+zone+'view'+pair+'.raw','w')
   for(const [key,angle,cx,cy,span,cz,rx,ry]of cameras){
     if(key!==zone)continue
     const n=384,views=surfaces.map(s=>projectHead(s,n,angle,cx,cy,span,cz))
     for(const v of views)fs.writeSync(out,mod.exports.shade(v))
     let common=0,old=0,now=0,holes=[0,0]
     const [a,b,t]=views.map(v=>v.z)
     for(let i=0;i<a.length;i++){
       const x=(i%n-n/2)*span/n,y=(Math.floor(i/n)-n/2)*span/n
       if(Math.abs(x)>rx||Math.abs(y)>ry||!isFinite(t[i]))continue
       if(!isFinite(a[i])||a[i]<0)holes[0]++
       if(!isFinite(b[i])||b[i]<0)holes[1]++
       if(!isFinite(a[i]+b[i]))continue
       old+=Math.abs(a[i]-t[i]);now+=Math.abs(b[i]-t[i]);common++
     }
     if(!common)throw Error('empty crop')
     const scale=h*target.s.height*1000/common
     measures.push({zone,angle:Math.round(angle*180/Math.PI),mm:[scale*old,scale*now],common,holes})
   }
   fs.closeSync(out)
 }
 console.log(pair,measures.map(m=>[m.zone,m.angle,...m.mm.map(t=>t.toFixed(2)),m.holes]))
 fs.writeFileSync(dir+'/detail'+pair+'.json',JSON.stringify(measures,null,2))
}
