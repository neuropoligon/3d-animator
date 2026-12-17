// Precompute lateral clearance for each separate shoulder shell in the head's rest frame.
import {Rig,Skin,V,Q,readGLB,readClips,pose} from './anim_fix_core.mjs';
import {readFileSync,writeFileSync} from 'node:fs';

import {garment,missingJoint} from './wear_arm_fit.mjs';
import {fittedPoint,collarSamples,crownTurn,hingeTracks} from './wear_plate_fit.mjs';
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

//#GPT: When the folded arm brings the wrist to its own cap, slide the
// rigid shell back and up. Reject distant wrists and non-contacting rims.
export function wristClearance(panel,arm,wrist,up,span,offset) {
  if(!wrist || !panel?.length || span<=0) return offset;
  const away=V.sub(arm,wrist), reach=V.len(away)/span;
  if(reach>=.94 || reach<.001) return offset;
  let gap=Infinity;
  for(const p of panel) gap=Math.min(gap,V.dist(V.add(p,offset),wrist));
  const strength=Math.min(1,(.94-reach)/.12,Math.max(0,(.59-gap/span)/.19));
  const dir=V.norm(V.add(V.norm(away),V.mul(up,.42)));
  // Keep the rolled lip above the sleeve as the hand folds back.
  const push=V.add(V.mul(dir,.205),[0,.029,0]);
  const travel=Math.min(span*strength,Math.max(0,.25*span-V.len(offset))/V.len(push));
  return V.add(offset,V.mul(push,travel));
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
function shells(model,rig,fields=[]) {
  const src=new Rig(model.json), skin=new Skin(model,src);
  const ids=src.names.map(n=>rig.names.findIndex((v,i)=>v===n && rig.joints.has(i)));
  const parts={};
  skin.parts.forEach((p,i)=>{
    if (missingJoint(p,ids)!==null) return;
    const xs=p.pos.filter((v,j)=>j%3===0);
    const sign=xs.every(x=>x>0)?1:xs.every(x=>x<0)?-1:0;
    if (!sign) return;
    if(fields.length) {
      p.pos=p.pos.slice();
      for(let j=0;j<p.pos.length;j+=3) {
        const pos=fittedPoint(Array.from(p.pos.slice(j,j+3)),fields);
        for(let k=0;k<3;k++) p.pos[j+k]=pos[k];
      }
    }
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

//#GPT: Early sliding is for long shells. Short caps can expose the shoulder when shifted too soon.
export function slideFactor(extension, longShell) {
  const start=longShell ? .45 : .72;
  return Math.min(1,Math.max(0,(extension-start)/(longShell ? .20 : .18)));
}

//#GPT: A compact cap rolls inward with the upper arm when it crosses the chest.
// Follow that roll back out, or lift over the chest hardware along the collarbone's local up.
export function seatCap(panel, getHull, origin, span, offset, side, arm, rolled, up) {
  const unit=x=>Math.min(1,Math.max(0,x));
  const tilt=V.dot(rolled,side);
  const across=unit(-tilt/.35)*unit((.08-V.dot(side,arm))/.37);
  const twist=unit((1-V.dot(rolled,up))/.8);
  const seat=V.add(offset,V.mul(rolled,-span*.19*twist*across));
  const lift=(1-across)*unit((.88-tilt)/.22);
  if (!lift) return seat;
  const dir=V.norm(V.add(up,V.mul(side,.45)));
  const gap=shellSlide(panel,getHull(),dir,origin,span,seat);
  return V.add(seat,V.mul(dir,gap*lift));
}

//#GPT: Use the moving collar, including rigid straps, as a second contact plane.
export function collarSlide(panel, hull, origin, span, offset, side, up) {
  const away=V.norm(V.add(side,V.mul(up,.75)));
  const gap=shellSlide(panel,hull,away,origin,span,offset);
  // Existing head clearance may already have lifted the cap off its support.
  const reach=Math.min(gap,span*.075,Math.max(0,span*.14-V.len(offset)));
  return V.add(offset,V.mul(away,reach));
}

//#GPT: Bake the correction into the paired track only, so removing the chest releases it.
function bake(model,piece,layer=null) {
  const rig=new Rig(model.json), S=rig.sem, h=S.head, rest=rig.rest;
  if ([h,S.arm_L,S.arm_R,S.forearm_L,S.forearm_R,S.hips].includes(undefined)) return {};
  const span=V.dist(rest.pos[S.arm_L],rest.pos[S.arm_R])/2;
  if (span<1e-6) return {};
  const extent=profile(model,rig,span), sample=shells(piece,rig,layer?.fields), clips={};
  const collar=parts=>collarSamples(parts,(rest.pos[S.arm_L][1]+rest.pos[S.arm_R][1])/2,span);
  const chest=layer ? garment(layer.model,rig,layer.fields?.length?collar:null) : null;
  const collarMesh=layer && !layer.fields?.length ? garment(layer.model,rig,collar) : chest;
  const longShell={};
  if(chest) {
    const bind=sample(rest);
    for(const [sign,side] of [[1,'L'],[-1,'R']]) {
      const start=rest.pos[S['arm_'+side]], bone=V.sub(rest.pos[S['forearm_'+side]],start);
      longShell[sign]=bind[sign]?.some(v=>V.dot(V.sub(v,start),bone)>.60*V.dot(bone,bone));
    }
  }
  for (const clip of readClips(model)) {
    const tracks=Object.entries(layer?.clips[clip.name]?.tracks||{}).map(([name,qs])=>[rig.names.indexOf(name),qs]);
    if (clip.name==='RESET') continue;
    const rows=[], hinges=[];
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
        let hull,lip;
        for(const [i,sign,side] of [[0,1,'L'],[1,-1,'R']]) {
          const bone=S['arm_'+side], arm=p[bone], dir=V.mul(lateral,sign);
          const axis=V.norm(V.sub(p[S['forearm_'+side]],arm));
          const factor=slideFactor(V.dot(dir,axis),longShell[sign]);
          const slide=factor && V.len(offsets[i])<span*.11;
          const parent=rig.parent[bone];
          const compact=!longShell[sign] && parent>=0;
          if (!slide && !compact) continue;
          panels??=sample(W);
          if(!panels[sign]) continue;
          const getHull=()=>hull??=chest(W);
          if (slide) {
            const d=shellSlide(panels[sign],getHull(),dir,arm,span,offsets[i]);
            const reach=Math.min(d,span*.11-V.len(offsets[i]));
            offsets[i]=V.add(offsets[i],V.mul(dir,reach*factor));
          }
          if (compact) {
            const localUp=id=>Q.rot(Q.mul(W.rot[id],Q.conj(rest.rot[id])),[0,1,0]);
            const normal=localUp(parent);
            offsets[i]=seatCap(panels[sign],getHull,arm,span,offsets[i],dir,axis,localUp(bone),normal);
            lip??=collarMesh===chest?getHull():collarMesh(W);
            offsets[i]=collarSlide(panels[sign],lip,arm,span,offsets[i],dir,normal);
          }
        }
      }
      if(layer?.fields?.length) {
        const lateral=V.norm(V.sub(p[S.arm_L],p[S.arm_R]));
        hinges.push(['L','R'].map((side,i)=>{
          const bone=S['arm_'+side], pivot=p[bone], parent=rig.parent[bone];
          const dir=V.mul(lateral,i?-1:1);
          const normal=parent<0?up:Q.rot(Q.mul(W.rot[parent],Q.conj(rest.rot[parent])),[0,1,0]);
          const arm=V.norm(V.sub(p[S['forearm_'+side]],pivot));
          return [pivot,crownTurn(arm,dir,normal,offsets[i],span)];
        }));
      }
      if (!chest) {
        for(const [i,sign,side] of [[0,1,'L'],[1,-1,'R']]) {
          const wrist=p[S['hand_'+side]], arm=p[S['arm_'+side]];
          if (!wrist || V.dist(wrist,arm)>=span*.94) continue;
          panels??=sample(W);
          offsets[i]=wristClearance(panels[sign],arm,wrist,up,span,offsets[i]);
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
    const result={fps:clip.fps,start:clip.t0,offsets:smooth};
    if(hinges.some(row=>row.some(h=>V.len(h[1])>.001))) {
      result.hinges=hinges.map((row,i)=>row.map(([pivot],side)=>{
        let turn=[0,0,0];
        for(let k=-2;k<=2;k++)
          turn=V.add(turn,V.mul(hinges[Math.max(0,Math.min(rows.length-1,i+k))][side][1],(3-Math.abs(k))/9));
        return [...pivot,...turn];
      }));
    }
    clips[clip.name]=result;
  }
  return clips;
}

//#GPT: Keep the original head-only track when a compatible chest piece is unavailable.
if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const [model,piece,out,item,chest,arm,clearance]=process.argv.slice(2);
  const body=readGLB(readFileSync(model)), caps=readGLB(readFileSync(piece));
  const result={item,clips:bake(body,caps)};
  if(chest && arm) {
    try {
      const data=JSON.parse(readFileSync(arm,'utf8'));
      const layer={model:readGLB(readFileSync(chest)),clips:data.clips};
      const clips=bake(body,caps,layer);
      result.layer={item:data.item,clips};
      if(clearance) {
        const fields=JSON.parse(readFileSync(clearance,'utf8')).profiles?.[data.item]?.shell;
        if(fields?.length) hingeTracks(clips,bake(body,caps,{...layer,fields}));
      }
    } catch (error) {
      console.log('SHOULDER_LAYER_SKIPPED',error.message);
    }
  }
  writeFileSync(out,JSON.stringify(result));
  console.log('HEAD_FIT_OK',Object.keys(result.clips).length);
}
