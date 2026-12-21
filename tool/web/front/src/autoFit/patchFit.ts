import {Vector3} from 'three';
import {signedArea} from './signedArea';
import {creaseGuard} from './joins';

//#GPT: spread each correction over a connected patch. Holding just one
// vertex of a deep concha can block a whole row of small triangles.
export function patchFit(rest:Vector3[],d:Vector3[],base:Vector3[],adj:Set<number>[],tri:Uint32Array,height:number,wgt:Float32Array,project:(i:number,v:Vector3)=>void) {
  const active=new Set<number>();
  for(let i=0;i<d.length;i++)if(d[i].distanceToSquared(base[i])>1e-18*height*height)active.add(i);
  if(!active.size)return;
  const free=new Set(active);
  for(const i of active)for(const j of adj[i])free.add(j);
  for(let k=0;k<4;k++)for(const i of [...active])for(const j of adj[i])active.add(j);
  const local:number[]=[];
  for(let k=0;k<tri.length;k+=3)
    if(active.has(tri[k])||active.has(tri[k+1])||active.has(tri[k+2]))local.push(tri[k],tri[k+1],tri[k+2]);
  const faces=new Uint32Array(local),mask=new Float32Array(d.length);
  const area=signedArea(rest,d,faces,height,mask);
  const next:Vector3[]=[],aim:Vector3[]=[];
  const guard=creaseGuard(rest,faces,adj,d,next);
  const p=new Vector3(),v=new Vector3();
  for(const i of active){
    next[i]=new Vector3();aim[i]=d[i].clone();
    d[i].copy(base[i]);
  }
  for(let step=0;step<80;step++){
    for(const i of active) {
      p.setScalar(0);
      let mass=0;
      for(const j of adj[i]){
        const w=1/Math.max(.00025*height,rest[i].distanceTo(rest[j]));
        mass+=w;
        p.addScaledVector(v.addVectors(d[j],rest[j]),w);
      }
      next[i].copy(d[i]);
      if(mass)next[i].lerp(p.divideScalar(mass).sub(rest[i]),.18*wgt[i]);
      next[i].lerp(aim[i],.29*(1-.24*step/80));
      if(wgt[i] && step%3===2)project(i,next[i]);
    }
    for(const i of active)d[i].copy(next[i]);
    for(let k=0;k<3;k++){
      area(.055,true);
      guard.project(1);guard.project(.75);
    }
  }

  // Pin the outer rings while correcting the angles. Otherwise the
  // projections can push a fold from the bowl into the temple or lobe.
  const frozen=Array.from(new Set(faces)).filter(i=>!free.has(i));
  for(let k=0;k<100;k++){
    for(const i of frozen)d[i].copy(base[i]);
    area(.022,true);
    guard.project(1);guard.project(.95);guard.project(.9);guard.project(.75);guard.project(.5);
  }
  for(const i of frozen)d[i].copy(base[i]);
  // The analytical minimum also covers times between slider samples.
  if(area(.001))for(const i of free)d[i].copy(base[i]);
}
