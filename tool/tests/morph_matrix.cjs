// From SF3D root: node tool/tests/morph_matrix.cjs <output> <model1.fbx> ... <model4.fbx>
// Playwright must be resolvable by Node or supplied via SF3D_PLAYWRIGHT.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const es=require(path.resolve('tool/web/front/node_modules/esbuild'))
const {chromium}=require(process.env.SF3D_PLAYWRIGHT||'playwright')
const [dest,...files]=process.argv.slice(2).map(p=>path.resolve(p))
assert.ok(files.length===4 && new Set(files).size===4,'expected four different FBXs')
const dir=path.resolve('tool/web/front/src/autoFit')
const compile=options=>es.buildSync({...options,platform:'browser',format:'iife',bundle:true,write:false}).outputFiles[0].text
const js=compile({stdin:{contents:['fbx','glb','handRig','convert','mixamoMotion','rig'].map(n=>"export * from './"+n+"'").join(';'),resolveDir:dir},globalName:'SF'})
const worker=compile({entryPoints:[dir+'/fit.worker.ts']})
const levels=[25,50,75,100]
fs.mkdirSync(dest,{recursive:true})

//#GPT: use the same FBX reader, base-hand pass, motion transfer, fit worker and bake as AutoFit.
async function main(){
 const browser=await chromium.launch({channel:'chrome',args:['--disable-gpu']})
 const summary={files:files.map(p=>path.basename(p)),sources:[],levels,pairs:{}}
 const write=()=>fs.writeFileSync(path.join(dest,'matrix.json'),JSON.stringify(summary,null,2))
 try{
  const page=await browser.newPage()
  page.on('pageerror',err=>console.error(err))
  await page.setContent('<input type=file multiple>')
  await page.addScriptTag({content:js})
  await page.locator('input').setInputFiles([...files,path.resolve('work/body_morph/orc/goblin_clips.glb')])
  await page.evaluate(code=>{
    window.files=document.querySelector('input').files
    window.motion=URL.createObjectURL(window.files[4])
    window.workerURL=URL.createObjectURL(new Blob([code],{type:'text/javascript'}))
  },worker)
  async function save(name){
    const r=page.waitForEvent('download')
    await page.evaluate(()=>{
      const a=document.createElement('a')
      a.href=URL.createObjectURL(new Blob([window.result]))
      a.download='model.glb';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
    })
    await (await r).saveAs(path.join(dest,name+'.glb'))
  }
  for(let i=0;i<4;i++){
    const source=await page.evaluate(async i=>{
      const raw=await SF.fbx(await window.files[i].arrayBuffer())
      const original=new SF.Glb(raw)
      SF.checkRig(original)
      window.src=window.result=await SF.mixamoMotion(SF.completeHands(raw),window.motion)
      const g=new SF.Glb(window.src)
      return {rawBones:original.doc.skins[0].joints.length,bones:g.doc.skins[0].joints.length,
        hands:g.doc.extras?.sf3dHands,clips:g.doc.animations?.map(c=>c.name),vertices:g.parts()[0].points.length/3}
    },i)
    console.log('base',i,JSON.stringify(source));summary.sources.push(source);write()
    await save('base'+i)
    for(let j=0;j<4;j++) if(i!==j){
      const key=i+'_'+j
      try{
        const stats=await page.evaluate(async j=>{
          const target=await SF.fbx(await window.files[j].arrayBuffer())
          const w=new Worker(window.workerURL)
          try{
            const fit=await new Promise((ok,fail)=>{
              w.onmessage=e=>e.data.fit?ok(e.data.fit):fail(Error(e.data.error))
              w.onerror=e=>fail(Error(e.message))
              w.postMessage({source:window.src,target})
            })
            window.fit=fit
            const {vertices,bones,folds,first,creases,patches,fingers,a,b,size,ratios}=fit
            return {vertices,bones,folds,first,creases,patches,fingers,a,b,size,ratios}
          }finally{w.terminate()}
        },j)
        summary.pairs[key]={...stats,checked:[]}
        // Retain a corrected 0% export independently of the raw input.
        if(j===(i===0?1:0)){
          await page.evaluate(()=>{window.result=SF.bake(window.src,window.fit,0)})
          await save('neutral'+i)
        }
        for(const level of levels){
          await page.evaluate(level=>{window.result=SF.bake(window.src,window.fit,level/100)},level)
          await save(key+'_'+level)
          summary.pairs[key].checked.push(level)
        }
        console.log(key,'folds',stats.folds,'creases',stats.creases,'patches',stats.patches)
      }catch(e){summary.pairs[key]={error:e.message};console.error(key,e.message);process.exitCode=1}
      write()
    }
  }
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
