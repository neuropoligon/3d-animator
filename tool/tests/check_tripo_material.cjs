// node tool/tests/check_tripo_material.cjs <Tripo FBX> [more FBX files ...]
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const front=path.resolve('tool/web/front'),es=require(front+'/node_modules/esbuild')
const {chromium}=require(process.env.SF3D_PLAYWRIGHT||'playwright')
const dir=front+'/src/autoFit'
const js=es.buildSync({
  stdin:{contents:"export * from './fbx';export * from './glb';export * from './rig';export * from 'three'",resolveDir:dir},
  platform:'browser',format:'iife',globalName:'SF',bundle:true,write:false
}).outputFiles[0].text

//#GPT: round-trip real Mixamo files through the same browser import as AutoFit.
async function check(files){
  assert.ok(files.length)
  const b=await chromium.launch({channel:'chrome',args:['--disable-gpu']})
  try{
    const p=await b.newPage()
    await p.setContent('<input type=file multiple>')
    await p.addScriptTag({content:js})
    await p.locator('input').setInputFiles(files)
    for(const [i,name] of files.entries()){
      const result=await p.evaluate(async index=>{
        const file=document.querySelector('input').files[index]
        const data=await SF.fbx(await file.arrayBuffer())
        const g=new SF.Glb(data)
        SF.checkRig(g)
        const m=g.doc.materials[0],pbr=m.pbrMetallicRoughness
        window.converted=data
        return {pbr,normal:m.normalTexture,images:g.doc.images?.length,joints:g.doc.skins[0].joints.length}
      },i)
      const {pbr,normal,images,joints}=result
      assert.equal(pbr.metallicFactor,0,name)
      assert.equal(pbr.roughnessFactor,.9,name)
      assert.deepEqual(pbr.baseColorFactor??[1,1,1,1],[1,1,1,1])
      assert.ok(images>=2&&normal&&pbr.baseColorTexture)
      console.log(path.basename(name),joints,images,pbr.metallicFactor,pbr.roughnessFactor)
      if(!i&&process.env.SF3D_TEST_GLB){
        const transfer=p.waitForEvent('download')
        await p.evaluate(()=>{
          const link=document.createElement('a')
          link.download='import.glb'
          link.href=URL.createObjectURL(new Blob([window.converted]))
          link.click()
        })
        await (await transfer).saveAs(process.env.SF3D_TEST_GLB)
      }
    }
  }finally{await b.close()}
}
check(process.argv.slice(2)).catch(e=>{console.error(e);process.exitCode=1})
