// Precompute lateral clearance for each separate shoulder shell in the head's rest frame.
import {Rig,Skin,V,Q,readGLB,readClips,pose} from './anim_fix_core.mjs';
import {readFileSync,writeFileSync} from 'node:fs';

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
function bake(model,piece) {
  const rig=new Rig(model.json), S=rig.sem, h=S.head, rest=rig.rest;
  if ([h,S.arm_L,S.arm_R,S.forearm_L,S.forearm_R,S.hips].includes(undefined)) return {};
  const span=V.dist(rest.pos[S.arm_L],rest.pos[S.arm_R])/2;
  if (span<1e-6) return {};
  const extent=profile(model,rig,span), sample=shells(piece,rig), clips={};
  for (const clip of readClips(model)) {
    if (clip.name==='RESET') continue;
    const rows=[];
    for (let f=0;f<clip.frames;f++) {
      const W=rig.world(pose(rig,clip,f)), p=W.pos;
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

const [model,piece,out,item]=process.argv.slice(2);
const clips=bake(readGLB(readFileSync(model)),readGLB(readFileSync(piece)));
writeFileSync(out,JSON.stringify({item,clips}));
console.log('HEAD_FIT_OK',Object.keys(clips).length);
