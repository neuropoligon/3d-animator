import {Vector3} from 'three';

//#GPT: for each small surface correction, stay inside the signed area
// and dihedral limits of the local one-ring throughout the morph.
export function fitDetail(rest:Vector3[],d:Vector3[],base:Vector3[],tri:Uint32Array,active:number[],height:number){
  const set=new Set(active),faces:number[][]=[],around:number[][]=[];
  const sides=new Map<number,number>(),hinges:number[][]=[],tests:number[][]=[];
  for(const i of active){around[i]=[];tests[i]=[];}
  const dirs:Vector3[]=[],start:Vector3[]=[],sizes:number[]=[];
  const p=new Vector3(),u=new Vector3(),v=new Vector3(),x=new Vector3(),y=new Vector3(),tmp=new Vector3();
  const normal=(f:number,out:Vector3,t:number)=>{
    const [a,b,c]=faces[f];
    p.copy(rest[a]).addScaledVector(d[a],t);
    u.copy(rest[b]).addScaledVector(d[b],t).sub(p);
    v.copy(rest[c]).addScaledVector(d[c],t).sub(p);
    return out.crossVectors(u,v);
  };
  const border=new Set(active);
  for(let k=0;k<tri.length;k+=3)if(set.has(tri[k])||set.has(tri[k+1])||set.has(tri[k+2]))
    for(let j=0;j<3;j++)border.add(tri[k+j]);
  for(let k=0;k<tri.length;k+=3) {
    if(!border.has(tri[k])&&!border.has(tri[k+1])&&!border.has(tri[k+2]))continue;
    const ids=[tri[k],tri[k+1],tri[k+2]],f=faces.push(ids)-1;
    const n=normal(f,new Vector3(),0);
    start.push(n);sizes.push(n.lengthSq());
    if(n.lengthSq()<1e-21*height**4)continue;
    for(const i of ids)around[i]?.push(f);
    for(let j=0;j<3;j++){
      const a=ids[j],b=ids[(j+1)%3],key=Math.min(a,b)*rest.length+Math.max(a,b);
      const other=sides.get(key);
      if(other===undefined){sides.set(key,f);continue;}
      const dot=n.dot(start[other])/Math.sqrt(sizes[other]*sizes[f]);
      const angle=Math.acos(Math.max(-1,Math.min(1,dot)));
      if(angle>=140*Math.PI/180)continue;
      const limit=Math.cos(Math.max(Math.PI/3,angle+40*Math.PI/180));
      const id=hinges.push([f,other,limit])-1;
      for(const i of new Set([...ids,...faces[other]]))tests[i]?.push(id);
    }
  }
  for(const i of active){
    dirs[i]=d[i].clone();d[i].copy(base[i]);
  }
  const times=[1,.75,.5,.25];
  for(let k=1;k<20;k++)if(k%5)times.push(k/20);
  function valid(i:number){
    for(const f of around[i]){
      const [a,b,c]=faces[f],n=start[f];
      u.subVectors(rest[b],rest[a]);v.subVectors(rest[c],rest[a]);
      x.subVectors(d[b],d[a]);y.subVectors(d[c],d[a]);
      const l=tmp.crossVectors(x,v).dot(n)+tmp.crossVectors(u,y).dot(n);
      const q=tmp.crossVectors(x,y).dot(n),t=q>0?Math.max(0,Math.min(1,-l/(2*q))):1;
      if(t*(l+t*q)<-.969*sizes[f])return false;
    }
    for(const t of times)for(const id of tests[i]){
      const [f,g,limit]=hinges[id];
      if(normal(f,x,t).normalize().dot(normal(g,y,t).normalize())<limit+.005)return false;
    }
    return true;
  }
  const last=new Vector3();
  for(let k=0;k<12;k++)for(const i of active) {
    if(d[i].distanceToSquared(dirs[i])<1e-15*height**2)continue;
    last.copy(d[i]);
    let done=false;
    for(let t=k<5?.31:1;t>=.01;t*=.5){
      d[i].copy(last).lerp(dirs[i],t);
      if(valid(i)){done=true;break;}
    }
    if(!done)d[i].copy(last);
  }
}