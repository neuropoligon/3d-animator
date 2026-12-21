// Save /api/char/body.glb as <output>/goblin.glb before preparing the sources.
// node tool/tests/species_faces.cjs <output> prepare
// Then run twice with mode body and face, followed by measure_species_faces.cjs.
// node tool/tests/species_faces.cjs <output> <mode> 0_1 1_0 0_2 2_0 1_2 2_1
const fs=require('node:fs'),path=require('node:path')
const front=path.resolve('tool/web/front'),es=require(front+'/node_modules/esbuild')
const mod={exports:{}}
new Function('module','require',es.buildSync({loader:{'.jpg':'dataurl'},
 stdin:{contents:['anatomy','glb','rig','../screens/exportFantasy','../components/fantasyProportions','../screens/exportHuman','faceMap','faceSurface','faceShade','convert'].map(s=>"export * from './"+s+"'").join(';'),resolveDir:front+'/src/autoFit'},platform:'node',bundle:true,format:'cjs',write:false
}).outputFiles[0].text)(mod,require)
const {Glb,bake,convert,morphFile}=mod.exports
const load=name=>Uint8Array.from(fs.readFileSync(name+'.glb')).buffer
const [dest,mode,...pairs]=process.argv.slice(2)
const paths=[dest+'/goblin','work/body_morph/orc/evolved','work/body_morph/human/male']

const {exportFantasy,bases,exportHuman}=mod.exports
const save=(name,data)=>fs.writeFileSync(dest+'/'+name+'.glb',new Uint8Array(data))
//#GPT: use the same zero-slider mesh and attached body clips as the constructor.
function prepare(){
 for(const [i,p] of paths.entries()){
   const key=['goblin','orc','human'][i]
   const bytes=i===2?exportHuman(load('work/body_morph/human/male_motion'),{}):
     exportFantasy(load(p),{lean:0,full:0,muscle:0},bases[key],load('work/body_morph/orc/'+key+'_clips'))
   save('base'+i,bytes)
   const g=new Glb(bytes)
   console.log(key,g.parts().length,g.doc.animations.map(a=>a.name))
 }
}
if(mode==='prepare')prepare()
for(const id of pairs){
 const [i,j]=id.split('_').map(Number)
 console.time(id)
 try{
   const src=load(dest+'/base'+i),goal=load(paths[j])
   const fit=convert(src,goal,mode==='face')
   console.log(id,fit.face,fit.folds,fit.creases,fit.vertices,fit.patches)
   save(mode+id,bake(src,fit,1))
   if(mode==='face'){
     save('morph'+id,morphFile(fit))
     fs.writeFileSync(dest+'/fit'+id+'.json',JSON.stringify({face:fit.face,folds:fit.folds,creases:fit.creases,vertices:fit.vertices,bones:fit.bones,clips:fit.clips}))
   }
 }catch(e){console.error(id,e.stack);process.exitCode=1}
 console.timeEnd(id)
}