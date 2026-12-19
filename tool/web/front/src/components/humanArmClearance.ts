import { MathUtils, Quaternion, SkinnedMesh, Vector3, type Object3D } from 'three';

import { defaults, limits, type Proportions } from './humanProportions';

// Outward offset in metres and upper arm swing in degrees for the HM08 male.
const profiles: Record<string,[number,number]> = {
  regular:[.003,4], lean:[0,0], athletic:[.008,6], muscle:[.015,7],
  full:[.028,11], strong:[.024,10], wiry:[.002,3],
};

export type Joint = {position:Vector3; quaternion:Quaternion};
export const chain = ['clavicle','shoulder01','upperarm01','upperarm02','lowerarm01','lowerarm02','wrist'];

//#GPT: evaluate only the two moving hinges, in the chest's rest axes, after animation blending.
export function bindArm(joints:Joint[], sign:number) {
  const [collar,shoulder,arm,twist,elbow,forearm,hand] = joints;
  const position=arm.position.clone(), upper=arm.quaternion.clone(), lower=elbow.quaternion.clone();
  const chest=new Quaternion().setFromAxisAngle(new Vector3(1,0,0),Math.atan2(.28226227,.95933729));
  const frame=new Quaternion(), distal=new Quaternion(), axis=new Vector3(), turn=new Quaternion();
  const reach=new Vector3(), wrist=new Vector3();
  return {
    restore() {
      arm.position.copy(position);
      arm.quaternion.copy(upper);
      elbow.quaternion.copy(lower);
    },
    apply(shift:number, spread:number, scale=1) {
      position.copy(arm.position);
      upper.copy(arm.quaternion);
      lower.copy(elbow.quaternion);
      frame.copy(chest).multiply(collar.quaternion).multiply(shoulder.quaternion);
      distal.copy(frame).multiply(upper).multiply(twist.quaternion);
      reach.copy(elbow.position).applyQuaternion(twist.quaternion).add(twist.position)
        .normalize().applyQuaternion(upper).applyQuaternion(frame);
      wrist.copy(hand.position).applyQuaternion(forearm.quaternion).add(forearm.position)
        .normalize().applyQuaternion(lower).applyQuaternion(distal);
      const near=MathUtils.smoothstep(-reach.y,.05,.79)*(1-.8*MathUtils.smoothstep(sign*reach.x,.42,.8));
      // A folded elbow sweeps the thumb past the raised knee between running keyframes.
      const flex=1-MathUtils.smoothstep(reach.dot(wrist),.58,.98);
      const extra=5*flex*(1-MathUtils.smoothstep(shift,.014,.028));
      const angle=MathUtils.degToRad(sign*(spread+extra)*near);
      frame.invert();
      arm.position.add(axis.set(sign*shift*near*scale,0,0).applyQuaternion(frame));
      arm.quaternion.premultiply(turn.setFromAxisAngle(axis.set(0,0,1).applyQuaternion(frame),angle));
      const bend=-.84*angle*MathUtils.smoothstep(-wrist.y,.46,.94);
      elbow.quaternion.premultiply(turn.setFromAxisAngle(axis.set(0,0,1).applyQuaternion(distal.invert()),bend));
    },
  };
}

//#GPT: use the same weights and arm solver for the live viewer and the downloaded clips.
export function fitProfile(weight:(key:string)=>number,p?:Proportions) {
  let shift=0, angle=0, sum=0;
  for(const key in profiles) {
    const w=weight(key);
    shift+=profiles[key][0]*w;
    angle+=profiles[key][1]*w;
    sum+=w;
  }
  if(p) {
    //#GPT: short arms lose lateral reach while the torso retains most of its width.
    const short=Math.max(0,defaults.height-p.height)/limits.height;
    const bulk=weight('full')+weight('strong');
    shift+=short*(.006+.012*bulk);
    angle+=short*2.8;
    // At narrow shoulders reserve space for the rib cage, wider hips and swinging hands.
    const extra=Math.max(0, .00155*Math.max(p.chest,p.pelvis)-.00188*p.shoulders);
    shift+=extra*.58;
    angle+=extra*132+.065*Math.max(0,p.hands)+.075*Math.max(0,-p.arms);
  }
  return [shift+profiles.regular[0]*(1-sum),angle+profiles.regular[1]*(1-sum)] as const;
}

//#GPT: Three removes dots from glTF bone names. Bind only to this human's full morph set.
export function humanArmClearance(root:Object3D) {
  let body:SkinnedMesh | undefined;
  root.traverse(obj=>{
    if(obj instanceof SkinnedMesh && obj.morphTargetDictionary?.strong!==undefined) body=obj;
  });
  const targets=body?.morphTargetDictionary, weights=body?.morphTargetInfluences;
  if(!targets || !weights || !Object.keys(profiles).every(k=>k in targets)) return;
  const arms:ReturnType<typeof bindArm>[]=[];
  for(const side of ['L','R']) {
    const joints=chain.map(name=>root.getObjectByName(name+side));
    if(!joints.every((j,i)=>j && (!i || j.parent===joints[i-1]))) return;
    arms.push(bindArm(joints as Object3D[],side==='L'?1:-1));
  }
  return {
    restore() { for(const arm of arms) arm.restore(); },
    apply(p?:Proportions) {
      const [shift,spread]=fitProfile(k=>weights[targets[k]],p);
      for(const arm of arms) arm.apply(shift,spread);
    },
  };
}
