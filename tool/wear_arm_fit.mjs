// Offline arm clearance for SF3D motion previews. All distances are in the model's units.
import {readFileSync, writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {Rig, Skin, V, Q, readGLB, readClips, pose, ikTo} from './anim_fix_core.mjs';
import {selectTracks} from './wear_arm_selection.mjs';

const zero = [0,0,0];
const clamp = (x,lo,hi) => Math.min(hi,Math.max(lo,x));
const turn = Math.PI / 180;

//#GPT: sample supporting planes from the fitted torso in the current pose, excluding arm accessories.
function hull(points, up, right) {
  const front = V.norm(V.cross(right,up)), planes = [];
  for (const slope of [-1,-0.45,0,0.45,1]) {
    for (let i=0;i<16;i++) {
      const t = i*Math.PI/8;
      const n = V.norm(V.add(V.mul(up,slope),V.add(V.mul(right,Math.cos(t)),V.mul(front,Math.sin(t)))));
      planes.push({n,d:-Infinity});
    }
  }
  planes.push({n:up,d:-Infinity},{n:V.mul(up,-1),d:-Infinity});
  for (const p of points) for (const plane of planes) plane.d = Math.max(plane.d,V.dot(p,plane.n));
  return planes;
}

//#GPT: test the forearm along its length, plus the heel of the palm.
function contact(planes, elbow, wrist, palm, radius) {
  let depth = 0, normal = zero;
  for (const f of [0,0.25,0.5,0.75,1,1.25]) {
    const p = f>1 ? V.add(wrist,palm) : V.lerp(elbow,wrist,f);
    let gap = -Infinity, axis;
    for (const {n,d} of planes) {
      const g = V.dot(p,n)-d;
      if (g>gap) { gap=g; axis=n; }
    }
    const overlap = radius*(1-0.18*Math.min(1,f))-gap;
    if (overlap>depth) { depth=overlap; normal=axis; }
  }
  return {depth,normal};
}

//#GPT: try a fixed wrist first. Only move a blocked target within the original reach.
export function solve(planes,A,B,C,palm,radius) {
  const a=V.dist(A,B), b=V.dist(B,C), u=V.norm(V.sub(C,A)), bend=V.perp(V.sub(B,A),u);
  const initial=contact(planes,B,C,palm,radius);
  const best={shift:zero,tw:0,before:initial.depth,depth:initial.depth,cost:initial.depth*8};
  if (initial.depth < radius*0.08 || V.len(bend)<a*0.09) return best;
  const limit=b*0.55;
  function trial(shift,tw) {
    const T=V.add(C,shift), d=V.dist(T,A);
    if (d>=0.9995*(a+b) || d<=Math.abs(a-b)+0.01*b) return null;
    const axis=V.norm(V.sub(T,A)), x=(a*a+d*d-b*b)/(2*d);
    const v=Q.rot(Q.axis(axis,tw),Q.rot(Q.fromTo(u,axis),V.norm(bend)));
    const E=V.add(A,V.add(V.mul(axis,x),V.mul(v,Math.sqrt(Math.max(0,a*a-x*x)))));
    const hit=contact(planes,E,T,palm,radius);
    const cost=hit.depth*8+V.len(shift)+0.27*V.dist(E,B)+0.06*b*Math.abs(tw);
    if (cost<best.cost) Object.assign(best,{shift,tw,depth:hit.depth,cost});
    return hit;
  }
  for (const deg of [0,5,-5,10,-10,15,-15,20,-20,25,-25,30,-30]) trial(zero,deg*turn);
  // Keep wrist targets locked for shallow contacts, including close two-hand poses.
  if (best.depth<radius*0.03 || initial.depth<0.30*b) return best;
  for (const deg of [0,10,-10,20,-20,30,-30]) {
    let shift=zero;
    for (let i=0;i<6;i++) {
      const hit=trial(shift,deg*turn);
      if (!hit || hit.depth<radius*0.02) break;
      shift=V.add(shift,V.mul(hit.normal,hit.depth+radius*0.04));
      if (V.len(shift)>limit) shift=V.mul(V.norm(shift),limit);
    }
  }
  return best;
}

//#GPT: Exporters can retain unused facial joints in a garment's skin table.
export function missingJoint(part, indices) {
  for (let k=0;k<part.wt.length;k++) {
    if (part.wt[k]<=0) continue;
    const id=part.joints[part.jn[k]];
    if (!(indices[id]>=0)) return id ?? -1;
  }
  return null;
}

//#GPT: map each garment joint by name, never assume that the glTF node order matches.
export function garment(g,rig,samples=null) {
  const src=new Rig(g.json), skin=new Skin(g,src);
  if(samples) {
    const points=samples(skin.parts);
    if(points.length>=12) skin.sets.torso=points;
  }
  if (!skin.sets.torso.length) throw Error('Missing torso weights');
  const indices=src.names.map(n=>rig.names.findIndex((v,i)=>v===n && rig.joints.has(i)));
  for (const part of skin.parts) {
    const i=missingJoint(part,indices);
    if (i!==null) throw Error('Unmatched garment joint '+src.names[i]);
  }
  return W=>skin.points(Object.fromEntries(['pos','rot','scl'].map(k=>[k,indices.map(i=>W[k][i])])), 'torso');
}

//#GPT: blend offsets over neighbouring samples to avoid snapping at contact boundaries.
function blend(frames,i,side) {
  let shift=zero,tw=0;
  [1,2,3,2,1].forEach((w,j)=>{
    const x=frames[clamp(i+j-2,0,frames.length-1)][side];
    shift=V.add(shift,V.mul(x.shift,w/9));
    tw+=x.tw*w/9;
  });
  return {shift,tw};
}

//#GPT: measure forearm thickness relative to bone length, with a fallback for sparse skins.
function thickness(rig,skin,side) {
  const c=rig.limbs['hand_'+side], p=rig.rest.pos;
  const length=V.dist(p[c.lower],p[c.end]), axis=V.norm(V.sub(p[c.end],p[c.lower]));
  const radii=skin.points(rig.rest,'arm_'+side).map(v=>V.sub(v,p[c.lower]))
    .filter(v=>V.dot(v,axis)>0 && V.dot(v,axis)<length)
    .map(v=>V.len(V.perp(v,axis))/length).sort((a,b)=>a-b);
  return radii.length<5 ? 0.27 : clamp(radii[Math.floor(0.85*radii.length)]*1.06,0.12,0.4);
}

//#GPT: store only corrected chains. Rotations use the original GLB timeline, including its initial offset.
export function fit(model,piece) {
  const rig=new Rig(model.json), S=rig.sem, points=garment(piece,rig);
  const sides=['L','R'].filter(s=>rig.limbs['hand_'+s]);
  if (sides.length!==2 || S.neck===undefined || S.hips===undefined) throw Error('Missing humanoid chain');
  const skin=new Skin(model,rig);
  const radii=Object.fromEntries(sides.map(s=>[s,thickness(rig,skin,s)]));
  const out={version:1,clips:{},stats:{},radii};
  for (const clip of readClips(model)) {
    if (!clip.frames || clip.name==='RESET') continue;
    const frames=[];
    for (let i=0;i<clip.frames;i++) {
      const P=pose(rig,clip,i), W=rig.world(P), p=W.pos;
      const up=V.norm(V.sub(p[S.neck],p[S.hips]));
      const right=V.norm(V.perp(V.sub(p[S.arm_L],p[S.arm_R]),up));
      const planes=hull(points(W),up,right), entry={planes};
      for (const side of sides) {
        const c=rig.limbs['hand_'+side], A=p[c.upper], B=p[c.lower], C=p[c.end];
        const palm=V.mul(V.sub(p[S['middle1_'+side]]||C,C),0.45), radius=V.dist(B,C)*radii[side];
        entry[side]={...solve(planes,A,B,C,palm,radius),palm,radius};
      }
      frames.push(entry);
    }
    const tracks={},stats={};
    for (const side of sides) {
      if (!frames.some(f=>f[side].tw || V.len(f[side].shift))) continue;
      const c=rig.limbs['hand_'+side], joints=[c.upper,c.lower,c.end];
      for (const j of joints) tracks[rig.names[j]]=[];
      stats[side]=[];
      for (let i=0;i<frames.length;i++) {
        const P=pose(rig,clip,i), W=rig.world(P), C=W.pos[c.end], x=frames[i][side];
        const original=P.r.slice();
        const {shift,tw}=blend(frames,i,side);
        if (V.len(shift)>1e-8 || Math.abs(tw)>1e-8) {
          ikTo(rig,P,c,V.add(C,shift),tw);
          const after=rig.world(P), p=after.pos;
          const hit=contact(frames[i].planes,p[c.lower],p[c.end],x.palm,x.radius);
          const moved=V.dist(C,p[c.end]);
          if (!Number.isFinite(moved) || moved>V.dist(W.pos[c.lower],C)*0.551) {
            for (const j of joints) P.r[j]=original[j];
          } else {
            stats[side].push([i,x.before,hit.depth,moved,tw/turn]);
          }
        }
        for (const j of joints) tracks[rig.names[j]].push(Q.norm(Q.mul(P.r[j],Q.conj(original[j]))));
      }
      // Avoid changing a clip for negligible savings or an unstable solution.
      const total=k=>stats[side].reduce((sum,row)=>sum+row[k],0);
      if (total(2)>=total(1)*0.75) {
        for (const j of joints) delete tracks[rig.names[j]];
        delete stats[side];
      }
    }
    if (Object.keys(tracks).length) {
      out.clips[clip.name]={fps:clip.fps,start:clip.t0,tracks};
      out.stats[clip.name]=stats;
    }
  }
  return out;
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  //#GPT: filter each arm before the shoulder bake consumes the corrected tracks.
  const [model, piece, out, item, ...bracers]=process.argv.slice(2);
  const load=path=>readGLB(readFileSync(path));
  const body=load(model), chest=load(piece);
  const result=selectTracks(body,chest,bracers.map(load),fit(body,chest));
  const decisions=Object.values(result.selection||{}).flatMap(Object.values);
  console.log('ARM_SELECTION',decisions.filter(x=>x.keep).length,'of',decisions.length);
  writeFileSync(out,JSON.stringify({...result,item}));
  console.log('ARM_FIT_OK',Object.keys(result.clips).length);
}
