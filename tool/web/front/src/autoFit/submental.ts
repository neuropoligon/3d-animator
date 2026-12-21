import {Vector3} from 'three';
import {smooth,clamp,type Anatomy} from './anatomy';
import {projectHead,type Head} from './faceSurface';
import {fitDetail} from './fitDetail';
import {settleSkin} from './settleSkin';
import type {Part} from './glb';

//#GPT: look up towards the jaw at 45 degrees. Unlike a front depth
// buffer this view sees the underside of the chin and the throat.
function below(goal:Part,b:Anatomy,h:number) {
  const scale=Math.SQRT1_2,points:Vector3[]=[],faces:Head['faces']=[];
  for(let k=0;k<goal.points.length;k+=3){
    const p=b.local(new Vector3().fromArray(goal.points,k));
    p.setY(1-p.y).divideScalar(h);
    if(Math.abs(p.x)<.45 && p.y>.59 && p.y<1.78 && p.z>-.08)
      points[k/3]=p.set(p.x,(p.y-p.z)*scale,(p.y+p.z)*scale);
  }
  for(let k=0;k<goal.indices.length;k+=3){
    const a=points[goal.indices[k]],m=points[goal.indices[k+1]],c=points[goal.indices[k+2]];
    if(a&&m&&c)faces.push({a,b:m,c,mesh:goal.mesh,part:goal.part,triangle:k/3});
  }
  const world=(v:Vector3)=>b.world(new Vector3(v.x*h,1-(v.y+v.z)*scale*h,(v.z-v.y)*scale*h));
  const view=projectHead({faces,world},480,0,0,.573,.87);
  for(const p of points)if(p)p.set(p.x,(p.z+p.y)*scale,(p.z-p.y)*scale);
  const front=projectHead({faces,world:v=>b.world(new Vector3(v.x*h,1-v.y*h,v.z*h))},480,0,0,1.26,.84);
  const throat=(p:Vector3)=>{
    const x=Math.round(240+p.x*front.scale),y=Math.round(240+(p.y-1.26)*front.scale);
    if(x<8||x>=472||y<8||y>=472)return NaN;
    let sum=0;
    for(let i=-6;i<=6;i+=3)for(let j=-6;j<=6;j+=3)sum+=front.z[(y+i)*480+x+j];
    return sum/25;
  };
  const depth=(x:number,t:number)=>{
    const i=Math.round(240+x*view.scale),j=Math.round(240+(t-.573)*view.scale);
    if(i<5||i>474||j<5||j>474)return NaN;
    let sum=0,mass=0;
    for(let v=-4;v<=4;v+=2)for(let u=-4;u<=4;u+=2){
      const z=view.z[(j+v)*480+i+u];
      if(!Number.isFinite(z))continue;
      const w=1/(4+u*u+v*v);
      mass+=w;sum+=w*z;
    }
    return mass?sum/mass:NaN;
  };
  return {depth,throat};
}

//#GPT: the original arc below a long jaw can turn back on itself after
// registration. Sample along its rest order to avoid pinching the throat.
export function submental(goal:Part,a:Anatomy,b:Anatomy,h:number,sourceHeight:number){
  const {depth,throat}=below(goal,b,h);
  return (rest:Vector3[],d:Vector3[],adj:Set<number>[],tri:Uint32Array)=>{
    const s=Math.SQRT1_2,p=new Vector3(),r=new Vector3();
    const base=d.map(v=>v.clone()),mask=new Float32Array(d.length),pts:Vector3[]=[],next:Vector3[]=[],active:number[]=[];
    let recessed=0,samples=0;
    for(let i=0;i<rest.length;i++){
      a.local(p.addVectors(rest[i],d[i]));
      p.setY(1-p.y).divideScalar(h);
      const x=Math.abs(p.x),{y,z}=p;
      if(x>.30||y<.697||y>1.485||z<-.02||z>.54)continue;
      a.local(r.copy(rest[i]));
      r.setY(1-r.y).divideScalar(sourceHeight);
      const w=(1-smooth(x,.155,.29))*smooth(y,.761,.831)*(1-smooth(y,1.275,1.48))*
        smooth(z,-.016,.138)*(1-smooth(z,.405,.495))*smooth(r.y,.81,.918);
      if(!w||!adj[i].size)continue;
      active.push(i);mask[i]=w;next[i]=p.clone();
      const t=(y-z)*s;
      if(x<.09 && y>.807 && y<1.064 && z>.199 && z<.375){
        samples++;
        if(y<.912 && depth(x,t)-(y+z)*s>.081)recessed++;
      }
      const along=t+clamp((r.y-r.z)*s-t,-.105,.105)*.8;
      const ref=depth(p.x,along);
      if(!Number.isFinite(ref)){pts[i]=p.clone();continue;}
      p.y+=w*((along+ref)*s-y);
      p.z+=w*((ref-along)*s-z);
      pts[i]=p.clone();
    }
    // Leave an already continuous throat unchanged.
    if(recessed<Math.max(3,.19*samples))return;
    for(const i of active)for(const j of adj[i])if(!pts[j]){
      a.local(p.addVectors(rest[j],d[j]));
      pts[j]=p.clone().setY(1-p.y).divideScalar(h);
    }
    for(let k=0;k<29;k++){
      for(const i of active){
        p.setScalar(0);
        for(const j of adj[i])p.add(pts[j]);
        const out=next[i].copy(pts[i]).lerp(p.divideScalar(adj[i].size),.52*mask[i]);
        const t=(out.y-out.z)*s,g=depth(out.x,t);
        if(Number.isFinite(g)){
          const shift=.29*mask[i]*(g-(out.y+out.z)*s)*s;
          out.y+=shift;out.z+=shift;
        }
      }
      for(const i of active)pts[i].copy(next[i]);
    }
    for(const i of active){
      p.copy(pts[i]).multiplyScalar(h);
      d[i].copy(a.world(p.setY(1-p.y))).sub(rest[i]);
    }
    settleSkin(rest,d,base,adj,tri,a.height,true);
    // Refit shallow throat ridges left by the topology constraints.
    const lower:number[]=[];
    for(let i=0;i<d.length;i++){
      base[i].copy(d[i]);
      a.local(p.addVectors(rest[i],d[i]));
      p.setY(1-p.y).divideScalar(h);
      const w=smooth(p.y,1.005,1.078)*(1-smooth(p.y,1.392,1.58))*
        smooth(p.z,.023,.10)*(1-smooth(Math.abs(p.x),.172,.307));
      if(!w)continue;
      const goal=throat(p);
      if(!Number.isFinite(goal))continue;
      lower.push(i);
      p.z+=w*clamp(goal-p.z,-.047,.047);
      p.multiplyScalar(h);
      d[i].copy(a.world(p.setY(1-p.y))).sub(rest[i]);
    }
    fitDetail(rest,d,base,tri,lower,a.height);
  };
}
