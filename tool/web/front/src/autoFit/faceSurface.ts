import {Vector3} from 'three';
import {anatomy} from './anatomy';
import {Glb} from './glb';
import {checkRig} from './rig';

export type XYZ=[number,number,number];
export type Anchor={mesh:number;part:number;triangle:number;weights:XYZ;xyz:XYZ};
type Face={mesh:number;part:number;triangle:number;a:Vector3;b:Vector3;c:Vector3};

//#GPT: use the same upright character frame as body registration.
// X is lateral, Y runs down from the crown and Z points towards the viewer.
export function headSurface(bytes:ArrayBuffer) {
  const g=new Glb(bytes),parts=g.parts(),shape=anatomy(parts,checkRig(g));
  const {head}=shape.frame;
  // Some rigs place the head pivot near the eyes. Include the jaw by
  // measuring the crown-to-eye distance as a second scale reference.
  const eyes=(g.doc.skins[0].joints as number[]).filter(i=>/(?:left|right)eye$|^eye[._][lr]$/i.test(g.doc.nodes[i].name));
  const eyeY=eyes.length===2?eyes.reduce((s,i)=>s+shape.local(new Vector3().setFromMatrixPosition(g.world[i])).y/2,0):1;
  const unit=Math.max(1-head.y,1.95*(1-eyeY));
  if(unit<.045 || unit>.32) throw Error('head');
  // Prefer the actual eyeball centre. A transferred eye joint can still
  // be in the rest position of an earlier evolution stage.
  const sockets:Vector3[]=[];
  if(eyes.length===2)for(const {points,mesh} of parts) {
    if(!/^eye[._][lr]$/i.test(g.doc.meshes[mesh].name))continue;
    const min=new Vector3(Infinity,Infinity,Infinity),max=min.clone().negate(),p=new Vector3();
    for(let i=0;i<points.length;i+=3){shape.local(p.fromArray(points,i));min.min(p);max.max(p);}
    sockets.push(min.lerp(max,.5));
  }
  if(!sockets.length && eyes.length===2)for(const i of eyes)sockets.push(shape.local(new Vector3().setFromMatrixPosition(g.world[i])));
  const faces:Face[]=[];
  for(const {mesh,part,points,indices} of parts) {
    const vertices:Vector3[]=[];
    for(let i=0;i<points.length;i+=3) {
      const v=shape.local(new Vector3().fromArray(points,i));
      if(v.y<1-unit*1.35 || Math.abs(v.x-head.x)>unit*1.2) continue;
      vertices[i/3]=v.set(v.x-head.x,1-v.y,v.z-head.z).divideScalar(unit);
    }
    for(let j=0;j<indices.length;j+=3) {
      const a=vertices[indices[j]],b=vertices[indices[j+1]],c=vertices[indices[j+2]];
      if(a && b && c) faces.push({mesh,part,triangle:j/3,a,b,c});
    }
  }
  if(faces.length<160) throw Error('head');
  const world=(v:Vector3)=>shape.world(v.clone().multiplyScalar(unit).add(head).setY(1-v.y*unit));
  const local=(xyz:XYZ)=>{
    const p=shape.local(new Vector3(...xyz));
    return p.set(p.x-head.x,1-p.y,p.z-head.z).divideScalar(unit);
  };
  return {faces,world,local,scale:shape.height*unit,unit,eyeY,sockets};
}
export type Head=ReturnType<typeof headSurface>;

//#GPT: depth buffering provides exact triangle provenance even for points
// inside a wide polygon, without snapping a lid to the closest vertex.
export function projectHead(head:Pick<Head,'faces'|'world'>,size:number,yaw=0,cx=0,cy=.53,span=1.86,cz=0) {
  const sin=Math.sin(yaw),cos=Math.cos(yaw),scale=size/span;
  const project=(v:Vector3)=>new Vector3(size*.5+scale*((v.x-cx)*cos-(v.z-cz)*sin),
    size*.5+scale*(v.y-cy),v.z*cos+v.x*sin);
  const z=new Float64Array(size*size).fill(-Infinity);
  const face=new Int32Array(z.length).fill(-1);
  const u=new Float32Array(z.length),v=new Float32Array(z.length);
  for(const [id,f] of head.faces.entries()) {
    const a=project(f.a),b=project(f.b),c=project(f.c);
    const x0=Math.max(0,Math.ceil(Math.min(a.x,b.x,c.x))),x1=Math.min(size-1,Math.floor(Math.max(a.x,b.x,c.x)));
    const y0=Math.max(0,Math.ceil(Math.min(a.y,b.y,c.y))),y1=Math.min(size-1,Math.floor(Math.max(a.y,b.y,c.y)));
    const bx=b.x-a.x,by=b.y-a.y,dx=c.x-a.x,dy=c.y-a.y,det=bx*dy-by*dx;
    if(Math.abs(det)<1e-8) continue;
    for(let y=y0;y<=y1;y++) for(let x=x0;x<=x1;x++) {
      const s=((x-a.x)*dy-(y-a.y)*dx)/det,t=((y-a.y)*bx-(x-a.x)*by)/det;
      if(s<0 || t<0 || s+t>1) continue;
      const i=y*size+x,h=a.z+s*(b.z-a.z)+t*(c.z-a.z);
      if(h<=z[i]) continue;
      z[i]=h;face[i]=id;u[i]=s;v[i]=t;
    }
  }
  function anchor(i:number):Anchor {
    const {mesh,part,triangle,a,b,c}=head.faces[face[i]];
    const s=u[i],t=Math.min(1-s,v[i]),w=1-s-t;
    const point=a.clone().multiplyScalar(w).addScaledVector(b,s).addScaledVector(c,t);
    return {mesh,part,triangle,weights:[w,s,t],xyz:head.world(point).toArray()};
  }
  return {size,z,face,scale,project,anchor};
}
export type Depth=ReturnType<typeof projectHead>;
