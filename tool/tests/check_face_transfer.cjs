// node tool/tests/check_face_transfer.cjs <output> <source.fbx> <target.fbx>
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const front=path.resolve('tool/web/front'),es=require(front+'/node_modules/esbuild')
const {chromium}=require(process.env.SF3D_PLAYWRIGHT||'playwright')
const dir=front+'/src/autoFit'
const compile=options=>es.buildSync({...options,platform:'browser',format:'iife',bundle:true,write:false}).outputFiles[0].text
const js=compile({stdin:{contents:['fbx','glb','handRig','convert','mixamoMotion','rig','anatomy','faceMap','faceSurface','faceShade']
  .map(n=>"export * from './"+n+"'").join(';'),resolveDir:dir},globalName:'SF'})
const worker=compile({entryPoints:[dir+'/fit.worker.ts']})

//#GPT: use actual assets, the browser worker and both export paths.
//#GPT: allow a verified body-only export to serve as the baseline for a batch.
async function compareFace(dest,src,goal,{baseline,title,compact=false}={}){
 fs.mkdirSync(dest,{recursive:true})
 const browser=await chromium.launch({channel:'chrome',args:['--disable-gpu']})
 try{
  const page=await browser.newPage()
  page.on('pageerror',err=>console.error(err))
  await page.setContent('<input type=file multiple>')
  await page.addScriptTag({content:js})
  await page.locator('input').setInputFiles([src,goal,path.resolve('work/body_morph/orc/goblin_clips.glb'),...(baseline?[baseline]:[])])
  const stats=await page.evaluate(async code=>{
    const files=document.querySelector('input').files
    const motion=URL.createObjectURL(files[2])
    const source=await SF.mixamoMotion(SF.completeHands(await SF.fbx(await files[0].arrayBuffer())),motion)
    const target=await SF.fbx(await files[1].arrayBuffer())
    const url=URL.createObjectURL(new Blob([code],{type:'text/javascript'}))
    async function fit(transfer){
      const worker=new Worker(url)
      try{return await new Promise((ok,fail)=>{
        worker.onmessage=e=>e.data.fit?ok(e.data.fit):fail(Error(e.data.error))
        worker.onerror=e=>fail(Error(e.message))
        worker.postMessage({source,target,transfer})
      })}finally{worker.terminate()}
    }
    const before=files[3]?null:await fit(false),after=await fit(true)
    if(before?.face || !after.face)throw Error('face mode')
    const shape=bytes=>{
      const g=new SF.Glb(bytes)
      return SF.anatomy(g.parts(),SF.checkRig(g))
    }
    const a=shape(source),b=shape(target)
    const base=new SF.Glb(source),original=base.parts()[0],prev=before?SF.bake(source,before,1):await files[3].arrayBuffer()
    const part=bytes=>new SF.Glb(bytes).parts()[0]
    const end=SF.bake(source,after,1),skin=part(end),old=part(prev)
    const equal=(a,b)=>a.length===b.length && a.every((v,k)=>v===b[k])
    const model=new SF.Glb(end)
    if(!equal(old.indices,skin.indices) || !equal(original.indices,skin.indices))throw Error('indices')
    const from=base.doc.meshes[0].primitives[0],to=model.doc.meshes[0].primitives[0]
    if(from.attributes.TEXCOORD_0!==to.attributes.TEXCOORD_0)throw Error('UV')
    if(!equal(base.doc.skins[0].joints,model.doc.skins[0].joints))throw Error('joints')
    const v=a.frame.head.clone()
    let outside=0
    for(let i=0;i<original.points.length;i+=3){
      if(a.local(v.fromArray(original.points,i)).y>.76)continue
      outside=Math.max(outside,v.fromArray(old.points,i).distanceTo(a.frame.head.clone().fromArray(skin.points,i)))
    }
    const map=SF.faceMap(source),ref=SF.faceMap(target)
    const names=new Map(ref.marks.map(m=>[m.name,m]))
    const compare=(p,m)=>{
      const point=v.clone().setScalar(0)
      for(let j=0;j<3;j++)point.addScaledVector(v.fromArray(p.points,3*p.indices[m.triangle*3+j]),m.weights[j])
      return a.local(point).distanceTo(b.local(v.fromArray(names.get(m.name).xyz)))*b.height*1000
    }
    const distances=map.marks.filter(m=>names.has(m.name)).map(m=>({name:m.name,before:compare(old,m),after:compare(skin,m)}))
    window.caseData={source,target,a,b,after,prev,end}
    return {targetHeight:b.height,sourceHeight:a.height,face:after.face,source:files[0].name,target:files[1].name,bones:after.bones,clips:after.clips,
      vertices:after.vertices,folds:after.folds,creases:after.creases,outside,distances}
  },worker)
  console.log(stats.face,stats.folds,stats.creases,stats.outside)
  if(!compact){
    assert.equal(stats.folds,0);assert.equal(stats.creases,0);assert.ok(stats.outside<1e-6)
  }
  async function save(name,level){
    const pending=page.waitForEvent('download')
    await page.evaluate(level=>{
      const {source,after,end}=window.caseData
      const bytes=level===-1?SF.morphFile(after):level===1?end:SF.bake(source,after,level)
      const g=new SF.Glb(bytes)
      if(!g.parts()[0].points.every(Number.isFinite))throw Error('invalid mesh')
      const a=document.createElement('a')
      a.href=URL.createObjectURL(new Blob([bytes]));a.download='model.glb';a.click()
      setTimeout(()=>URL.revokeObjectURL(a.href),1000)
    },level)
    await (await pending).saveAs(path.join(dest,name+'.glb'))
  }
  await save('face_morph',-1)
  for(const n of (compact?[100]:[0,25,50,75,100]))await save('fit_'+n,n/100)
  const metrics=await page.evaluate(title=>{
    const {source,target,a,b,prev,end}=window.caseData
    const size=560,unit=1-b.frame.head.y
    // Use the same height and waist frame as the solver. No independent
    // camera adjustments per image, and no texture or target normals.
    function surface(buf,frame,endPart,t){
      const part=new SF.Glb(buf).parts()[0]
      const vs=[],faces=[],v=frame.frame.head.clone()
      for(let i=0;i<part.points.length;i+=3){
        const p=frame.local(v.fromArray(part.points,i))
        if(endPart)p.lerp(frame.local(frame.frame.head.clone().fromArray(endPart.points,i)),t)
        if(p.y<1-1.95*unit || Math.abs(p.x)>1.65*unit)continue
        vs[i/3]=p.clone().setY(1-p.y).divideScalar(unit)
      }
      for(let i=0;i<part.indices.length;i+=3){
        const [a,b,c]=[0,1,2].map(k=>vs[part.indices[i+k]])
        if(a&&b&&c)faces.push({a,b,c})
      }
      return {faces}
    }
    const heads=[surface(prev,a),surface(end,a),surface(target,b)]
    const center=.36,span=1.61
    const project=(head,angle)=>SF.projectHead(head,size,angle,0,.60,span,center)
    const render=(c,view,x,y)=>{
      const data=c.createImageData(size,size)
      data.data.set(SF.shade(view));c.putImageData(data,x,y)
    }
    const canvas=document.createElement('canvas'),c=canvas.getContext('2d')
    canvas.width=size*3;canvas.height=3*(size+48)+75
    c.fillStyle='#0c1521';c.fillRect(0,0,canvas.width,canvas.height)
    c.font='600 28px Segoe UI';c.textAlign='center'
    ;['Морф тела','С переносом лица',title?'Образец · '+title:'Образец'].forEach((label,i)=>{
      c.fillStyle=i===1?'#ffb35a':'#dcebf7';c.fillText(label,size*(i+.5),49)
    })
    const metrics=[]
    const angles=[0,Math.PI/2,Math.PI/4]
    for(const [row,angle] of angles.entries()){
      const views=heads.map(h=>project(h,angle))
      const y=75+row*(size+48)
      c.fillStyle='#233346';c.fillRect(0,y,canvas.width,48)
      c.fillStyle='#dae5f4';c.font='600 22px Segoe UI'
      c.fillText(['Спереди','Профиль','Три четверти'][row],canvas.width/2,y+31)
      views.forEach((v,i)=>render(c,v,i*size,y+48))
      const score=view=>{
        let total=0,common=0,sum=0
        for(let i=0;i<view.z.length;i++){
          const h=.60+(Math.floor(i/size)/size-.5)*span
          if(h>1.08)break
          const x=view.z[i],z=views[2].z[i]
          if(isFinite(x)||isFinite(z))total++
          if(isFinite(x+z)){common++;sum+=Math.abs(x-z)}
        }
        return {depthMM:sum*unit*b.height*1000/common,iou:common/total}
      }
      metrics.push({angle:angle*180/Math.PI,before:score(views[0]),after:score(views[1])})
    }
    window.sheet=canvas.toDataURL('image/png').split(',')[1]
    window.frameAt=t=>{
      const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d')
      canvas.width=size*3;canvas.height=size
      const h=surface(source,a,new SF.Glb(end).parts()[0],t)
      const scale=1+(1-t)*((1-a.frame.head.y)/unit-1)
      angles.forEach((angle,i)=>render(ctx,SF.projectHead(h,size,angle,0,.60*scale,span*scale,center*scale),size*i,0))
      return canvas.toDataURL('image/jpeg',.965).split(',')[1]
    }
    return metrics
  },title)
  console.log(metrics)
  fs.writeFileSync(path.join(dest,'report.json'),JSON.stringify({...stats,metrics},null,2))
  fs.writeFileSync(path.join(dest,'compare.png'),Buffer.from(await page.evaluate(()=>window.sheet),'base64'))
  if(!compact)for(const m of metrics)assert.ok(m.after.depthMM<m.before.depthMM && m.after.iou>m.before.iou)
  for(let k=0;k<=20;k++){
    const image=await page.evaluate(t=>window.frameAt(t),k/20)
    fs.writeFileSync(path.join(dest,'step'+k+'.jpg'),Buffer.from(image,'base64'))
  }
  return {...stats,metrics}
 }finally{await browser.close()}
}
module.exports={compareFace}
if(require.main===module)compareFace(...process.argv.slice(2,5).map(p=>path.resolve(p))).catch(e=>{console.error(e);process.exitCode=1})
