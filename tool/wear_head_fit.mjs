// Precompute lateral clearance for each separate shoulder shell in the head's rest frame.
import {Rig,Skin,V,Q,readGLB,readClips,pose} from './anim_fix_core.mjs';
import {readFileSync,writeFileSync} from 'node:fs';

import {garment} from './wear_arm_fit.mjs';
import {pathToFileURL} from 'node:url';

//#GPT: Measure the inner lip against the animated torso in a shoulder-relative frame.
// Ignore isolated studs and limit travel so a shell cannot leave the upper arm.
export function shellSlide(panel, hull, axis, origin, span, headMove) {
  const local=p=>V.sub(p,origin);
  const step=span*.11, up=V.norm(V.cross(axis,Math.abs(axis[1])<.9?[0,1,0]:[0,0,1]));
  const forward=V.cross(axis,up);
  const cell=p=>[Math.round(V.dot(p,up)/step),Math.round(V.dot(p,forward)/step)];
  const grid=new Map();
  for(const p of hull) {
    const v=local(p), depth=V.dot(v,axis);
    if(depth<-.65*span || depth>.6*span) continue;
    const [y,z]=cell(v), k=y*1024+z;
    grid.set(k,Math.max(grid.get(k)??-Infinity,depth));
  }
  const hits=[];
  for(const p of panel) {
    const v=V.add(local(p),headMove), depth=V.dot(v,axis);
    if(depth<-.65*span || depth>.6*span) continue;
    const [y,z]=cell(v), overlap=grid.get(y*1024+z)-depth;
    if(overlap>0) hits.push(overlap);
  }
  if(hits.length<4) return 0;
  hits.sort((a,b)=>b-a);
  return Math.min(span*.11,hits[3]) * Math.min(1,(hits.length-3)/8);
}

//#GPT: sample the character's own lateral profile including protruding ears.
function profile(model,rig,span) {
  const head=rig.sem.head, origin=rig.rest.pos[head], skin=new Skin(model,rig);
  const step=span*.06, cells=new Map();
  skin.sets.face=[];
  skin.parts.forEach((p,i)=>{
    for (let j=0;j<p.jn.length;j++) if (p.joints[p.jn[j]]===head && p.wt[j]>.45)
      skin.sets.face.push([i,Math.floor(j/4)]);
  });
  const key=(y,z,sign)=>sign*1000000+1000*Math.round(y/step)+Math.round(z/step);
  for (const point of skin.points(rig.rest,'face')) {
    const [x,y,z]=V.sub(point,origin);
    if (Math.abs(x)<.27*span || Math.abs(x)>1.3*span) continue;
    for (let i=-1;i<=1;i++) for (let j=-1;j<=1;j++) {
      const k=key(y+i*step,z+j*step,Math.sign(x));
      cells.set(k,Math.max(cells.get(k)||0,Math.abs(x)));
    }
  }
  return (v,sign)=>cells.get(key(v[1],v[2],sign))||0;
}

//#GPT: a single translation per shell preserves the rigid shape. Ignore joined bilateral meshes.
function shells(model,rig) {
  const src=new Rig(model.json), skin=new Skin(model,src);
  const ids=src.names.map(n=>rig.names.findIndex((v,i)=>v===n && rig.joints.has(i)));
  const parts={};
  skin.parts.forEach((p,i)=>{
    if (p.joints.some(id=>ids[id]<0)) return;
    const xs=p.pos.filter((v,j)=>j%3===0);
    const sign=xs.every(x=>x>0)?1:xs.every(x=>x<0)?-1:0;
    if (!sign) return;
    const group=skin.sets[sign]??=[];
    const step=Math.max(1,Math.floor(xs.length/900));
    for (let j=0;j<xs.length;j+=step) group.push([i,j]);
    parts[sign]=true;
  });
  return W=>{
    const sk=Object.fromEntries(['pos','rot','scl'].map(k=>[k,ids.map(i=>W[k][i])]));
    const out={};
    for (const k of Object.keys(parts)) out[k]=skin.points(sk,k);
    return out;
  };
}

//#GPT: evaluate only while the arm is raised, ease into contact over nearby samples.
function bake(model,piece,layer=null) {
  const rig=new Rig(model.json), S=rig.sem, h=S.head, rest=rig.rest;
  if ([h,S.arm_L,S.arm_R,S.forearm_L,S.forearm_R,S.hips].includes(undefined)) return {};
  const span=V.dist(rest.pos[S.arm_L],rest.pos[S.arm_R])/2;
  if (span<1e-6) return {};
  const extent=profile(model,rig,span), sample=shells(piece,rig), clips={};
  const chest=layer ? garment(layer.model,rig) : null;
  for (const clip of readClips(model)) {
    const tracks=Object.entries(layer?.clips[clip.name]?.tracks||{}).map(([name,qs])=>[rig.names.indexOf(name),qs]);
    if (clip.name==='RESET') continue;
    const rows=[];
    for (let f=0;f<clip.frames;f++) {
      const P=pose(rig,clip,f);
      for(const [id,qs] of tracks) if(id>=0 && qs[f]) P.r[id]=Q.mul(qs[f],P.r[id]);
      const W=rig.world(P), p=W.pos;
      const up=V.norm(V.sub(p[h],p[S.hips]));
      const rot=Q.mul(W.rot[h],Q.conj(rest.rot[h])), inv=Q.conj(rot);
      const offsets=[[0,0,0],[0,0,0]];
      let panels;
      for (const [i,sign,side] of [[0,1,'L'],[1,-1,'R']]) {
        const axis=V.norm(V.sub(p[S['forearm_'+side]],p[S['arm_'+side]]));
        const lift=Math.max(0,Math.min(1,(V.dot(axis,up)+.35)/.6));
        if (!lift) continue;
        panels??=sample(W);
        let move=0;
        for (const point of panels[sign]||[]) {
          const v=Q.rot(inv,V.sub(point,p[h])), x=sign*v[0];
          if (x<0 || x>span) continue;
          const width=extent(v,sign);
          if (width) move=Math.max(move,width+.04*span-x);
        }
        offsets[i]=Q.rot(rot,[sign*lift*Math.min(move,span*.21),0,0]);
      }
      //#GPT: The application bakes the pair. The viewer only selects the matching track.
      if(chest) {
        const lateral=V.norm(V.sub(p[S.arm_L],p[S.arm_R]));
        let hull;
        for(const [i,sign,side] of [[0,1,'L'],[1,-1,'R']]) {
          const arm=p[S['arm_'+side]], dir=V.mul(lateral,sign);
          const extension=V.dot(dir,V.norm(V.sub(p[S['forearm_'+side]],arm)));
          if(extension<=.72 || V.len(offsets[i])>=span*.11) continue;
          panels??=sample(W);
          if(!panels[sign]) continue;
          hull??=chest(W);
          const d=shellSlide(panels[sign],hull,dir,arm,span,offsets[i]);
          const reach=Math.min(d,span*.11-V.len(offsets[i]));
          offsets[i]=V.add(offsets[i],V.mul(dir,reach*Math.min(1,(extension-.72)/.18)));
        }
      }
      rows.push(offsets);
    }
    if (!rows.some(row=>row.some(v=>V.len(v)>span*.005))) continue;
    const smooth=rows.map((row,i)=>row.map((v,j)=>{
      let sum=[0,0,0];
      for (let k=-2;k<=2;k++) sum=V.add(sum,V.mul(rows[Math.max(0,Math.min(rows.length-1,i+k))][j],(3-Math.abs(k))/9));
      return sum;
    }));
    clips[clip.name]={fps:clip.fps,start:clip.t0,offsets:smooth};
  }
  return clips;
}

//#GPT: Keep the original head-only track when a compatible chest piece is unavailable.
if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const [model,piece,out,item,chest,arm]=process.argv.slice(2);
  const body=readGLB(readFileSync(model)), caps=readGLB(readFileSync(piece));
  const result={item,clips:bake(body,caps)};
  if(chest && arm) {
    try {
      const data=JSON.parse(readFileSync(arm,'utf8'));
      result.layer={item:data.item,clips:bake(body,caps,{model:readGLB(readFileSync(chest)),clips:data.clips})};
    } catch (error) {
      console.log('SHOULDER_LAYER_SKIPPED',error.message);
    }
  }
  writeFileSync(out,JSON.stringify(result));
  console.log('HEAD_FIT_OK',Object.keys(result.clips).length);
}
