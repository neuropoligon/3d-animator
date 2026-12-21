import {Vector3} from 'three';
import {smooth,type Anatomy} from './anatomy';
import type {faceMap} from './faceMap';
import type {Anchor} from './faceSurface';
import type {Part} from './glb';

type MapData=ReturnType<typeof faceMap>;
type Sample={p:Vector3;v:Vector3;w:number};
const point=(s:Anatomy,m:Anchor)=>s.local(new Vector3(...m.xyz));
const chin=(s:Anatomy,f:MapData)=>1-point(s,f.marks.find(m=>m.name==='chin.lower')!).y;

//#GPT: interpolate residuals in rest space across material and mesh
// boundaries. A point on a lid seam gets the same shift on both sides.
function layer(samples:Sample[],radius:number,prior:number) {
  const scale=1/(radius*3.5);
  const bins=new Map<number,Sample[]>();
  const hash=(i:number,j:number,k:number)=>(i*512+j)*512+k;
  const cell=(x:number)=>Math.floor(x*scale);
  for(const s of samples) {
    const key=hash(cell(s.p.x),cell(s.p.y),cell(s.p.z));
    if(!bins.has(key))bins.set(key,[]);
    bins.get(key)!.push(s);
  }
  return (p:Vector3,out:Vector3)=>{
    const x=cell(p.x),y=cell(p.y),z=cell(p.z);
    let sum=prior;
    out.setScalar(0);
    for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++) {
      const bucket=bins.get(hash(i,j,k));
      if(!bucket)continue;
      for(const s of bucket) {
        const d=s.p.distanceToSquared(p)/(radius*radius);
        if(d>12.25)continue;
        const w=s.w*Math.exp(-.5*d);
        out.addScaledVector(s.v,w);sum+=w;
      }
    }
    return out.divideScalar(sum);
  };
}

//#GPT: separated eyes and dental hardware cannot be registered as if
// every control belonged to one primitive. Use one field for all pieces.
export function riggedFace(from:MapData,to:MapData,a:Anatomy,b:Anatomy) {
  const h=chin(a,from),goal=chin(b,to),ratio=goal/h;
  const src=a.frame.head,dst=b.frame.head;
  const az=a.torso(.978).b,bz=b.torso(.978).b;
  function coarse(p:Vector3,out:Vector3) {
    return out.set(dst.x+(p.x-src.x)*ratio,1+(p.y-1)*ratio,bz+(p.z-az)*ratio);
  }
  const controls:Sample[]=[];
  const tmp=new Vector3();
  function pair(x:Anchor,y:Anchor,w:number) {
    const p=point(a,x),v=point(b,y).sub(coarse(p,tmp));
    controls.push({p,v:v.clampLength(0,goal*.41),w});
  }
  const names=new Map(to.marks.map(m=>[m.name,m]));
  for(const m of from.marks) {
    const end=names.get(m.name);
    if(end)pair(m,end,m.region==='ear'?9:m.estimated || end.estimated?2:5);
  }
  const landmarks=controls.length;
  for(let i=0;i<from.dense.length;i++)pair(from.dense[i],to.dense[i],.36);
  for(const [name,x] of from.rimPoints) {
    const y=to.rimPoints.get(name);
    if(y)pair(x,y,1);
  }
  if(landmarks<50 || !(ratio>.5 && ratio<1.85))throw Error('features');
  const broad=layer(controls,.125*h,3);
  const detail=layer(controls.map(s=>({...s,v:s.v.clone().sub(broad(s.p,tmp))})),.060*h,5);
  const local=new Vector3(),target=new Vector3();
  function shift(p:Vector3,body:Vector3) {
    a.local(local.copy(p));
    const x=Math.abs(local.x-src.x)/h,z=(local.z-src.z)/h,y=(1-local.y)/h;
    const bottom=1.04+.19*smooth(z,.09,.38)-.24*smooth(x,.31,.59);
    const strength=(1-smooth(y,bottom-.24,bottom))*(1-smooth(x,.73,.92));
    if(strength<=0)return body;
    coarse(local,target);
    target.addScaledVector(broad(local,tmp),smooth(y,0,.2));
    target.addScaledVector(detail(local,tmp),smooth(y,0,.24));
    return body.lerp(a.world(target),strength);
  }
  function apply(_part:Part,rest:Vector3[],d:Vector3[]) {
    const q=new Vector3();
    for(let i=0;i<rest.length;i++) {
      q.addVectors(rest[i],d[i]);
      d[i].copy(shift(rest[i],q)).sub(rest[i]);
    }
  }
  return {apply,shift,landmarks,samples:from.dense.length,layered:false,layers:undefined};
}
