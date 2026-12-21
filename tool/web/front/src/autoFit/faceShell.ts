import {Vector3} from 'three';
import {projectHead,type Head} from './faceSurface';
import type {Part} from './glb';
import {smooth,type Anatomy} from './anatomy';

//#GPT: count buried triangles on the skull. One missed view or a few
// hidden socket faces are not evidence of an internal surface.
export function shellSupport(head:Head,part:Part) {
  const visible=new Set<number>();
  const belongs=(f:Head['faces'][number])=>f.mesh===part.mesh && f.part===part.part;
  for(let k=0;k<8;k++) {
    const view=projectHead(head,320,k*Math.PI/4,0,.54,1.9,.28);
    for(const i of view.face) if(i>=0)visible.add(i);
  }
  let all=0,hidden=0;
  const vertices=new Set<number>();
  for(const [i,f] of head.faces.entries()) {
    if(!belongs(f))continue;
    if(f.a.y>.12 && f.a.y<.62 && Math.abs(f.a.x)<.31) {
      all++;
      if(!visible.has(i))hidden++;
    }
    if(visible.has(i))for(let j=0;j<3;j++)vertices.add(part.indices[3*f.triangle+j]);
  }
  if(all<100 || hidden<all*.34)return;
  return {vertices,ratio:hidden/all};
}

const hash=(x:number,y:number,z:number)=>(x*256+y)*256+z;

//#GPT: propagate the exterior displacement through the entire thickness,
// including the original body correction near the neck.
export function followSurface(support:NonNullable<ReturnType<typeof shellSupport>>,ids:Uint32Array,
  rest:Vector3[],d:Vector3[],shape:Anatomy) {
  const exposed=new Set<number>();
  for(const id of support.vertices)exposed.add(ids[id]);
  const unit=shape.height,cell=.038*unit;
  const grid=(v:number)=>Math.floor(v/cell);
  const bins=new Map<number,number[]>(),weight=new Float32Array(d.length);
  const p=new Vector3(),sum=new Vector3(),active:number[]=[];
  for(let i=0;i<rest.length;i++) {
    shape.local(p.copy(rest[i]));
    if(p.y<.726 || Math.abs(p.x)>.20)continue;
    weight[i]=smooth(p.y,.76,.799)*(1-smooth(Math.abs(p.x),.112,.16));
    if(weight[i])active.push(i);
    if(!exposed.has(i) && p.y>.815)continue;
    const {x,y,z}=rest[i],key=hash(grid(x),grid(y),grid(z));
    if(!bins.has(key))bins.set(key,[]);
    bins.get(key)!.push(i);
  }
  const fitted:Vector3[]=[];
  for(const i of active) {
    const q=rest[i],x=grid(q.x),y=grid(q.y),z=grid(q.z);
    const sigma=unit*(.0115-.004*smooth(shape.local(p.copy(q)).y,.85,.888));
    sum.setScalar(0);
    let total=0;
    for(let u=x-1;u<=x+1;u++)for(let v=y-1;v<=y+1;v++)for(let w=z-1;w<=z+1;w++) {
      const bucket=bins.get(hash(u,v,w));
      if(!bucket)continue;
      for(const j of bucket) {
        const f=q.distanceToSquared(rest[j])/(sigma*sigma);
        if(f>10.89)continue;
        const s=Math.exp(-.5*f);
        sum.addScaledVector(d[j],s);total+=s;
      }
    }
    if(total)fitted[i]=sum.clone().divideScalar(total);
  }
  for(const i of active)if(fitted[i])d[i].lerp(fitted[i],weight[i]);
  return weight;
}
