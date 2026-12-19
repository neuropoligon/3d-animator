import {MathUtils,Vector3} from 'three';
import {clamp,smooth,type Anatomy} from './anatomy';

const {lerp}=MathUtils;
type Ring=ReturnType<Anatomy['torso']>;

//#GPT: blend an elliptical envelope with sampled surface detail. Reject the
// unbounded radii that occur when a ray grazes a joint or an interior surface.
function size(from:Ring,to:Ring,x:number,z:number,detail:number) {
  const wx=clamp(to.w/from.w,.54,1.9),wz=clamp(to.d/from.d,.54,1.9);
  const old=from.radius(x,z),next=to.radius(x*wx,z*wz);
  const estimate=Math.hypot(x*wx,z*wz)/Math.max(1e-6,Math.hypot(x,z));
  const ratio=clamp(next/Math.max(.006,old*estimate),.74,1.29);
  return [wx*lerp(1,ratio,detail),wz*lerp(1,ratio,detail)];
}

function travel(p:Vector3,start:Vector3,end:Vector3) {
  const axis=end.clone().sub(start);
  return clamp(axis.dot(p.clone().sub(start))/Math.max(.000001,axis.lengthSq()));
}

//#GPT: use both rigs. Preserve the source bone directions in the arms and
// borrow segment lengths from the reference, so A and T poses can be mixed.
export function field(a:Anatomy,b:Anatomy) {
  const r=a.frame,s=b.frame;
  const extend=(base:Vector3,tip:Vector3,length:number)=>{
    const dir=tip.clone().sub(base);
    return dir.multiplyScalar(clamp(length/dir.length(),.46,2.4)-1);
  };
  // Aligned rest poses can use the actual target vectors. When switching
  // between A and T poses, use only lengths to preserve the rest orientation.
  const align=1-smooth(Math.abs(a.armAngle-b.armAngle),.08,.35);
  const humerus=extend(r.arm,r.elbow,s.arm.distanceTo(s.elbow))
    .lerp(s.elbow.clone().sub(s.arm).sub(r.elbow).add(r.arm),align);
  const forearm=extend(r.elbow,r.hand,s.elbow.distanceTo(s.hand))
    .lerp(s.hand.clone().sub(s.elbow).sub(r.hand).add(r.elbow),align);
  const socket=s.arm.clone().sub(r.arm);
  // Fit the remainder of the span past the wrist, including finger joints.
  const palm=align*(clamp((b.half-s.hand.x)/Math.max(.02,a.half-r.hand.x),.78,1.22)-1);
  const waist=b.torso(b.pit-.058).w/a.torso(a.pit-.058).w;
  const neck=a.torso(a.top);
  const headA=a.torso(.978),headB=b.torso(.978);
  // Anchor the skull to the crown. Match the available neck space as the
  // shoulder line rises, retaining the proportions of the source face.
  const cranial=clamp((1-s.head.y)/Math.max(.06,1-r.head.y),.70,1.32);
  const skull=clamp(lerp((headB.w+headB.d)/(headA.w+headA.d),cranial,.64),.74,1.23);
  const headZ=clamp(headB.b-headA.b,-.045,.045);
  function map(p:Vector3,joint=false) {
    const {x,y,z}=a.local(p);
    const u=Math.abs(x),sign=Math.sign(x);
    const shin=clamp((y-r.foot.y)/(r.knee.y-r.foot.y));
    const thigh=clamp((y-r.knee.y)/(r.hip.y-r.knee.y));
    const spine=clamp((y-r.hip.y)/(a.top-r.hip.y));
    const leg=r.foot.clone().lerp(r.knee,shin).lerp(r.hip,thigh);
    const goal=s.foot.clone().lerp(s.knee,shin).lerp(s.hip,thigh);
    // Keep soles planted. A short foot on a long-legged model should not
    // pull the ground plane upwards when the ankle heights differ.
    goal.y+= (r.foot.y-s.foot.y)*(1-shin);
    const offset=goal.sub(leg);
    const dy=lerp(offset.y,socket.y,spine)*(1-smooth(y,a.top,.97));
    const h=y+dy;
    const jaw=Math.min(r.head.y-.013,r.arm.y+.051);
    const headLift=(1-y)*(1-cranial);
    const face=smooth(y,jaw-.05,jaw)*smooth(z-neck.b,-.023,.024)*(1-smooth(u,.056,.09));
    const arm=smooth(u,r.arm.x*.57,a.shoulder+.04)*smooth(y,a.join-.20,a.join+.01)*
      smooth(y,a.pit-.135-Math.max(0,u-a.shoulder)*2,a.pit-.015-Math.max(0,u-a.shoulder)*2)*
      (1-smooth(y,.87,.92)*(1-smooth(u,a.shoulder,a.shoulder+.08)));
    let dx=0,dz=0,lift=dy;
    if(arm<1 && y<a.join+.067) {
      const row=a.leg(y),to=b.leg(h);
      const blend=(1-smooth(y,a.join-.048,a.join+.066))*smooth(u,0,.043);
      const weight=smooth(y,r.foot.y+.005,r.foot.y+.081)*(1-smooth(y,a.join-.056,a.join+.01));
      const [rx,rz]=joint?[1,1]:size(row,to,u-row.a,z-row.b,.74);
      const centre=joint?0:weight*.66;
      dx=blend*(lerp(offset.x,to.a-row.a,centre)+(u-row.a)*(rx-1)*weight);
      dz=blend*(lerp(offset.z,to.b-row.b,centre)+(z-row.b)*(rz-1)*weight);
    }
    if(arm<1 && y>a.join-.055 && y<.894) {
      const row=a.torso(y),to=b.torso(h);
      const blend=smooth(y,a.join-.055,a.join+.043)*(1-smooth(y,.81,.888));
      const [rx,rz]=joint?[1,1]:size(row,to,u,z-row.b,.88);
      const edge=smooth(y,a.pit-.087,a.pit-.019)*smooth(u,.028,a.shoulder*.78);
      const border=lerp(u*(clamp(waist,.62,1.52)-1),socket.x,smooth(y,a.pit-.096,a.top));
      dx+=blend*lerp(u*(rx-1),border,edge);
      dz+=blend*(clamp(to.b-row.b,-.048,.048)+(z-row.b)*(rz-1));
    }
    if(y>.80) {
      const fade=smooth(y,.80,.885);
      dx+=fade*u*(skull-1);
      dz+=fade*(headZ+(z-headA.b)*(skull-1));
    }
    if(arm>0) {
      const side=new Vector3(u,y,z);
      const t=travel(side,r.arm,r.elbow),f=travel(side,r.elbow,r.hand);
      const ref=lerp(lerp(s.arm.x,s.elbow.x,t),s.hand.x,f);
      const row=a.arm(Math.max(a.shoulder+.01,u)/a.half);
      const to=b.arm(Math.max(b.shoulder+.01,ref)/b.half);
      const gain=smooth(t,.06,.47)*(1-smooth(f,.69,1));
      const [ry,rz]=joint?[1,1]:size(row,to,y-row.a,z-row.b,.56);
      const shift=socket.clone().addScaledVector(humerus,t).addScaledVector(forearm,f);
      const cross=clamp(Math.cos(b.armAngle)/Math.cos(a.armAngle),.72,1.35);
      const alpha=joint && u>=r.arm.x-.001 && y>=a.join-.14?1:arm;
      dx=lerp(dx,shift.x+Math.max(0,u-r.hand.x)*palm,alpha);
      lift=lerp(lift,shift.y+(y-row.a)*(joint?0:clamp(ry*cross,.58,1.85)-1)*gain,alpha);
      dz=lerp(dz,shift.z+(z-row.b)*(rz-1)*gain,alpha);
    }
    if(face) {
      dx=lerp(dx,u*(skull-1),face);
      dz=lerp(dz,headZ+(z-headA.b)*(skull-1),face);
      lift=lerp(lift,headLift,face);
    }
    // Cap the shoulder field at the skull, including pointed ears.
    const head=smooth(y,jaw-.03,jaw+.019)*(1-smooth(u,.073,.131));
    dx=lerp(dx,u*(skull-1),head);
    dz=lerp(dz,headZ+(z-headA.b)*(skull-1),head);
    lift=lerp(lift,headLift,head);
    if(!joint && align>0 && y>r.arm.y-.045 && u>.045 && u<r.elbow.x) {
      const top=a.crown(u);
      const shell=clamp((y-top+.106)/.103)*(1-smooth(y,top+.004,top+.034));
      const outer=smooth(u,.045,Math.max(.078,r.arm.x*.84))*(1-smooth(u,r.arm.x+.022,r.elbow.x));
      const adjust=clamp(b.crown(u+dx)-top-lift,-.043,.043);
      lift+=shell*outer*align*adjust*.88;
    }
    return a.world(p.set(x+sign*dx,y+lift,z+dz));
  }
  return map;
}
