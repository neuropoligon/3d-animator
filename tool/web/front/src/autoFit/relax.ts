import {signedArea} from './signedArea';
import {Matrix3,Vector3} from 'three';
import type {Anatomy} from './anatomy';
import type {extremities} from './extremities';
import type {faceTransfer} from './faceTransfer';
import {bridge,creaseGuard} from './joins';
import type {nape} from './nape';
import type {surface} from './surface';
import type {Part} from './glb';

//#GPT: include the optional face pass before the full slider safety checks.
//#GPT: diffuse displacement, not positions, across UV seams. Use projected
// signed area over the entire slider range, including the quadratic minimum.
export function relax(part:Part,warp:ReturnType<typeof nape>,shape:Anatomy,refine:ReturnType<typeof surface>,ends:ReturnType<typeof extremities>,face?:ReturnType<typeof faceTransfer>) {
  const {height}=shape;
  const {points,indices}=part;
  const ids=new Uint32Array(points.length/3), weld=new Map<string,number>();
  const rest:Vector3[]=[],d:Vector3[]=[],adj:Set<number>[]=[];
  const tmp=new Vector3(),u=new Vector3(),v=new Vector3(),normal=new Vector3();
  for(let i=0;i<ids.length;i++) {
    const p=tmp.fromArray(points,3*i);
    const key=p.toArray().map(x=>Math.round(x/height*1e6)).join('/');
    let k=weld.get(key);
    if(k===undefined) {
      k=d.length;weld.set(key,k);
      rest.push(p.clone());d.push(warp.move(p.clone()).sub(p));adj.push(new Set());
      ends.apply(part,i,p,d[k]);
    }
    ids[i]=k;
  }
  const tri=indices.map(i=>ids[i]);
  for(let i=0;i<tri.length;i+=3) for(let j=0;j<3;j++) {
    const a=tri[i+j],b=tri[i+(j+1)%3];
    if(a!==b) {adj[a].add(b);adj[b].add(a);}
  }
  const next=d.map(p=>p.clone()),mask=new Float32Array(d.length);
  function blur(gain:number) {
    for(let i=0;i<d.length;i++) {
      if(!mask[i] || !adj[i].size) continue;
      tmp.set(0,0,0);
      for(const j of adj[i]) tmp.add(d[j]);
      next[i].copy(d[i]).lerp(tmp.multiplyScalar(1/adj[i].size),gain*mask[i]);
    }
    for(let i=0;i<d.length;i++) if(mask[i]) d[i].copy(next[i]);
  }
  mask.fill(1);
  for(let j=0;j<4;j++) blur(.45);
  const moved=d.map(()=>new Vector3()),ns=d.map(()=>new Vector3());
  const shading=d.map(()=>new Vector3());
  const detail=new Float32Array(d.length),sample=new Vector3();

  //#GPT: follow the current surface after each change in proportions. Area
  // weighted normals share the same welded neighbourhood as the solver.
  function updateSurface() {
    for(let i=0;i<d.length;i++) {
      moved[i].addVectors(rest[i],d[i]);ns[i].set(0,0,0);
    }
    for(let i=0;i<tri.length;i+=3) {
      const o=tri[i],l=tri[i+1],r=tri[i+2];
      normal.crossVectors(u.subVectors(moved[l],moved[o]),v.subVectors(moved[r],moved[o]));
      ns[o].add(normal);ns[l].add(normal);ns[r].add(normal);
    }
  }
  for(const gain of [.59,.57]) {
    updateSurface();
    for(let i=0;i<d.length;i++) {
      refine(moved[i],ns[i],tmp.set(0,0,0),false,gain===.57?shading[i]:undefined);
      d[i].addScaledVector(tmp,gain);
    }
    blur(.38);
  }
  // Filter only the new correction, so chest and leg contours survive.
  for(const ratio of [.4,.22]) {
    updateSurface();
    for(let i=0;i<d.length;i++) refine(moved[i],ns[i],next[i].set(0,0,0),true);
    for(let i=0;i<d.length;i++) {
      const c=next[i];
      if(!c.lengthSq() || !adj[i].size) continue;
      tmp.set(0,0,0);
      for(const j of adj[i]) tmp.add(next[j]);
      d[i].addScaledVector(c,.94-ratio).addScaledVector(tmp,ratio/adj[i].size);
    }
  }

  //#GPT: resample the final geometry after fold repair. Preserve contrast
  // on consistent muscle surfaces, average conflicting normals at creases.
  function finishNormals() {
    updateSurface();
    for(let i=0;i<d.length;i++) {
      const strength=refine(moved[i],ns[i],tmp,true,sample.set(0,0,0));
      if(!sample.lengthSq()) continue;
      detail[i]=strength;
      shading[i].lerp(sample,strength);
    }
    for(let i=0;i<adj.length;i++) {
      tmp.set(0,0,0);
      for(const j of adj[i]) tmp.add(shading[j]);
      tmp.multiplyScalar(1/Math.max(1,adj[i].size));
      const n=shading[i],strength=detail[i];
      const blend=Math.min(1,n.distanceToSquared(tmp)*4);
      next[i].copy(n).lerp(tmp,.43-.61*strength*(1-blend));
      if(strength>0) next[i].setLength(n.length());
    }
    for(let i=0;i<adj.length;i++) shading[i].copy(next[i]);
  }
  const scan=signedArea(rest,d,tri,height,mask);
  warp.smoothBack?.(rest,d,adj,next);
  bridge(rest,d,adj,shape);
  face?.apply(part,rest,d,adj,tri);
  face?.expressive?.apply(part,rest,d);
  const guard=creaseGuard(rest,tri,adj,d,next);
  const first=scan(.09);
  guard.repair(3);
  for(let pass=0;pass<9 && scan(.09);pass++) {
    for(let i=0;i<mask.length;i++) if(mask[i]===1)
      for(const j of adj[i]) mask[j]=Math.max(mask[j],.48);
    blur(.71);
  }
  for(let pass=0;pass<80 && scan(.065,true)>0;pass++) { /* coupled constraints */ }
  for(let stage=0;stage<4;stage++) {
    for(let pass=0;pass<14;pass++) {
      const n=guard.project(.25)+guard.project(.5)+guard.project(.75)+guard.project(1);
      const bad=scan(.065,true);
      if(!n && !bad) break;
    }
    if(!guard.detect() && !scan(.03)) break;
    if(stage<3) guard.repair(1,stage+1);
  }
  guard.sweep(scan);
  for(let pass=0;pass<12 && scan(.035);pass++) blur(.55);
  for(let pass=0;pass<80 && scan(.045,true)>0;pass++) { /* preserve orientation */ }
  // A second, localized pass lets the shell follow the repaired surface
  // without changing the solved body or restarting the global blur.
  if(face?.layers) {
    for(let i=0;i<d.length;i++)next[i].copy(d[i]);
    const weight=face.layers(part,ids,rest,d);
    if(weight) {
      for(let pass=0;pass<3;pass++) {
        guard.sweep(scan);
        for(let i=0;i<d.length;i++)if(!weight[i])d[i].copy(next[i]);
        let valid=!scan(.0001);
        for(let k=1;valid && k<=20;k++)valid=!guard.scan(k/20);
        if(valid)break;
      }
    }
  }
  //#GPT: apply soft tissue within local area and bend constraints after the global repair.
  if(face?.volume) {
    face.volume(part,rest,d,adj,tri);
    // Recheck the original UV splits. Two corners in the same weld bin
    // can still define different normals on a near-collinear triangle.
    if(ids.length>rest.length) {
      const corners=Array.from(ids,(_,i)=>new Vector3().fromArray(points,3*i));
      const raw=signedArea(corners,Array.from(ids,id=>d[id]),indices,height,new Float32Array(ids.length));
      for(let k=0;k<12;k++) {
        const before=raw(.012,true);
        const welded=scan(.012,true);
        if(!before && !welded)break;
      }
    }
  }
  let sharp=0;
  for(let k=1;k<=20;k++) sharp=Math.max(sharp,guard.scan(k/20));
  const folds=scan(.0001);
  finishNormals();
  const result=new Float32Array(points.length);
  const shade=new Float32Array(points.length);
  const toLocal=new Matrix3().setFromMatrix4(part.matrix).transpose();
  const inv=part.matrix.clone().invert();
  for(let i=0;i<ids.length;i++) {
    const delta=d[ids[i]],n=shading[ids[i]];
    v.copy(n).applyNormalMatrix(toLocal).multiplyScalar(n.length()).toArray(shade,3*i);
    tmp.fromArray(points,3*i);
    u.copy(tmp).applyMatrix4(inv);
    tmp.add(delta).applyMatrix4(inv).sub(u).toArray(result,3*i);
  }
  return {result,first,folds,shade,sharp};
}
