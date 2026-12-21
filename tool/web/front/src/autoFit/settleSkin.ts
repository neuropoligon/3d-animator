import {signedArea} from './signedArea';
import {Vector3} from 'three';
import {creaseGuard} from './joins';

//#GPT: project only the changed surface and a collar of adjacent triangles.
// Alternating area and hinge constraints preserves the high frequency fit
// without restoring the previous brow or lip shape at each difficult edge.
export function settleSkin(rest:Vector3[],d:Vector3[],base:Vector3[],adj:Set<number>[],tri:Uint32Array,height:number,collar=false) {
  const active=new Set<number>();
  for(let i=0;i<d.length;i++)if(d[i].distanceToSquared(base[i])>1e-18*height*height)active.add(i);
  if(!active.size)return;
  const zone=new Set(active);
  for(let k=0;k<3;k++)for(const i of [...zone])for(const j of adj[i])zone.add(j);
  const local:number[]=[];
  for(let k=0;k<tri.length;k+=3)
    if(zone.has(tri[k])||zone.has(tri[k+1])||zone.has(tri[k+2]))local.push(tri[k],tri[k+1],tri[k+2]);
  const faces=new Uint32Array(local);
  const scan=signedArea(rest,d,faces,height,new Float32Array(d.length));
  const area=()=>scan(.052,true,.023);
  const next=base.map(()=>new Vector3());
  const guard=creaseGuard(rest,faces,adj,d,next);
  // Advance in short increments. Let neighbouring triangles share the
  // correction before a thin lip or lid can turn inside out.
  for(const i of active) {
    next[i].subVectors(d[i],base[i]).multiplyScalar(1/12);
    d[i].copy(base[i]);
  }
  for(let k=0;k<12;k++) {
    for(const i of active)d[i].add(next[i]);
    for(let j=0;j<7;j++) {
      const bad=area();
      const sharp=guard.project(1)+guard.project(.75)+guard.project(.5);
      if(!bad&&!sharp)break;
    }
  }
  //#GPT: back off the new displacement locally if even a small step
  // would buckle a tightly folded corner. Preserve the rest of the fit.
  const taper=new Float32Array(d.length);
  for(let k=0;k<8;k++) {
    if(!guard.detect())break;
    if(collar)guard.repair(2);
    const zone=new Set(guard.marked);
    taper.fill(0);
    for(const i of zone)taper[i]=1;
    for(let j=1;j<=6;j++)for(const i of [...zone])for(const l of adj[i]) {
      if(zone.has(l))continue;
      zone.add(l);taper[l]=.5+.5*Math.cos(Math.PI*j/7);
    }
    for(const i of zone) {
      const rate=collar?Math.max(0,1-d[i].distanceTo(base[i])/(.009*height)):1;
      d[i].lerp(base[i],.45*taper[i]*rate);
    }
    for(let j=0;j<12;j++) {
      const bad=area();
      const sharp=guard.project(1)+guard.project(.75)+guard.project(.5);
      if(!bad&&!sharp)break;
    }
  }
  guard.sweep(area);
  for(let k=0;k<50 && area();k++){ /* coupled faces */ }
}
