import {Triangle,Vector3} from 'three';
import {clamp,smooth,type Anatomy} from './anatomy';
import {settleSkin} from './settleSkin';
import {projectHead,type Head} from './faceSurface';
import type {Part} from './glb';

//#GPT: sample the top of each shoulder independently at fixed distances
// from the midline. Exclude the helix and the cheek from the collar.
function roof(points:Vector3[]) {
  const values=new Float64Array(121).fill(Infinity);
  for(const p of points) {
    if(!p || p.y<.71 || p.y>1.66 || p.z>.27)continue;
    const at=(p.x+1.2)*50;
    for(let i=Math.max(0,Math.ceil(at-4));i<=Math.min(120,at+4);i++)
      values[i]=Math.min(values[i],p.y+.006*(i-at)**2);
  }
  return (x:number)=>{
    const at=(x+1.2)*50;
    let sum=0,mass=0;
    for(let i=Math.max(0,Math.ceil(at-5));i<=Math.min(120,at+5);i++){
      if(!Number.isFinite(values[i]))continue;
      const w=1-smooth(Math.abs(i-at),0,5);
      sum+=values[i]*w;mass+=w;
    }
    return mass?sum/mass:NaN;
  };
}

//#GPT: a face-only projection ends before the shoulder. Keep reference
// triangles down to the clavicles and include the back of the ear.
function surface(goal:Part,b:Anatomy,h:number) {
  const points:Vector3[]=[],bins=new Map<number,Triangle[]>();
  const cell=(x:number)=>Math.floor(x/.085),key=(i:number,j:number,k:number)=>(i*64+j)*64+k;
  for(let i=0;i<goal.points.length;i+=3){
    const p=b.local(new Vector3().fromArray(goal.points,i));
    p.setY(1-p.y).divideScalar(h);
    if(p.y>.15 && p.y<1.88 && Math.abs(p.x)<1.36)points[i/3]=p;
  }
  for(let i=0;i<goal.indices.length;i+=3) {
    const a=points[goal.indices[i]],m=points[goal.indices[i+1]],c=points[goal.indices[i+2]];
    if(!a||!m||!c)continue;
    const t=new Triangle(a,m,c),p=t.getMidpoint(new Vector3());
    const id=key(cell(p.x),cell(p.y),cell(p.z));
    if(!bins.has(id))bins.set(id,[]);
    bins.get(id)!.push(t);
  }
  const q=new Vector3();
  function nearest(p:Vector3,out:Vector3){
    const x=cell(p.x),y=cell(p.y),z=cell(p.z);
    let best=.085**2;
    out.copy(p);
    for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++) {
      const bucket=bins.get(key(i,j,k));
      if(!bucket)continue;
      for(const t of bucket){
        const dist=t.closestPointToPoint(p,q).distanceToSquared(p);
        if(dist<best){best=dist;out.copy(q);}
      }
    }
  }
  // Use the surface below the chin rather than letting an anterior
  // neck vertex jump to the mandible when the two almost touch.
  const grid=new Float32Array(61*65).fill(-Infinity);
  for(const p of points)if(p && p.y>1.01 && p.y<1.46 && Math.abs(p.x)<.31 && p.z>0){
    const row=(p.y-1)*140,col=30+p.x*100;
    for(let i=Math.max(0,Math.floor(row)-5);i<=Math.min(64,Math.ceil(row)+5);i++)
      for(let j=Math.max(0,Math.floor(col)-4);j<=Math.min(60,Math.ceil(col)+4);j++){
        const k=i*61+j;
        grid[k]=Math.max(grid[k],p.z-.0017*((col-j)**2+(row-i)**2));
      }
  }
  function throat(p:Vector3){
    const x=Math.abs(p.x);
    if(p.y<.92 || p.y>1.39 || p.z<=0 || x>.245)return;
    const goal=grid[Math.round(Math.max(.04,p.y-1)*140)*61+Math.round(30+p.x*100)];
    if(!Number.isFinite(goal))return;
    const w=smooth(p.y,.92,1.035)*(1-smooth(p.y,1.18,1.39))*
      (1-smooth(x,.1,.24))*smooth(p.z,.02,.12)*(1-smooth(p.z,.26,.35));
    p.z+=w*clamp(goal-p.z,-.024,.024)*.66;
  }
  return {top:roof(points),nearest,throat};
}

//#GPT: lower an oversized trapezius by the measured height difference,
// then fair the lateral neck and pinna on the actual target surface.
// All distances use the destination crown-to-chin length.
export function neckEars(goal:Part,a:Anatomy,b:Anatomy,h:number,head:Head) {
  const scale=h/head.unit;
  const sides=[-1,1].map(side=>projectHead(head,400,side*Math.PI/2,0,.54*scale,.72*scale));
  // Outer relief in both lateral projections, sampled away from the raw
  // silhouette so the rear wall of the ear keeps its thickness.
  function pinna(p:Vector3,finish=0){
    const sign=Math.sign(p.x),view=sides[sign>0?1:0];
    const x=Math.round(200-sign*(p.z-b.frame.head.z/h)*view.scale*scale);
    const y=Math.round(200+(p.y-.54)*view.scale*scale);
    if(x<1||x>=399||y<1||y>=399)return;
    const k=x+400*y,v=view.z;
    const target=(4*v[k]+v[k-1]+v[k+1]+v[k-400]+v[k+400])/(8*scale);
    const diff=target-Math.abs(p.x);
    if(!Number.isFinite(diff))return;
    if(finish){
      p.x+=sign*diff*.93*finish;
      return;
    }
    const weight=smooth(Math.abs(p.x),.18,.315)*(1-smooth(diff,.034,.15));
    p.x+=sign*clamp(diff,-.04,.04)*weight*.48*smooth(Math.abs(diff),.01,.047);
  }
  const ref=surface(goal,b,h);
  return (rest:Vector3[],d:Vector3[],adj:Set<number>[],tri:Uint32Array)=>{
    const base=d.map(v=>v.clone());
    const points:Vector3[]=[],active:number[]=[],weight=new Float32Array(d.length);
    const ear=new Float32Array(d.length),next:Vector3[]=[];
    for(let i=0;i<d.length;i++){
      const p=a.local(new Vector3().addVectors(rest[i],d[i]));
      points[i]=p.setY(1-p.y).divideScalar(h);
    }
    const source=roof(points);
    const fall=(x:number)=>clamp(ref.top(x)-source(x),0,.41);
    for(let i=0;i<d.length;i++){
      const p=points[i],x=Math.abs(p.x),{y,z}=p;
      if(y<.26||y>1.7||x>1.16||z>.39||!adj[i].size)continue;
      ear[i]=smooth(x,.127,.252)*smooth(y,.235,.403)*(1-smooth(y,.59,.735))*
        smooth(z,-.195,-.078)*(1-smooth(z,.15,.23));
      const neck=smooth(y,.56,.795)*(1-smooth(y,1.3,1.66))*(1-smooth(x,.83,1.15))*
        (1-smooth(z,.15+.14*smooth(y,.86,1),.36+.07*smooth(y,.86,.98)))*
        (1-smooth(z,.115,.26)*(1-smooth(y,.85,1.02)));
      const drop=fall(Math.sign(p.x)*Math.max(.4,x));
      if(neck && Number.isFinite(drop)){
        const side=smooth(x,.16,.44);
        const lift=smooth(y,.595,.78)*(1-smooth(z,-.04,.105)*(1-smooth(y,.68,.84)))*(1-smooth(y,.94,1.62))*(1-smooth(z,.06,.24));
        p.y+=drop*side*lift*(1-smooth(x,.84,1.15));
        p.x*=1-.19*side*smooth(drop,.04,.28)*neck;
      }
      weight[i]=Math.max(ear[i],neck);
      if(weight[i]>.001){active.push(i);next[i]=new Vector3();}
    }
    const avg=new Vector3(),hit=new Vector3();
    for(let pass=0;pass<32;pass++){
      for(const i of active){
        const p=points[i],w=weight[i],out=next[i];
        let sum=0;
        avg.setScalar(0);
        for(const j of adj[i]){
          const v=1/Math.max(.003,rest[i].distanceTo(rest[j])/(h*a.height));
          avg.addScaledVector(points[j],v);sum+=v;
        }
        out.copy(p).lerp(avg.divideScalar(sum),w*(ear[i]>.4?.36:.5));
        if(pass%3===2 || pass>27){
          ref.nearest(out,hit);
          out.lerp(hit,w*(pass>27?.47:.28));
          if(pass>=18&&ear[i]>.33)pinna(out);
          if(pass>=11)ref.throat(out);
        }
      }
      for(const i of active)points[i].copy(next[i]);
    }
    for(const i of active){
      const p=points[i].multiplyScalar(h);
      d[i].copy(a.world(p.setY(1-p.y))).sub(rest[i]);
    }
    settleSkin(rest,d,base,adj,tri,a.height,true);
    // Transfer the visible helix after the collar has settled. The inner
    // and outer walls must remain ordered along the lateral viewing ray.
    for(let i=0;i<d.length;i++)base[i].copy(d[i]);
    for(const i of active) {
      if(ear[i]<.01)continue;
      const p=a.local(next[i].addVectors(rest[i],d[i]));
      p.setY(1-p.y).divideScalar(h);
      pinna(p,smooth(ear[i],.01,.44));
      p.multiplyScalar(h);
      d[i].copy(a.world(p.setY(1-p.y))).sub(rest[i]);
    }
    settleSkin(rest,d,base,adj,tri,a.height,true);
  };
}
