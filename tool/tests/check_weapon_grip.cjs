// node tool/tests/check_weapon_grip.cjs path/to/*_sword.glb ... (explicit paths)
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const front=path.resolve('tool/web/front')
const {buildSync}=require(front+'/node_modules/esbuild')
const mod={exports:{}}
new Function('module','require',buildSync({stdin:{
  contents:"export * from './glb';export * from './weaponGrip';",
  resolveDir:front+'/src/autoFit'},platform:'node',bundle:true,format:'cjs',write:false}).outputFiles[0].text)(mod,require)
const {Glb,weapons,measureHandle}=mod.exports
const load=f=>Uint8Array.from(fs.readFileSync(f)).buffer
const handles=new Map()
for(const name of weapons) {
  const prop=new Glb(load(front+'/public/grip/'+name+'.glb'))
  const handle=measureHandle(prop.pack(),name)
  assert.ok(handle.radius>.012 && handle.radius<.033)
  assert.ok(handle.sections.length===19 && handle.sections.every(x=>x>.01))
  // Changing shaft thickness must change contact radii even with the same item ID.
  prop.doc.nodes[0].scale=[.82,.82,1]
  const smaller=measureHandle(prop.pack(),name)
  assert.ok(Math.abs(smaller.radius/handle.radius-.82)<1e-5)
  handles.set(name,handle)
}
assert.equal(new Set([...handles.values()].map(h=>Math.round(h.radius*2000))).size,4)

//#GPT: ensure held motions contain the final curl on the selected hand
// and independent arm keys, with no duplicate targets or frame flips.
function check(file) {
  const g=new Glb(load(file)),doc=g.doc
  const h=doc.extras.sf3dWeapon
  assert.deepEqual(h,handles.get(h.name))
  const socket=doc.nodes.find(n=>n.name==='SF3D_Grip_'+h.side)
  assert.ok(socket.extras.units>0 && socket.extras.weapon===h.name)
  const clip=name=>doc.animations.find(c=>c.name===name)
  const read=(c,j)=>g.read(c.samplers[j.sampler].output,4)
  const grip=clip('Grip')
  const fingers=grip.channels.filter(c=>doc.nodes[c.target.node].name.includes(h.side+'Hand'))
  assert.equal(fingers.length,15)
  for(const name of ['Walk','Run','Squat','Punch']) {
    const held=clip(name+'_'+h.name)
    if(!clip(name)) continue
    const keys=new Map(held.channels.map(c=>[c.target.node+':'+c.target.path,c]))
    assert.equal(keys.size,held.channels.length)
    for(const f of fingers) {
      const row=keys.get(f.target.node+':rotation')
      assert.deepEqual(read(held,row),read(grip,f).slice(16,20))
    }
    if(!['Walk','Run'].includes(name))continue
    for(const joint of ['Arm','ForeArm','Hand']) {
      const id=doc.nodes.findIndex(n=>n.name?.endsWith(h.side+joint))
      const q=read(held,keys.get(id+':rotation'))
      assert.notDeepEqual(q,read(clip(name),clip(name).channels.find(c=>c.target.node===id && c.target.path==='rotation')))
      for(let i=0;i<q.length;i+=4) {
        const sample=q.slice(i,i+4)
        assert.ok(Math.abs(Math.hypot(...sample)-1)<1e-5)
        if(i)assert.ok(Math.abs(sample.reduce((a,x,k)=>a+x*q[i-4+k],0))>Math.cos(Math.PI/8),file+' '+name+' '+joint)
      }
    }
  }
  console.log(path.basename(file),h.side,Math.round(h.radius*2000),'mm OK')
}
for(const f of process.argv.slice(2))check(f)
