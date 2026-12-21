// node tool/tests/report_species_faces.cjs <output> [--refinement]
// For a soft-tissue comparison keep oldface<ID>.glb/.json and oldcheck<ID>.json,
// run measure_species_faces.cjs with SF3D_TISSUE=1 and create refine<ID>.png
// from old result, new result and target columns (480px wide each).
const path=require('node:path'),fs=require('node:fs')
const dest=process.argv[2]
const refinement=process.argv.includes('--refinement')
const read=name=>JSON.parse(fs.readFileSync(path.join(dest,name+'.json'),'utf8'))
const names=['Гоблин','Орк','Человек']
const pairs=[]
const csv=['source,target,angle,depth_before_mm,depth_after_mm,iou_before,iou_after,landmark_before_mm,landmark_after_mm']

//#GPT: keep measurements in target scale. Do not equate silhouette
// agreement with detailed likeness or with safe skinning in motion.
for(let i=0;i<3;i++)for(let j=0;j<3;j++)if(i!==j && (!refinement || j===2)){
  const id=i+'_'+j,r=read('face'+id),mesh=read('check'+id),fit=read('fit'+id)
  //#GPT: compare the previous face solver and the new one on the same anchors and cameras.
  if(refinement){
    r.tissues=read('zones'+id)
    if(process.argv.includes('--collar')){
      r.collar=read('collar'+id)
      if(fs.existsSync(path.join(dest,'ear'+id+'.png')))r.ears='ear'+id+'.png'
    }
    if(process.argv.includes('--detail'))r.detail=read('detail'+id)
    const previous=read('oldface'+id)
    const points=new Map(previous.distances.map(p=>[p.name,p.now]))
    if(r.height!==previous.height || points.size!==r.distances.length)throw Error('different controls')
    for(const p of r.distances){
      if(!points.has(p.name))throw Error(p.name)
      p.old=points.get(p.name)
    }
    for(const v of r.metrics)v.scores[0]=previous.metrics.find(m=>m.angle===v.angle).scores[1]
    r.old=previous.now
    mesh.parts[0].bodyOnlyBends=read('oldcheck'+id).parts[0].faceBends
    fs.writeFileSync(path.join(dest,'refine'+id+'.json'),JSON.stringify(r,null,2))
  }
  const regions={}
  for(const p of r.distances)(regions[p.region]??=[]).push(p)
  for(const k in regions){
    const points=regions[k]
    regions[k]=['old','now'].map(key=>points.reduce((s,p)=>s+p[key],0)/points.length)
  }
  for(const {angle,scores:[a,b]} of r.metrics)
    csv.push([names[i],names[j],angle,a.mm,b.mm,a.iou,b.iou,r.old,r.now].join(','))
  const row={id,shell:process.argv.includes('--shell'),refinement,detail:r.detail,collar:r.collar,ears:r.ears,tissues:r.tissues,name:names[i]+' → '+names[j],regions,fit,mesh,views:r.metrics,old:r.old,now:r.now}
  console.log(row.name,r.old.toFixed(2),r.now.toFixed(2),row.views.map(v=>v.scores[1].mm.toFixed(1)))
  pairs.push(row)
}
fs.writeFileSync(path.join(dest,'metrics.csv'),csv.join('\n'))
fs.writeFileSync(path.join(dest,'summary.json'),JSON.stringify(pairs,null,2))
const template=fs.readFileSync(path.join(__dirname,'species_faces.html'),'utf8')
fs.writeFileSync(path.join(dest,'index.html'),template.replace('/*DATA*/[]',JSON.stringify(pairs).replace(/</g,'\\u003c')))
