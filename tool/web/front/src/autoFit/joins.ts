import {Vector3} from 'three';
import type {Anatomy} from './anatomy';

//#GPT: solve for smooth displacement and slope only in the bands between
// retained and projected regions. Jacobi steps on LᵀL keep both ends fixed.
export function bridge(rest:Vector3[],d:Vector3[],adj:Set<number>[],shape:Anatomy) {
  const free=new Set<number>(),ring=new Set<number>();
  const p=new Vector3(),s=shape.frame;
  const axis=s.hand.clone().sub(s.elbow).normalize();
  for(let i=0;i<rest.length;i++) {
    shape.local(p.copy(rest[i]));
    p.x=Math.abs(p.x);
    const wrist=p.distanceTo(s.hand)<.089 && Math.abs(p.clone().sub(s.hand).dot(axis))<.037;
    const ankle=p.distanceTo(s.foot)<.084 && p.y>s.foot.y*.62 && p.y<s.foot.y+.052;
    const neck=p.x<s.arm.x*.68 && p.y>s.arm.y-.018 && p.y<s.head.y+.012;
    if((wrist || ankle || neck) && adj[i].size) {
      free.add(i);ring.add(i);
      for(const j of adj[i]) ring.add(j);
    }
  }
  const lap=new Map<number,Vector3>();
  for(const i of ring) lap.set(i,new Vector3());
  const grad=new Vector3();
  for(let step=0;step<24;step++) {
    for(const [i,l] of lap) {
      l.set(0,0,0);
      for(const j of adj[i]) l.add(d[j]);
      l.multiplyScalar(-1/adj[i].size).add(d[i]);
    }
    for(const i of free) {
      grad.copy(lap.get(i)!);
      let norm=1;
      for(const j of adj[i]) {
        const w=1/adj[j].size;
        grad.addScaledVector(lap.get(j)!,-w);
        norm+=w;
      }
      d[i].addScaledVector(grad,-.38/norm);
    }
  }
}

type Pair={a:number;b:number;left:number;right:number;limit:number};

//#GPT: compare the dihedral with the unmorphed edge. A valid signed face
// area alone does not catch spikes. Do not flatten existing sharp details.
export function creaseGuard(rest:Vector3[],tri:Uint32Array,adj:Set<number>[],d:Vector3[],next:Vector3[]) {
  const v=new Vector3(),u=new Vector3(),p=new Vector3();
  const normals=Array.from({length:tri.length/3},()=>new Vector3());
  const linked=new Map<number,number>(),pairs:Pair[]=[];
  function update(t:number) {
    for(let i=0;i<tri.length;i+=3) {
      const a=tri[i],b=tri[i+1],c=tri[i+2];
      p.copy(rest[a]).addScaledVector(d[a],t);
      v.copy(rest[b]).addScaledVector(d[b],t).sub(p);
      u.copy(rest[c]).addScaledVector(d[c],t).sub(p);
      normals[i/3].crossVectors(v,u).normalize();
    }
  }
  update(0);
  for(let i=0;i<tri.length;i++) {
    const a=tri[i],b=tri[i%3===2?i-2:i+1],right=Math.floor(i/3);
    if(a===b || !normals[right].lengthSq()) continue;
    const key=Math.min(a,b)*rest.length+Math.max(a,b),left=linked.get(key);
    if(left===undefined) {linked.set(key,right);continue;}
    const angle=Math.acos(Math.min(1,Math.max(-1,normals[left].dot(normals[right]))));
    if(angle<140*Math.PI/180) pairs.push({a,b,left,right,limit:Math.cos(Math.max(Math.PI/3,angle+40*Math.PI/180))});
  }
  const marked=new Set<number>();
  function scan(t:number) {
    update(t);
    let count=0;
    for(const {a,b,left,right,limit} of pairs) {
      if(normals[left].dot(normals[right])>=limit) continue;
      marked.add(a);marked.add(b);count++;
    }
    return count;
  }
  function detect() {
    marked.clear();
    return scan(1)+scan(.75)+scan(.5)+scan(.25);
  }
  function repair(passes:number,wide=0) {
    let count=detect();
    for(let pass=0;count && pass<passes;pass++) {
      const zone=new Set(marked);
      const rings=1+wide;
      for(let k=0;k<rings;k++) for(const i of [...zone]) for(const j of adj[i]) zone.add(j);
      for(const i of zone) {
        v.set(0,0,0);
        let total=0;
        for(const j of adj[i]) {
          const w=1/Math.max(1e-12,rest[i].distanceTo(rest[j]));
          v.addScaledVector(d[j],w);total+=w;
        }
        next[i].copy(d[i]).lerp(v.divideScalar(total),marked.has(i) ? .73 : .37);
      }
      for(const i of zone) d[i].copy(next[i]);
      if(wide) {
        // Ill-conditioned triangles can otherwise trade a crease for a
        // near-zero area. Flatten just the displacement in a small patch.
        for(const i of marked) {
          const patch=new Set([i,...adj[i]]);
          for(const j of [...patch]) for(const k of adj[j]) patch.add(k);
          v.set(0,0,0);
          for(const j of patch) v.add(d[j]);
          v.divideScalar(patch.size);
          next[i].copy(v);
        }
        for(const i of marked) {
          d[i].lerp(next[i],.93);
          for(const j of adj[i]) d[j].lerp(next[i],.56);
        }
      }
      count=detect();
    }
    return count;
  }
  // Project a dihedral violation on all four vertices. Using the derivative
  // of the cosine keeps corrections small on thin, irregular triangles.
  const x=new Vector3(),y=new Vector3(),l=new Vector3(),r=new Vector3();
  const nl=new Vector3(),nr=new Vector3(),e=new Vector3(),q=new Vector3();
  const ga=new Vector3(),gb=new Vector3(),gl=new Vector3(),gr=new Vector3();
  function third(i:number,a:number,b:number) {
    for(let k=3*i;k<3*i+3;k++) if(tri[k]!==a && tri[k]!==b) return tri[k];
    return a;
  }
  function project(t:number) {
    let count=0;
    update(t);
    for(const {a,b,left,right,limit} of pairs) {
      if(normals[left].dot(normals[right])>=limit+.035) continue;
      // Work directly on the current positions, including any previous
      // projection this pass. Faces traverse their common edge oppositely.
      const i=third(left,a,b),j=third(right,a,b);
      if(i===j) continue;
      x.copy(rest[a]).addScaledVector(d[a],t);
      y.copy(rest[b]).addScaledVector(d[b],t);
      e.subVectors(y,x);
      l.copy(rest[i]).addScaledVector(d[i],t).sub(x);
      r.copy(rest[j]).addScaledVector(d[j],t).sub(x);
      nl.crossVectors(e,l);nr.crossVectors(r,e);
      const al=nl.length(),ar=nr.length();
      if(!al || !ar) continue;
      nl.divideScalar(al);nr.divideScalar(ar);
      const dot=nl.dot(nr),goal=Math.min(.59,limit+.045);
      if(dot>=goal) continue;
      count++;
      q.copy(nr).addScaledVector(nl,-dot).divideScalar(al);
      gb.crossVectors(l,q);gl.crossVectors(q,e);
      q.copy(nl).addScaledVector(nr,-dot).divideScalar(ar);
      gb.add(ga.crossVectors(q,r));gr.crossVectors(e,q);
      ga.copy(gb).add(gl).add(gr).negate();
      const norm=ga.lengthSq()+gb.lengthSq()+gl.lengthSq()+gr.lengthSq();
      if(!norm) continue;
      // Near 180 degrees the cosine gradient tends to zero. A raw
      // Newton step can explode. Bound the motion by both face altitudes.
      const limitStep=.21*Math.min(al,ar,e.lengthSq())/Math.sqrt(e.lengthSq()*norm);
      const step=Math.min(limitStep,Math.min(goal-dot,.24)*.88/norm)/t;
      d[a].addScaledVector(ga,step);d[b].addScaledVector(gb,step);
      d[i].addScaledVector(gl,step);d[j].addScaledVector(gr,step);
    }
    return count;
  }
  // Brief creases may appear between the coarse checkpoints. Revisit
  // only offending samples and re-check area after each correction.
  function sweep(area:(limit:number,project:boolean)=>number) {
    for(let pass=0;pass<6;pass++) {
      let found=0;
      for(let k=1;k<=20;k++) {
        const t=k/20;
        if(!scan(t)) continue;
        found++;
        project(t);
      }
      if(!area(.05,true) && !found) break;
    }
  }
  return {repair,detect,project,sweep,scan,marked};
}
