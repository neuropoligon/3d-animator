import {Matrix4,Quaternion} from 'three';
import type {Glb,Part} from './glb';
import {pos,rot,V} from './armIK';

const smooth=(v:number)=>v<=0?0:v>=1?1:v*v*(3-2*v);

//#GPT: keep the toe pad attached to the toe instead of leaving 15–25%
// of its motion on the ankle. Only redistribute the existing pair's sum.
export function toeWeights(g:Glb,p:Part,joints:number[],ids:Uint16Array,w:Float32Array) {
  let count=0;
  for(const side of ['Left','Right']) {
    const slot=(suffix:string)=>joints.findIndex(id=>g.doc.nodes[id].name?.endsWith(side+suffix));
    const a=slot('Foot'),b=slot('ToeBase');
    if(a<0 || b<0 || g.parent[joints[b]]!==joints[a]) continue;
    const ball=pos(g.world[joints[b]]),axis=ball.clone().sub(pos(g.world[joints[a]]));
    axis.y=0;
    const len=axis.length();
    if(!(len>1e-5)) continue;
    axis.normalize();
    const v=V();
    for(let i=0;i<w.length;i+=4) {
      let foot=-1,toe=-1;
      for(let j=i;j<i+4;j++) if(w[j]>0) {
        if(ids[j]===a) foot=j;
        if(ids[j]===b) toe=j;
      }
      if(foot<0 || toe<0) continue;
      const along=v.fromArray(p.points,i/4*3).sub(ball).dot(axis)/len;
      const total=w[foot]+w[toe];
      const blend=smooth((along+.5)/.35);
      // Spread the bend over the instep, keep the pad firm at ground level.
      const width=.46+.53*smooth(v.y/(len*.26));
      const share=smooth(.5+(along-.01)/width);
      w[toe]+=blend*(total*share-w[toe]);
      w[foot]=Math.max(0,total-w[toe]);
      if(blend) count++;
    }
  }
  return count;
}

//#GPT: use the pitch of the posed sole, not a local Euler component.
// The source toe track may already contain flexion. Add only its deficit,
// then release as the uncorrected toe leaves the floor.
export function rollToe(foot:number,toe:number,skin:Matrix4[],pose:Matrix4[],q:Quaternion[],height:number,run:boolean) {
  const size=pos(pose[foot]).distanceTo(pos(pose[toe]));
  if(!(size>1e-6) || height>=(run?.46:.14)*size) return;
  const forward=V(0,0,1).transformDirection(skin[toe]);
  const lateral=V(1,0,0).transformDirection(skin[toe]);
  const pitch=Math.atan2(-forward.y,V().crossVectors(lateral,V(0,1,0)).dot(forward));
  // Do not pull the toes down at heel strike. Only settle an already
  // raised toe pad when the ball itself is supporting the character.
  const planted=smooth((.16-pose[toe].elements[13]/size)/.11);
  if(pitch<=0 && !planted) return;
  // Fast toe-off crosses the floor in a few milliseconds. Release
  // progressively as the pad rises, retaining the airborne ankle path.
  const pressure=run?smooth((.46-height/size)/.88):smooth((.14-height/size)/.27);
  const relative=rot(skin[toe]).multiply(rot(skin[foot]).invert());
  const flex=-2*Math.atan2(V(relative.x,relative.y,relative.z).dot(lateral),relative.w);
  const used=Math.atan2(Math.sin(flex),Math.cos(flex));
  const angle=pitch<0?planted*Math.max(-.48,pitch):pressure*Math.min(pitch,Math.max(0,1.36-used));
  const axis=lateral.applyQuaternion(rot(pose[foot]).invert());
  q[toe].premultiply(new Quaternion().setFromAxisAngle(axis,-angle)).normalize();
}
