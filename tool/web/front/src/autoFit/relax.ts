import {Matrix3,Vector3} from 'three';
import type {nape} from './nape';
import type {surface} from './surface';
import type {Part} from './glb';

//#GPT: diffuse displacement, not positions, across UV seams. Use projected
// signed area over the entire slider range, including the quadratic minimum.
export function relax(part:Part,warp:ReturnType<typeof nape>,height:number,refine:ReturnType<typeof surface>) {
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
  const a=new Vector3(),b=new Vector3();
  const g0=new Vector3(),g1=new Vector3(),g2=new Vector3();
  function scan(limit:number,project=false) {
    mask.fill(0);
    let count=0;
    for(let i=0;i<tri.length;i+=3) {
      const o=tri[i],l=tri[i+1],r=tri[i+2];
      normal.crossVectors(a.subVectors(rest[l],rest[o]),b.subVectors(rest[r],rest[o]));
      const area=normal.lengthSq();
      if(area<1e-21*height**4) continue;
      u.subVectors(d[l],d[o]);v.subVectors(d[r],d[o]);
      const c1=(tmp.crossVectors(a,v).dot(normal)+tmp.crossVectors(u,b).dot(normal))/area;
      const c2=tmp.crossVectors(u,v).dot(normal)/area;
      const t=c2>0?Math.max(0,Math.min(1,-c1/(2*c2))):1;
      if(Math.min(1+c1+c2,1+t*(c1+t*c2))>=limit) continue;
      mask[o]=mask[l]=mask[r]=1;count++;
      if(project && t>0) {
        // Project the three offsets onto the signed-area constraint at the
        // worst time. The gradients sum to zero, preserving the centroid.
        g1.crossVectors(b.addScaledVector(v,t),normal);
        g2.crossVectors(normal,a.addScaledVector(u,t));
        g0.addVectors(g1,g2).negate();
        const norm=g0.lengthSq()+g1.lengthSq()+g2.lengthSq();
        if(norm<1e-32*height**6) continue;
        const step=(limit+.04-1-t*(c1+t*c2))*area/(norm*t);
        d[o].addScaledVector(g0,step);
        d[l].addScaledVector(g1,step);
        d[r].addScaledVector(g2,step);
      }
    }
    return count;
  }
  warp.smoothBack?.(rest,d,adj,next);
  const first=scan(.09);
  for(let pass=0;pass<9 && (pass===0?first:scan(.09));pass++) {
    for(let i=0;i<mask.length;i++) if(mask[i]===1)
      for(const j of adj[i]) mask[j]=Math.max(mask[j],.48);
    blur(.71);
  }
  for(let pass=0;pass<80 && scan(.065,true)>0;pass++) { /* coupled constraints */ }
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
  return {result,first,folds,shade};
}
