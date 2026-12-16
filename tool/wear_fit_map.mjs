// Compact world-space bone motion and limb radii, shared by both SF3D equipment editors.
import {Rig,Skin,V,Q,readGLB,readClips,pose} from './anim_fix_core.mjs';
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const sides=['L','R'], core=['hips','spine','spine1','spine2','neck','head'];
const keys=[...core,...sides.flatMap(s=>['clav','arm','forearm','hand','thigh','shin','foot','toe'].map(k=>k+'_'+s))];
const nearest=(v,t)=>v.sort((a,b)=>a-b)[Math.floor((v.length-1)*t)];

//#GPT: Measure the rest mesh around each bone rather than assuming adult human proportions.
function measure(g,rig) {
  const skin=new Skin(g,rig), byNode=new Map();
  for(const key of keys) if(rig.sem[key]!=null) byNode.set(rig.sem[key],key);
  for(const key of keys) skin.sets[key]=[];
  skin.parts.forEach((p,i)=>{
    const step=Math.max(1,Math.floor(p.pos.length/90000));
    for(let n=0;n<p.pos.length/3;n+=step) {
      let best=0;
      for(let j=1;j<4;j++) if(p.wt[n*4+j]>p.wt[n*4+best]) best=j;
      const key=byNode.get(p.joints[p.jn[n*4+best]]);
      if(key) skin.sets[key].push([i,n]);
    }
  });
  const result={};
  for(const key of keys) {
    const id=rig.sem[key];
    if(id==null) continue;
    const pos=rig.rest.pos[id], part=key.split('_')[0], suffix=key.slice(part.length);
    const child={arm:'forearm',forearm:'hand',thigh:'shin',shin:'foot',foot:'toe',neck:'head',
      hips:'spine',spine:'spine1',spine1:'spine2',spine2:'neck',clav:'arm'}[part];
    const end=rig.rest.pos[rig.sem[child+suffix]];
    const axis=end?V.norm(V.sub(end,pos)):[0,1,0];
    const points=skin.points(rig.rest,key);
    const radial=points.map(p=>V.len(V.perp(V.sub(p,pos),axis))).filter(x=>x>1e-6&&Number.isFinite(x));
    const radius=radial.length>=8?nearest(radial,.58):0;
    result[key]={pos,radius,name:rig.names[id]};
  }
  return result;
}

//#GPT: Sample the entire available animation library and retain the strongest bends for inspection.
export function build(g,animated) {
  const rig=new Rig(g.json), bones=measure(g,rig), samples=[], peaks={}, extremes={};
  if(!bones.hips||!bones.neck) throw Error('Missing torso');
  function add(w,r,clip,frame,category) {
    const transforms={};
    for(const k of Object.keys(bones)) {
      const i=r.sem[k]; if(i==null)continue;
      const rot=Q.mul(w.rot[i],Q.conj(r.rest.rot[i]));
      transforms[k]=[...w.pos[i],...rot];
    }
    const sample={clip,frame,category,transforms};
    if(category)samples.push(sample);
    const pairs={elbow:['arm','forearm'],knee:['thigh','shin'],hip:['hips','thigh'],
      shoulder:['spine2','arm'],ankle:['shin','foot'],wrist:['forearm','hand'],neck:['spine2','head']};
    for(const [joint,pair] of Object.entries(pairs))for(const side of sides) {
      const [a,b]=pair.map(k=>transforms[k]||transforms[k+'_'+side]);
      if(!a||!b)continue;
      const angle=2*Math.acos(Math.min(1,Math.abs(a.slice(3).reduce((s,x,i)=>s+x*b[i+3],0))));
      const name=joint+'_'+side;
      if(angle>(peaks[name]||0))peaks[name]=angle;
      if(!category && angle>(extremes[name]?.angle||.08)) extremes[name]={angle,sample};
    }
  }
  add(rig.rest,rig,'',0,'rest');
  // Check intermediate positions as well as end stops, even for rigs with idle clips only.
  for(const [category,turns] of Object.entries({
    squat:[['thigh',-80],['shin',105]], elbows:[['forearm',-110]],
    front:[['arm',95]], raised:[['arm',110]], nod:[['head',38]],
    step:[['thigh',-46],['shin',52],['foot',-24]]})) {
    for(const fraction of [.33,.67,1]) {
      const local=rig.restLocals();
      for(const [bone,angle] of turns) for(const side of bone==='head'?['']:sides) {
        const id=rig.sem[side?bone+'_'+side:bone]; if(id==null) continue;
        const sign=side==='L'?1:-1;
        const axis=category==='raised'?[0,0,sign]:['front','elbows'].includes(category)?[0,-sign,0]:[1,0,0];
        const delta=Q.axis(axis,angle*Math.PI/180*fraction*(category==='step'&&side==='R'?-.5:1));
        const parent=rig.rest.rot[rig.parent[id]]||Q.id();
        local.r[id]=Q.mul(Q.mul(Q.mul(Q.conj(parent),delta),parent),local.r[id]);
      }
      add(rig.world(local),rig,'',Math.round(fraction*100),category);
    }
  }
  let frames=0,clips=0;
  if(animated) {
    const r=new Rig(animated.json);
    const same=Object.entries(bones).every(([k,b])=>r.sem[k]!=null&&V.dist(b.pos,r.rest.pos[r.sem[k]])<.002);
    if(same) for(const clip of readClips(animated)) {
      if(clip.name==='RESET')continue;
      clips++;
      for(let i=0;i<clip.frames;i+=Math.max(1,Math.floor(clip.frames/100))){
        add(r.world(pose(r,clip,i)),r,clip.name,Math.round((clip.t0+i/clip.fps)*30),null);
        frames++;
      }
    }
  }
  samples.push(...new Set(Object.values(extremes).map(v=>v.sample)));
  return {bones,peaks,samples,clips,frames};
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const [rig,out,anim]=process.argv.slice(2);
  const model=readGLB(readFileSync(rig));
  const map=build(model,anim?readGLB(readFileSync(anim)):model);
  writeFileSync(out,JSON.stringify(map,(k,v)=>typeof v==='number'?+v.toFixed(7):v));
}
