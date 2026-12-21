// node tool/tests/check_face_matrix.cjs <output> <body matrix> <fbx directory> [pairs...]
const {compareFace}=require('./check_face_transfer.cjs')
const fs=require('node:fs'),path=require('node:path')
const [dest,prior,models,...only]=process.argv.slice(2)
const {files,pairs}=JSON.parse(fs.readFileSync(path.join(prior,'matrix.json'),'utf8'))
const names=['Герой','Сильный','Гигант','Худой']

//#GPT: keep every result including regressions. Use the same registration
// and camera as the original pair. Reimport both neutral FBXs in Chrome.
async function run(){
 const ids=only.length?only:Object.keys(pairs)
 for(const id of ids){
  const [i,j]=id.split('_').map(Number)
  if(!pairs[id]?.checked.includes(100))throw Error('Missing control '+id)
  const start=Date.now()
  console.log('BEGIN',id)
  try {
   const r=await compareFace(path.join(dest,id),path.join(models,files[i]),path.join(models,files[j]),{
    baseline:path.join(prior,id+'_100.glb'),title:names[j],compact:true})
   if(r.folds||r.creases||r.outside>1e-6||r.distances.length!==80)throw Error('geometry '+id)
   console.log('DONE',id,Math.round((Date.now()-start)/1000))
  } catch(e) {console.error('FAILED',id,e);process.exitCode=1}
 }
}
run().catch(e=>{console.error(e);process.exitCode=1})
