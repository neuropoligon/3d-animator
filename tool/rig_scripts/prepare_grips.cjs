// Run from the repo root. Only the four props are calibrated here.
// Each source uses a different scene scale and origin. Output is in metres,
// with the grip centred on the origin and the blade pointing along +Z.
const fs=require('node:fs'),path=require('node:path')
const front=path.resolve('tool/web/front')
const {Vector3,Quaternion}=require(front+'/node_modules/three/build/three.cjs')
const {buildSync}=require(front+'/node_modules/esbuild')
const mod={exports:{}}
new Function('module','require',buildSync({entryPoints:[front+'/src/autoFit/glb.ts'],
  platform:'node',bundle:true,format:'cjs',write:false}).outputFiles[0].text)(mod,require)
const dst=front+'/public/grip'
const rack=process.argv[2]||'G:/Models/Home/interior/forge-weapon-rack/parts'
const lib='export/character/archer_wiry_1/weapons'
fs.mkdirSync(dst,{recursive:true})

//#GPT: freeze the item only. Remove the archer skin and keep the original UVs.
function prepare(name,file,center,direction,scale,lengthScale=scale,roll=0) {
  const g=new mod.exports.Glb(Uint8Array.from(fs.readFileSync(file)).buffer)
  const doc=g.doc
  const forward=new Vector3(0,0,1)
  const q=new Quaternion().setFromUnitVectors(new Vector3(...direction).normalize(),forward)
    .premultiply(new Quaternion().setFromAxisAngle(forward,roll))
  for(const p of doc.meshes[0].primitives) {
    const a=p.attributes
    for(const k of ['POSITION','NORMAL']) {
      if(a[k]===undefined)continue
      const data=g.read(a[k],3),v=new Vector3(),o=new Vector3(...center)
      for(let i=0;i<data.length;i+=3) {
        v.fromArray(data,i)
        if(k==='POSITION') v.sub(o).applyQuaternion(q).multiply(new Vector3(scale,scale,lengthScale))
        else v.applyQuaternion(q).divide(new Vector3(scale,scale,lengthScale)).normalize()
        v.toArray(data,i)
      }
      a[k]=g.append(data,3,k==='POSITION')
    }
    delete a.JOINTS_0;delete a.WEIGHTS_0;delete a.TANGENT
  }
  doc.nodes=[{name,mesh:0}]
  doc.scenes=[{nodes:[0]}];doc.scene=0
  delete doc.skins;delete doc.animations
  fs.writeFileSync(dst+'/'+name+'.glb',new Uint8Array(g.pack()))
}
prepare('sword',lib+'/sword_short.src.glb',[-.3881,.75542,-.02504],[-.279,.177,.944],2.42,2.77)
// The rack overview identifies 06 as the axe and 00 as the spear.
prepare('axe',rack+'/part_06.glb',[-.02665,.127,.0034],[.003,1,-.15],1.61)
prepare('spear',rack+'/part_00.glb',[-.00455,.219,-.00145],[.013,1,-.148],1.75,3.8)
prepare('bow',lib+'/bow_short.src.glb',[.38845,.75548,-.02472],[.028,.198,1],2.96,3.42,Math.PI/2)
