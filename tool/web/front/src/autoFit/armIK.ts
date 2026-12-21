import {Matrix4,Quaternion,Vector3} from 'three';
import type {Glb} from './glb';

export const pos=(m:Matrix4)=>new Vector3().setFromMatrixPosition(m);
export const rot=(m:Matrix4)=>new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(m));
export const V=(x=0,y=0,z=0)=>new Vector3(x,y,z);
export function frame(x:Vector3,z:Vector3) {
  const y=z.clone().cross(x).normalize();
  return new Quaternion().setFromRotationMatrix(new Matrix4().makeBasis(y.clone().cross(z),y,z));
}

//#GPT: measure wrist offset from the adjusted grip marker, including the
// hand rotation. The IK target is the wrist, not the shaft's centre.
export function arm(g:Glb,side:string) {
  const socket=g.doc.nodes.findIndex((n:any)=>n.name==='SF3D_Grip_'+side);
  if(socket<0) throw Error('socket');
  const hand=g.parent[socket],fore=g.parent[hand],upper=g.parent[fore],parent=g.parent[upper];
  const a=pos(g.world[upper]),b=pos(g.world[fore]),c=pos(g.world[hand]);
  const offset=pos(g.world[socket]).sub(c);
  const u=b.clone().sub(a),v=c.clone().sub(b);
  const l=u.length(),r=v.length();
  if(Math.min(l,r)<1e-4) throw Error('arm');
  return {socket,hand,fore,upper,parent,offset,u:u.normalize(),v:v.normalize(),l,r,
    length:l+r,base:rot(g.world[upper]),joint:rot(g.world[fore]),rest:rot(g.world[hand])};
}
type Arm=ReturnType<typeof arm>;
export function target(arm:Arm,world:Matrix4[],turn:Quaternion,point:Vector3,pole:Vector3) {
  const start=pos(world[arm.upper]);
  const wrist=point.clone().sub(arm.offset.clone().applyQuaternion(turn));
  return {arm,start,wrist,pole,aim:turn.clone().multiply(arm.rest),base:rot(world[arm.parent])};
}
type Target=ReturnType<typeof target>;

//#GPT: project the shared weapon origin into the intersection of both
// reach spheres instead of stretching bones or letting one grip slide.
export function constrain(pair:Target[]) {
  const delta=V();
  for(let k=0;k<16;k++) for(const {arm,start,wrist} of pair) {
    const d=wrist.clone().add(delta).sub(start),len=d.length();
    const bound=Math.min(.982*arm.length,Math.max(Math.abs(arm.l-arm.r)+.012,.27*arm.length,len));
    if(len>1e-6) delta.addScaledVector(d,bound/len-1);
  }
  for(const t of pair)t.wrist.add(delta);
}

//#GPT: solve the elbow on the swivel circle. Split axial twist between
// the upper arm and forearm so the wrist can follow the prop orientation.
export function solve(t:Target,write:(id:number,q:Quaternion)=>void) {
  const {arm:a,wrist,start,pole,aim,base}=t;
  const x=wrist.clone().sub(start),d=x.length();
  if(d>=a.length || d<=Math.abs(a.l-a.r)) throw Error('reach');
  x.normalize();
  const h=(a.l*a.l-a.r*a.r+d*d)/(2*d);
  const bend=pole.clone().addScaledVector(x,-pole.dot(x)).normalize();
  const elbow=x.clone().multiplyScalar(h).addScaledVector(bend,Math.sqrt(Math.max(0,a.l*a.l-h*h)));
  const u=elbow.clone().normalize(),v=x.multiplyScalar(d).sub(elbow).normalize();
  const first=new Quaternion().setFromUnitVectors(a.u,u);
  const second=first.clone().premultiply(new Quaternion().setFromUnitVectors(a.v.clone().applyQuaternion(first),v));
  const rel=aim.clone().multiply(a.rest.clone().invert()).multiply(second.clone().invert());
  const twist=2*Math.atan2(V(rel.x,rel.y,rel.z).dot(v),rel.w);
  const angle=Math.atan2(Math.sin(twist),Math.cos(twist));
  const shoulder=first.premultiply(new Quaternion().setFromAxisAngle(u,angle*.32)).multiply(a.base);
  const fore=second.premultiply(new Quaternion().setFromAxisAngle(v,angle*.84)).multiply(a.joint);
  write(a.upper,base.clone().invert().multiply(shoulder));
  write(a.fore,shoulder.clone().invert().multiply(fore));
  write(a.hand,fore.clone().invert().multiply(aim));
}
