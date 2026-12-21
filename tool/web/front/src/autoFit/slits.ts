import {Vector3} from 'three';
import type {Part} from './glb';
import type {Anatomy} from './anatomy';

//#GPT: fill small slit-shaped boundary loops only on the main skin.
// Weld by position for detection, retaining the actual vertex/UV indices
// for export. Do not join separate loops, cuffs, eye sockets or lips.
export function slitPatches(part:Part,shape:Anatomy) {
  const {indices,points}=part;
  const weld=new Map<string,number>(),verts:Vector3[]=[],ids=new Uint32Array(points.length/3);
  const original:number[]=[],p=new Vector3();
  for(let i=0;i<ids.length;i++) {
    shape.local(p.fromArray(points,3*i));
    const key=p.toArray().map(x=>Math.round(x*1e6)).join('/');
    let id=weld.get(key);
    if(id===undefined) {
      id=verts.length;weld.set(key,id);verts.push(p.clone());original.push(i);
    }
    ids[i]=id;
  }
  const n=verts.length,links=new Map<number,number>();
  const root=Int32Array.from(verts,(_,i)=>i);
  function find(i:number) {
    while(i!==root[i]) {root[i]=root[root[i]];i=root[i];}
    return i;
  }
  const edge=(a:number,b:number)=>Math.min(a,b)*n+Math.max(a,b);
  for(let i=0;i<indices.length;i++) {
    const a=ids[indices[i]],b=ids[indices[i%3===2?i-2:i+1]];
    if(a===b) continue;
    const k=edge(a,b);
    links.set(k,(links.get(k)??0)+1);
    root[find(a)]=find(b);
  }
  const adj=new Map<number,number[]>(),size=new Int32Array(n);
  for(let i=0;i<n;i++) size[find(i)]++;
  for(const [key,count] of links) {
    if(count!==1) continue;
    const a=Math.floor(key/n),b=key%n;
    if(size[find(a)]<n*.5) continue;
    if(!adj.has(a)) adj.set(a,[]);
    if(!adj.has(b)) adj.set(b,[]);
    adj.get(a)!.push(b);adj.get(b)!.push(a);
  }
  const patches:number[]=[],seen=new Set<number>();
  const {arm,head}=shape.frame;
  let closed=0;
  for(const start of adj.keys()) {
    if(seen.has(start)) continue;
    const loop:number[]=[];
    let i=start,valid=true;
    do {
      const row=adj.get(i)!;
      if(row.length!==2 || seen.has(i) || loop.length>=40) {valid=false;break;}
      seen.add(i);
      const next=row[0]===loop.at(-1)?row[1]:row[0];
      loop.push(i);i=next;
    } while(i!==start);
    if(!valid || loop.length<3) continue;
    // A sub-millimetre separation between corresponding vertices in
    // the collar can widen when the neck and trapezius change size.
    const collar=loop.length<=5 && loop.every(k=>{
      const v=verts[k];
      return v.y>head.y-.14&&v.y<head.y+.012&&Math.abs(v.x)<arm.x;
    });
    let length=0,a=start,b=start;
    for(const j of loop) for(const k of loop) {
      const dist=verts[j].distanceTo(verts[k]);
      if(dist>length) {length=dist;a=j;b=k;}
    }
    const mid=loop.filter(k=>k!==a&&k!==b);
    const seam=collar&&length>.005&&length<.032&&mid.length>=2&&
      mid.every(i=>mid.every(j=>verts[i].distanceTo(verts[j])<.0011));
    if(!seam&&loop.some(k=>{
      const v=verts[k];
      return v.y>head.y-.052 && Math.abs(v.x)<arm.x && v.z>head.z-.01;
    })) continue;
    if(!length || (!seam&&length>.025)) continue;
    const axis=verts[b].clone().sub(verts[a]).normalize();
    if(!seam&&loop.some(j=>p.subVectors(verts[j],verts[a]).cross(axis).length()>Math.min(.0015,length*.14))) continue;

    // Peel short diagonals from either end. A two-sided patch remains
    // visible whichever way an initially closed slit opens in motion.
    const extra:number[]=[];
    while(loop.length>2) {
      let best=Infinity,at=-1;
      for(let j=0;j<loop.length;j++) {
        const prev=loop[(j+loop.length-1)%loop.length],next=loop[(j+1)%loop.length];
        if(loop.length>3 && links.has(edge(prev,next))) continue;
        const dist=verts[prev].distanceToSquared(verts[next]);
        if(dist<best) {best=dist;at=j;}
      }
      if(at<0) break;
      const x=original[loop[(at+loop.length-1)%loop.length]],y=original[loop[at]],z=original[loop[(at+1)%loop.length]];
      extra.push(x,y,z,z,y,x);loop.splice(at,1);
    }
    if(loop.length===2) {patches.push(...extra);closed++;}
  }
  return {patches,closed};
}
