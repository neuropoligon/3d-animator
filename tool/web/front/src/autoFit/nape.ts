import {Vector3} from 'three';
import {clamp,smooth,type Anatomy} from './anatomy';
import type {Part} from './glb';

type Warp=(p:Vector3)=>Vector3;

//#GPT: sample the rear silhouette between the shoulders. Include edge
// crossings so sparse neck triangles don't leave steps in the profile.
function contour(parts:Part[],project:Warp,low:number,high:number,width:number) {
  const count=48,rows=new Float64Array(count+1).fill(Infinity);
  const a=new Vector3(),b=new Vector3();
  for(const {points,indices} of parts) {
    const p:Vector3[]=[];
    for(let i=0;i<points.length;i+=3) {
      project(a.fromArray(points,i));
      if(a.y<low-.05 || a.y>high+.05 || Math.abs(a.x)>width+.04) continue;
      p[i/3]=a.clone();
    }
    for(let i=0;i<indices.length;i++) {
      const first=p[indices[i]],last=p[indices[i%3===2?i-2:i+1]];
      if(!first || !last || first.y>=last.y) continue;
      const start=(first.y-low)*count/(high-low),end=(last.y-low)*count/(high-low);
      for(let j=Math.max(0,Math.ceil(start));j<=Math.min(count,end);j++) {
        b.lerpVectors(first,last,(j-start)/(end-start));
        if(Math.abs(b.x)<width) rows[j]=Math.min(rows[j],b.z);
      }
    }
  }
  return (y:number,span:number)=>{
    const at=(y-low)*count/(high-low);
    let sum=0,total=0;
    for(let j=Math.max(0,Math.floor(at-span));j<=Math.min(count,at+span);j++) {
      if(!Number.isFinite(rows[j])) continue;
      const weight=1-smooth(Math.abs(j-at),0,span);
      sum+=rows[j]*weight;total+=weight;
    }
    return total?sum/total:NaN;
  };
}

//#GPT: the front skull mask also covers the upper trapezius in profile.
// Match its depth after moving the shoulders, without moving the jaw or arms.
export function nape(source:Part[],target:Part[],a:Anatomy,b:Anatomy,move:Warp) {
  const low=b.top-.038,high=Math.min(.966,b.frame.head.y+.075);
  const width=clamp(b.frame.arm.x*.78,.065,.13);
  if(high-low<.09) return {move};
  const from=contour(source,p=>a.local(move(p)),low,high,width);
  const to=contour(target,b.local,low,high,width);
  function warp(p:Vector3) {
    const v=a.local(move(p)),x=Math.abs(v.x);
    if(v.y>low && v.y<high && x<width) {
      const back=from(v.y,3),goal=to(v.y,5);
      if(Number.isFinite(back+goal)) {
        const rise=smooth(v.y,low,b.top+.03)*(1-smooth(v.y,high-.044,high));
        const side=1-smooth(x,width*.55,width);
        const delta=clamp(goal-back,-.035,.026);
        const rear=1-smooth(v.z-back,.002,Math.max(.056,Math.abs(delta)*2.5));
        v.z+=delta*rise*side*rear;
      }
    }
    return a.world(v);
  }
  // Diffuse small steps in the rear profile only. Use the actual mismatch
  // to avoid erasing existing muscle relief on a close match.
  function smoothBack(rest:Vector3[],d:Vector3[],adj:Set<number>[],next:Vector3[]) {
    const active:{i:number;weight:number}[]=[],v=new Vector3();
    for(let i=0;i<d.length;i++) {
      a.local(v.addVectors(rest[i],d[i]));
      if(v.y<=low || v.y>=high || Math.abs(v.x)>=width || !adj[i].size) continue;
      const back=from(v.y,3),goal=to(v.y,5);
      if(!Number.isFinite(back+goal)) continue;
      const zone=smooth(v.y,low,low+.049)*(1-smooth(v.y,high-.036,high));
      const rear=1-smooth(v.z-Math.max(back,goal),.005,.046);
      const strength=smooth(Math.abs(goal-back),.001,.011);
      const weight=zone*rear*strength*(1-smooth(Math.abs(v.x),width*.65,width));
      if(weight>.001) active.push({i,weight});
    }
    for(let pass=0;pass<6;pass++) {
      for(const {i,weight} of active) {
        v.set(0,0,0);
        for(const j of adj[i]) v.add(rest[j]).add(d[j]);
        v.multiplyScalar(1/adj[i].size).sub(rest[i]);
        next[i].copy(d[i]).lerp(v,.52*weight);
      }
      for(const {i} of active) d[i].copy(next[i]);
    }
  }
  return {move:warp,smoothBack};
}
