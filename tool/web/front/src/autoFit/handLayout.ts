import {Vector3} from 'three';
import {clamp,smooth} from './anatomy';

export const names=['Index','Middle','Ring','Pinky','Thumb'];
const quantile=(a:number[],t:number)=>a.sort((x,y)=>x-y)[Math.floor((a.length-1)*t)];

//#GPT: use transverse slices of the actual hand. Four longitudinal bands
// also work where neighbouring fingers touch along part of their length.
export function layout(points:Vector3[]) {
  const tips=points.filter(p=>p.x>.775 && p.x<.94);
  if(tips.length<32) return;
  const left=quantile(tips.map(p=>p.z),.02),right=quantile(tips.map(p=>p.z),.98);
  const width=right-left;
  if(width<.28 || width>1.08) return;
  const pitch=width/4;
  const centers=names.slice(0,4).map((_,i)=>right-pitch*(i+.5));
  for(let pass=0;pass<5;pass++) {
    const groups=centers.map(()=>[] as number[]);
    for(const p of tips) {
      let best=0;
      for(let i=1;i<4;i++) if(Math.abs(p.z-centers[i])<Math.abs(p.z-centers[best])) best=i;
      groups[best].push(p.z);
    }
    for(let i=0;i<4;i++) {
      const row=groups[i];
      if(row.length<4) return;
      const mid=(quantile(row,.04)+quantile(row,.96))*.5;
      centers[i]=mid*.8+(right-pitch*(i+.5))*.2;
    }
  }
  const lines=centers.map((z,i)=>{
    const band=points.filter(p=>Math.abs(p.z-z)<pitch*.46);
    const reach=quantile(band.map(p=>p.x),.995);
    const root=clamp(.47+(reach-.96)*.34,.4,.51);
    return [root,root+.43*(reach-root),root+.735*(reach-root),reach].map(x=>{
      const row=band.filter(p=>Math.abs(p.x-x)<.063);
      const y=row.length>=4?(quantile(row.map(p=>p.y),.1)+quantile(row.map(p=>p.y),.9))*.5:0;
      return new Vector3(x,x===root?clamp(y,-.026,.018):y,z+(1.5-i)*pitch*.06*(x-root));
    });
  });
  const side=points.filter(p=>p.x>.25 && p.x<.62 && p.z>centers[0]+pitch*.17 && p.y<-.095);
  if(side.length<12) return;
  const limit=quantile(side.map(q=>q.x),.89);
  const tip=side.filter(p=>p.x>=limit);
  const end=tip.reduce((v,p)=>v.add(p),new Vector3()).divideScalar(tip.length);
  const joint=new Vector3(.12,-.094,centers[0]-.08);
  const thumb=[0,.45,.75,1].map(t=>joint.clone().lerp(end,t).add(new Vector3(0,-.022,.03).multiplyScalar(Math.sin(Math.PI*t))));
  lines.push(thumb);
  if(lines.some(line=>line.some((p,i)=>!Number.isFinite(p.lengthSq()) || (i>0 && line[i-1].distanceTo(p)<.026)))) return;
  return {lines,centers,pitch,width};
}

export type Layout=NonNullable<ReturnType<typeof layout>>;

//#GPT: follow the thumb's connected component beyond the web. Proximity
// alone can bind the underside of the index finger to the thumb tip.
export function splitThumb(points:Map<number,Vector3>,indices:Uint32Array,plan:Layout) {
  const keys=new Map<string,number>(),ids=new Map<number,number>();
  const verts:Vector3[]=[],adj:Set<number>[]=[];
  for(const [i,p] of points) {
    const key=p.toArray().join();
    if(!keys.has(key)) {keys.set(key,verts.length);verts.push(p);adj.push(new Set());}
    ids.set(i/4,keys.get(key)!);
  }
  for(let i=0;i<indices.length;i++) {
    const a=ids.get(indices[i]),b=ids.get(indices[i%3===2?i-2:i+1]);
    if(a!==undefined && b!==undefined) {adj[a].add(b);adj[b].add(a);}
  }
  for(let cut=.26;cut<.55;cut+=.012) {
    const seen=new Set<number>();
    for(let i=0;i<verts.length;i++) {
      if(seen.has(i) || verts[i].x<cut) continue;
      const group=new Set([i]);
      let max=0,z=0;
      for(const j of group) {
        seen.add(j);max=Math.max(max,verts[j].x);z+=verts[j].z;
        for(const n of adj[j]) if(verts[n].x>=cut) group.add(n);
      }
      if(max<cut+.09 || max>.73 || group.size<12 || z/group.size<plan.centers[0]) continue;
      const score=verts.map((p,j)=>group.has(j)?1:p.x>=cut?0:
        smooth(p.z,plan.centers[0]-.12,plan.centers[0]+.02)*(1-smooth(p.y,-.145,-.036)));
      // Diffuse only along the mesh across the thumb web. This avoids
      // sending the thumb tip's transforms into the index finger.
      for(let pass=0;pass<28;pass++) {
        const old=score.slice();
        for(let j=0;j<verts.length;j++) {
          if(verts[j].x>cut+.109 || !adj[j].size) continue;
          let sum=0,n=0;
          for(const k of adj[j]) {
            const w=1/Math.max(.001,verts[j].distanceTo(verts[k]));
            sum+=old[k]*w;n+=w;
          }
          score[j]=.32*old[j]+.68*sum/n;
        }
      }
      return (k:number)=>score[ids.get(k/4)!];
    }
  }
  return ()=>undefined;
}

//#GPT: pass the palm's influence to each phalanx across a finite joint band.
// Use the same positions at UV splits. Webbing can share two adjacent chains.
export function paint(p:Vector3,hand:Layout,separate?:number) {
  const {lines,centers,pitch}=hand;
  const thumb=lines[4];
  const edge=centers[0]+pitch*.05;
  const under=1-smooth(p.y,-.14,-.075);
  const share=separate??smooth(p.z,edge-.15,edge-.01)*Math.max(under,smooth(p.z,edge+.028,edge+.096))*(1-smooth(p.x,.57,.65));
  const row=centers.map((z,i)=>({i,dist:Math.abs(p.z-z)})).sort((a,b)=>a.dist-b.dist);
  const mix=.5*(1-smooth(row[1].dist-row[0].dist,0,pitch*(1.3-.83*smooth(p.x,.58,.84))));
  const weights=[0,...Array(15).fill(0)] as number[];
  const v=new Vector3();
  function add(i:number,gain:number) {
    if(!gain) return;
    const line=lines[i];
    const axis=i===4?thumb[3].clone().sub(thumb[0]).normalize():new Vector3(1,0,0);
    let prev=1;
    for(let j=0;j<3;j++) {
      const radius=j===0?(i===4 ? .185 : .133):i===4 ? .093 : .082;
      const t=Math.min(prev,smooth(v.subVectors(p,line[j]).dot(axis),-radius,radius));
      weights[j===0?0:3*i+j]+=gain*(prev-t);
      prev=t;
    }
    weights[3*i+3]+=gain*prev;
  }
  add(4,share);
  add(row[0].i,(1-share)*(1-mix));
  add(row[1].i,(1-share)*mix);
  return weights;
}
