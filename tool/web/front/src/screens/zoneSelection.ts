import * as T from 'three';

export type Brush = { role:number; radius:number; mirror:boolean; relief:boolean; angle:number };
type Geometry = { mesh:T.Mesh; pos:T.BufferAttribute; labels:Uint8Array };
type Match<S> = [S,number];

//#GPT: paired imports retain vertex order even when their fitted positions differ.
function samePair(a:Geometry,b:Geometry,limit:number) {
  const x=a.mesh.geometry.index,y=b.mesh.geometry.index;
  if(!x||!y||a.pos.count!==b.pos.count||x.count!==y.count)return false;
  const left=new T.Box3().setFromBufferAttribute(a.pos),right=new T.Box3().setFromBufferAttribute(b.pos);
  if(!((left.max.x<0&&right.min.x>0)||(left.min.x>0&&right.max.x<0)))return false;
  for(let i=0;i<x.count;i+=3){
    const u=y.getX(i),v=y.getX(i+1),w=y.getX(i+2);
    for(let k=i;k<i+3;k++){
      const n=x.getX(k);
      if(n!==u&&n!==v&&n!==w)return false;
    }
  }
  const p=new T.Vector3(),q=new T.Vector3();
  for(let i=0;i<a.pos.count;i++){
    p.fromBufferAttribute(a.pos,i);p.x*=-1;
    if(p.distanceToSquared(q.fromBufferAttribute(b.pos,i))>limit*limit)return false;
  }
  return true;
}

//#GPT: fall back to a small reflected neighbourhood on asymmetric or one-piece geometry.
export function mirrorLookup<S extends Geometry>(parts:S[]){
  const bounds=new T.Box3();
  for(const s of parts) bounds.expandByObject(s.mesh);
  const span=bounds.getSize(new T.Vector3()).length();
  const cell=Math.max(1e-6,span*.012);
  const pairs=new Map<S,S>();
  for(const a of parts){
    if(pairs.has(a))continue;
    const b=parts.find(b=>a!==b&&!pairs.has(b)&&samePair(a,b,.075*span));
    if(b){pairs.set(a,b);pairs.set(b,a);}
  }
  const grid=new Map<number,Match<S>[]>();
  const hash=(x:number,y:number,z:number)=>x*65536+y*256+z;
  for(const s of parts){
    if(pairs.has(s))continue;
    for(let i=0;i<s.pos.count;i++){
      const p=new T.Vector3().fromBufferAttribute(s.pos,i).divideScalar(cell).floor();
      const key=hash(p.x,p.y,p.z);
      if(!grid.has(key))grid.set(key,[]);
      grid.get(key)!.push([s,i]);
    }
  }
  const p=new T.Vector3(),q=new T.Vector3(),normal=new T.Vector3(),n=new T.Vector3();
  return (s:S,i:number):Match<S>|undefined=>{
    const twin=pairs.get(s);
    if(twin)return [twin,i];
    p.fromBufferAttribute(s.pos,i);p.x*=-1;
    normal.fromBufferAttribute(s.mesh.geometry.attributes.normal,i);normal.x*=-1;
    const bucket=p.clone().divideScalar(cell).floor();
    let best=cell*cell, found:Match<S>|undefined;
    for(let x=-1;x<=1;x++)for(let y=-1;y<=1;y++)for(let z=-1;z<=1;z++){
      const entries=grid.get(hash(bucket.x+x,bucket.y+y,bucket.z+z));
      if(!entries)continue;
      for(const entry of entries){
        const [other,j]=entry;
        q.fromBufferAttribute(other.pos,j);
        const d=q.distanceToSquared(p);
        if(d>=best||p.x*q.x<=0||normal.dot(n.fromBufferAttribute(other.mesh.geometry.attributes.normal,j))<.55)continue;
        best=d;found=entry;
      }
    }
    return found;
  };
}

//#GPT: grow across shared edges, including UV seams, stopping at sharp folds and gradual rollovers.
export function reliefLookup(s:Geometry) {
  const idx=s.mesh.geometry.index!, count=idx.count/3;
  const twins=new Map<string,number[]>(),groups:number[][]=[];
  const canon=new Uint32Array(s.pos.count);
  for(let i=0;i<s.pos.count;i++){
    const key=[s.pos.getX(i),s.pos.getY(i),s.pos.getZ(i)].map(x=>Math.round(x*1e6)).join('/');
    const group=twins.get(key)??[];
    group.push(i);twins.set(key,group);groups[i]=group;canon[i]=group[0];
  }
  const edges=new Map<number,number>(),adj=Array.from({length:count},()=>new Set<number>());
  const normals:T.Vector3[]=[],centers:T.Vector3[]=[];
  const a=new T.Vector3(),b=new T.Vector3(),c=new T.Vector3();
  for(let f=0;f<count;f++){
    a.fromBufferAttribute(s.pos,idx.getX(3*f));
    b.fromBufferAttribute(s.pos,idx.getX(3*f+1));
    c.fromBufferAttribute(s.pos,idx.getX(3*f+2));
    normals.push(T.Triangle.getNormal(a,b,c,new T.Vector3()));
    centers.push(a.clone().add(b).add(c).multiplyScalar(1/3));
    for(let k=0;k<3;k++){
      const i=canon[idx.getX(3*f+k)],j=canon[idx.getX(3*f+(k+1)%3)];
      if(i===j)continue;
      const key=Math.min(i,j)*s.pos.count+Math.max(i,j),other=edges.get(key);
      if(other===undefined)edges.set(key,f);
      else {adj[f].add(other);adj[other].add(f);}
    }
  }
  return (seed:number,point:T.Vector3,radius:number,angle:number)=>{
    const threshold=Math.cos(angle*Math.PI/180);
    const seedLimit=Math.cos(Math.min(78,angle*2)*Math.PI/180);
    const stack=[seed],seen=new Set(stack),selection=new Set<number>();
    while(stack.length){
      const f=stack.pop()!;
      for(let k=0;k<3;k++)for(const i of groups[idx.getX(f*3+k)])selection.add(i);
      for(const j of adj[f]){
        if(seen.has(j)||centers[j].distanceToSquared(point)>radius*radius)continue;
        if(normals[f].dot(normals[j])<threshold||normals[seed].dot(normals[j])<seedLimit)continue;
        seen.add(j);stack.push(j);
      }
    }
    return selection;
  };
}
