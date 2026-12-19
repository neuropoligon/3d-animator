import {MathUtils,Triangle,Vector3} from 'three';
import {smooth,type Anatomy} from './anatomy';
import type {Part} from './glb';

const cell=.023;
const grid=(v:number)=>Math.floor(v/cell);
const hash=(x:number,y:number,z:number)=>(x*512+y)*512+z;

//#GPT: local point-to-plane registration after the proportions pass. Use the
// target triangles, independent of their tessellation, UV islands or skin.
export function surface(parts:Part[],a:Anatomy,b:Anatomy) {
  const buckets=new Map<number,number[]>(), triangles:Triangle[]=[], normals:Vector3[]=[];
  const point=new Vector3(),near=new Vector3(),v=new Vector3(),hit=new Vector3();
  const sources:{part:Part;i:number}[]=[];
  const centers:Vector3[]=[],radii:number[]=[];
  for(const part of parts) {
    const {points,indices}=part;
    const at=(i:number)=>b.local(new Vector3().fromArray(points,3*indices[i]));
    for(let i=0;i<indices.length;i+=3) {
      const t=new Triangle(at(i),at(i+1),at(i+2));
      t.getMidpoint(v);
      if(v.y>.9 || v.y<.06) continue;
      const key=hash(grid(v.x),grid(v.y),grid(v.z));
      let list=buckets.get(key);
      if(!list) {list=[];buckets.set(key,list);}
      if(list.length>700) continue;
      list.push(triangles.length);
      sources.push({part,i});triangles.push(t);
      normals.push(t.getNormal(new Vector3()));
      centers.push(v.clone());
      radii.push(Math.max(v.distanceTo(t.a),v.distanceTo(t.b),v.distanceTo(t.c)));
    }
  }
  const comparable=Math.abs(a.armAngle-b.armAngle)<.22;
  const minArm=Math.min(a.shoulder,b.shoulder);
  // A change of basis is a proper rotation and uniform scale.
  const origin=a.local(new Vector3());
  const normalToLocal=(p:Vector3)=>{
    return a.local(p).sub(origin).normalize();
  };
  // Use limb and spine landmarks in normalized target space. Keep the
  // crotch, belt seam, fingers and face outside the fine registration.
  const hip=b.frame.hip.y,ankle=b.frame.foot.y;
  const end=b.frame.arm.y;
  function region(u:number,y:number) {
    const legs=smooth(y,ankle+.012,ankle+.084)*(1-smooth(y,b.join+.01,hip+.012))*
      smooth(u,.004,b.frame.hip.x*.49)*(1-smooth(u,.195,.25));
    const torso=smooth(y,hip-.025,hip+.062)*(1-smooth(y,end-.015,end+.036))*
      (1-smooth(u,b.frame.arm.x*.71,b.frame.arm.x*1.17));
    return Math.max(torso,legs);
  }
  return (position:Vector3,normal:Vector3,delta:Vector3,fine=false,shade?:Vector3)=>{
    a.local(point.copy(position));
    const {x,y,z}=point,u=Math.abs(x);
    const area=fine?region(u,y):0;
    if(fine && area<=.001) return 0;
    const hand=smooth(u,b.half*.61,b.half*.79);
    const crossPose=comparable?0:smooth(u,minArm*.59,minArm*1.04)*smooth(y,b.join+.01,b.pit-.02);
    const belt=smooth(y,b.join-.02,b.join+.04)*(1-smooth(y,b.join+.085,b.join+.16));
    // Sampling is already in target space. A low source neck must not cut
    // off the upper chest or deltoids after the shoulder line moves up.
    const stop=MathUtils.lerp(Math.min(b.frame.head.y-.018,b.top+.047),b.top+.092,
      smooth(u,b.frame.arm.x*.43,b.frame.arm.x*.88));
    const weight=(1-.63*belt)*smooth(y,.085,.169)*(1-smooth(y,stop-.042,stop))*(1-hand)*(1-crossPose);
    if(weight<=.001) return 0;
    normalToLocal(normal);
    // Once proportions match, prefer points on the normal line through
    // the vertex. A nearest-point search alone bridges shallow grooves.
    const radius=fine ? .014 : .035;
    const plane=normal.dot(point);
    let best=radius**2, amount=0,match=-1;
    const cx=grid(x),cy=grid(y),cz=grid(z);
    for(let i=cx-1;i<=cx+1;i++) for(let j=cy-1;j<=cy+1;j++) for(let k=cz-1;k<=cz+1;k++) {
      const list=buckets.get(hash(i,j,k));
      if(!list) continue;
      for(const id of list) {
        // The small projection radius excludes most of the broad-phase grid.
        if(fine && centers[id].distanceToSquared(point)>(radii[id]+radius)**2) continue;
        const facing=normals[id].dot(normal);
        if(facing<(fine ? .27 : .23)) continue;
        triangles[id].closestPointToPoint(point,near);
        const dist=near.distanceToSquared(point);
        const offset=near.dot(normal)-plane;
        const tangent=Math.max(0,dist-offset*offset);
        const score=fine ? dist+2*tangent+(1-facing)*.000001 : dist*(1.8-.8*facing)+(1-facing)*.000045;
        if(score>=best) continue;
        best=score;match=id;hit.copy(near);
        amount=offset;
      }
    }
    if(match<0) return 0;
    const facing=normals[match].dot(normal);
    const gain=weight*(1-smooth(Math.abs(amount),radius*.60,radius))*(fine?smooth(facing,.27,.68):1);
    if(shade) {
      // Interpolate the target shading at the contact, fading across pose
      // changes and surface folds. Never transfer its UVs or materials.
      const {part,i}=sources[match];
      if(part.normals) {
        triangles[match].getBarycoord(hit,v);
        for(let k=0;k<3;k++) {
          near.fromArray(part.normals,3*part.indices[i+k]);
          if(b.swap) near.set(near.z,near.y,-near.x);
          near.x*=b.front;near.z*=b.front;
          shade.addScaledVector(near,v.getComponent(k));
        }
        shade.normalize();
        const confidence=smooth(shade.dot(normal),.29,.72);
        if(a.swap) shade.set(-shade.z,shade.y,shade.x);
        shade.x*=a.front;shade.z*=a.front;
        shade.multiplyScalar((fine ? .99 : .73)*gain*confidence);
      }
    }
    delta.copy(normal).multiplyScalar(gain*amount*a.height*(fine?area:1));
    // Keep the sternum on its side of the sagittal plane, even when two
    // opposing folds are within the search radius.
    if(y>hip && y<end+.04 && u<.015) delta.x*=smooth(u,0,.015);
    if(a.swap) delta.set(-delta.z,delta.y,delta.x);
    delta.x*=a.front;delta.z*=a.front;
    return area*gain;
  };
}
