// node tool/tests/check_face_map.cjs <output> <model1.fbx> ... <model4.fbx>
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict')
const [dest,...files]=process.argv.slice(2).map(p=>path.resolve(p))
const front=path.resolve('tool/web/front'),es=require(front+'/node_modules/esbuild')
const {chromium}=require(process.env.SF3D_PLAYWRIGHT||'playwright')
const dict=JSON.parse(fs.readFileSync('tool/lang/ru.json','utf8'))
const js=es.buildSync({loader:{'.jpg':'dataurl'},format:'iife',platform:'browser',globalName:'SF',jsx:'automatic',bundle:true,write:false,
  stdin:{loader:'tsx',resolveDir:front+'/src/autoFit',contents:`
    export * from './fbx';export * from './glb';export * from './faceMap';export * from './facePaint'
    import {FaceInspector} from './FaceInspector'
    import {I18nProvider} from '../i18n'
    import {MantineProvider} from '@mantine/core'
    import {createRoot} from 'react-dom/client'
    export function open(a,b){
      createRoot(document.querySelector('main')).render(<MantineProvider defaultColorScheme="dark">
      <I18nProvider initial="ru" langs={{}}><FaceInspector source={a} target={b} view="source"/></I18nProvider></MantineProvider>)
    }`}}).outputFiles[0].text
//#GPT: exercise the browser FBX converter and reconstruct every exported
// landmark from the original indexed triangles, independently of the raster.
async function main(){
 assert.equal(files.length,4)
 fs.mkdirSync(dest,{recursive:true})
 const browser=await chromium.launch({channel:'chrome',args:['--disable-gpu']})
 try{
  const page=await browser.newPage({viewport:{width:1540,height:940}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
  await page.route('**/*',route=>route.fulfill(route.request().url().includes('i18n')?
    {json:{text:dict}}:{contentType:'text/html',body:'<main></main><input type=file multiple hidden>'}))
  await page.goto('http://sf3d.test/')
  await page.addStyleTag({path:front+'/node_modules/@mantine/core/styles.css'})
  await page.addScriptTag({content:js})
  await page.locator('input').setInputFiles(files)
  let ids
  for(let i=0;i<files.length;i++){
    const {marks,grid,max,unique}=await page.evaluate(async i=>{
      const file=document.querySelector('input').files[i],bytes=await SF.fbx(await file.arrayBuffer())
      const original=bytes.slice(0)
      const g=new SF.Glb(bytes),parts=g.parts()
      const map=window.map=SF.faceMap(bytes)
      const input=new Uint8Array(bytes);if(!new Uint8Array(original).every((v,k)=>input[k]===v))throw Error('changed input')
      if(i<2)(window.assets??=[]).push({bytes,name:file.name})
      let max=0
      for(const a of [...map.marks,...map.dense]){
        const p=parts.find(p=>p.mesh===a.mesh && p.part===a.part)
        const sum=a.weights.reduce((s,v)=>s+v,0)
        if(a.weights.some(w=>w<0)||Math.abs(sum-1)>1e-6)throw Error('weights')
        for(let j=0;j<3;j++){
          const xyz=a.weights.reduce((s,v,k)=>s+v*p.points[p.indices[3*a.triangle+k]*3+j],0)
          max=Math.max(max,Math.abs(a.xyz[j]-xyz))
        }
      }
      window.data=SF.faceData(map,file.name)
      return {marks:map.marks.map(m=>m.name),grid:map.dense.length,max,unique:new Set(map.dense.map(a=>a.xyz.join())).size}
    },i)
    console.log(i,marks.length,grid,unique,max)
    assert.ok(max<1e-6 && marks.length>60 && unique===grid && grid===2401)
    if(ids)assert.deepEqual(marks,ids)
    ids=marks
    fs.writeFileSync(path.join(dest,'face'+i+'.json'),await page.evaluate(()=>JSON.stringify(window.data)))
    for(const layer of ['marks','dense','clean']){
      const image=await page.evaluate(({layer,dict})=>{
        const out=document.createElement('canvas'),v=document.createElement('canvas')
        out.width=1800;out.height=730;v.width=v.height=600
        const c=out.getContext('2d')
        c.fillStyle='#111b28';c.fillRect(0,0,out.width,out.height)
        c.font='600 25px Segoe UI';c.fillStyle='#f7b664'
        c.fillText('SF3D    /    '+window.data.source.replace(/\.fbx$/i,''),24,37)
        c.fillStyle='#d5e5f7';c.fillText(dict['web.fmap_'+layer],1480,37)
        for(const [k,view] of ['front','three','side'].entries()){
          SF.paintFace(v,window.map,Math.PI*k*.25,layer)
          c.drawImage(v,600*k,72)
          c.font='21px Segoe UI';c.fillStyle='#b8d5ef';c.fillText(dict['web.fmap_'+view],600*k+25,78)
        }
        let x=25
        if(layer==='marks')for(const [key,color] of Object.entries(SF.colors)){
          c.fillStyle=color;c.beginPath();c.arc(x+5,701,6,0,Math.PI*2);c.fill()
          c.fillStyle='#b8d5ef';const s=dict['web.fmap_'+key];c.fillText(s,x+25,708)
          x+=c.measureText(s).width+67
        }
        return out.toDataURL('image/png').split(',')[1]
      },{layer,dict})
      fs.writeFileSync(path.join(dest,layer+i+'.png'),Buffer.from(image,'base64'))
    }
  }
  await page.evaluate(()=>SF.open(...window.assets))
  await page.getByRole('button',{name:dict['web.fmap_title']}).click()
  const modal=page.getByRole('dialog')
  await modal.getByText(path.basename(files[0]),{exact:true}).waitFor()
  await modal.getByText(dict['web.mfit_b'],{exact:true}).click()
  await modal.getByText(path.basename(files[1]),{exact:true}).waitFor()
  await modal.getByText(dict['web.fmap_dense'],{exact:true}).click()
  await modal.getByText(dict['web.fmap_grid']).waitFor()
  await page.screenshot({path:path.join(dest,'window.png')})
  const download=page.waitForEvent('download')
  await modal.getByRole('button',{name:dict['web.fmap_save']}).click()
  const file=await download
  assert.deepEqual(fs.readFileSync(await file.path()),fs.readFileSync(path.join(dest,'face1.json')))
  assert.deepEqual(errors,[])
  console.log('FaceInspector OK')
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
