import type { Box3 } from 'three';
import type { Proportions } from './humanProportions';
import { liveProportions } from './liveProportions';
import { humanArmClearance } from './humanArmClearance';
import { useEffect, useRef, type RefObject } from 'react';
import { AnimationMixer, MathUtils, Quaternion, SkinnedMesh, Vector3, type AnimationClip, type Object3D } from 'three';

export interface MotionPreview {
  clip: AnimationClip;
  paused: boolean;
  seek: number;
  onTime: (t:number)=>void;
}
interface Context {
  root:Object3D;
  animateRig?:()=>void;
}

//#GPT: adapt both arms to the current orc build and pose in any preview clip.
function orcArmClearance(root:Object3D) {
  let body:SkinnedMesh | undefined;
  root.traverse(obj=>{
    if(obj instanceof SkinnedMesh && obj.morphTargetDictionary?.full!==undefined) body=obj;
  });
  const targets=body?.morphTargetDictionary;
  const weights=body?.morphTargetInfluences;
  if(!targets || !weights || targets.lean===undefined || targets.muscle===undefined) return;

  return bindFantasyArms(root,key=>weights[targets[key]] ?? 0);
}

//#GPT: one pose correction for both preview and exported animation keys.
export function bindFantasyArms(root:Object3D,weight:(key:string)=>number) {
  const zAxis=new Vector3(0,0,1);
  const direction=new Vector3();
  const turn=new Quaternion();
  const arms: Array<{
    arm:Object3D; elbow:Object3D; shoulder:Object3D; sign:number; shift:Vector3;
    position:Vector3; upper:Quaternion; lower:Quaternion;
  }>=[];
  for(const [side,sign] of [['Left',1],['Right',-1]] as const) {
    const arm=root.getObjectByName('mixamorig'+side+'Arm');
    const elbow=root.getObjectByName('mixamorig'+side+'ForeArm');
    if(!arm?.parent || !elbow || elbow.parent!==arm || arm.parent.name!=='mixamorig'+side+'Shoulder') return;
    // 5.5% of standing height outwards and 1.3% up, expressed in clavicle space.
    const shift=new Vector3(.24*sign,.97,-.055*sign).multiplyScalar(.055)
      .addScaledVector(new Vector3(.97*sign,-.24,.014*sign),.013);
    arms.push({arm,elbow,shoulder:arm.parent,sign,shift,position:arm.position.clone(),
      upper:arm.quaternion.clone(),lower:elbow.quaternion.clone()});
  }

  return {
    // Restore the sampled pose first. The mixer can skip unchanged tracks during pause or seek.
    restore() {
      for(const a of arms) {
        a.arm.position.copy(a.position);
        a.arm.quaternion.copy(a.upper);
        a.elbow.quaternion.copy(a.lower);
      }
    },
    apply(p?:Proportions) {
      const goblin=p?.species==='goblin';
      const full=weight('full'), muscle=weight('muscle')+weight('ref_muscular');
      const bulk=(full+.31*muscle)*(goblin ? .78 : 1);
      const base=(1-weight('lean'))*(goblin ? .8 : 1);
      const extra=p ? Math.max(0,Math.max(p.pelvis,p.chest)*.0013-p.shoulders*(goblin ? .00097 : .00156)) : 0;
      const short=p ? Math.max(0,-p.arms)*.09+Math.max(0,p.hands)*.05 : 0;
      // Wide chests and short arms need space even when a punch lifts the upper arm.
      const tucked=p ? Math.max(0,100-p.height)/35 : 0;
      const reserve=extra*.54*bulk+.008*tucked*full;
      for(const a of arms) {
        a.position.copy(a.arm.position);
        a.upper.copy(a.arm.quaternion);
        a.lower.copy(a.elbow.quaternion);
        // The arm swings in clavicle space. Measure elevation relative to the chest
        // so leaning into a sprint and twisting during a punch do not change the test.
        direction.set(0,1,0).applyQuaternion(a.upper);
        const forward=MathUtils.smoothstep(-direction.z,.12,.4);
        const alignment=direction.set(0,1,0).applyQuaternion(a.lower).y;
        const flex=1-MathUtils.smoothstep(alignment,.30,.82);
        direction.copy(a.elbow.position).normalize().applyQuaternion(a.upper).applyQuaternion(a.shoulder.quaternion);
        const down=-direction.y;
        const outward=-a.sign*direction.x;
        const wide=MathUtils.smoothstep(outward,.42,.88);
        const rear=MathUtils.smoothstep(direction.z,.05,.69);
        // Back off when the elbow is already out, unless the forearm folds across the ribs.
        const open=MathUtils.smoothstep(outward,.25,.63)*MathUtils.smoothstep(alignment,-.26,.18);
        const alongSide=MathUtils.smoothstep(down,-.20,.65)*(1-.38*wide)*(1-.44*open*flex);
        const reach=MathUtils.smoothstep(down,-.50,.32)*(1-MathUtils.smoothstep(outward,.68,.98));

        // Widen the shoulders for low arms. Release the forearm counter-rotation
        // as the elbow folds so a closed fist can pass beside the belly.
        const spread=alongSide*(short+extra*85+7*base+(19-14*forward)*bulk+flex*(7*base+(10-20*rear)*bulk));
        const bend=alongSide*(1-.65*flex)*(3*base+(31-15*forward)*bulk-2*full*muscle);
        a.arm.position.addScaledVector(a.shift,reach*(bulk+.17*muscle*(1-full)+extra/.055)
          +reserve/.055*MathUtils.smoothstep(down,-.65,.18));
        a.arm.quaternion.premultiply(turn.setFromAxisAngle(zAxis,MathUtils.degToRad(-a.sign*spread)));
        a.elbow.quaternion.premultiply(turn.setFromAxisAngle(zAxis,MathUtils.degToRad(a.sign*bend)));
      }
    },
  };
}

//#GPT: resize the sampled skeleton before arm correction, restoring the input pose before every mixer tick.
export function useMotionPreview(ctx:RefObject<Context>,loaded:unknown,preview?:MotionPreview|null,
  proportions?:Proportions,measure?:(box:Box3)=>void) {
  const size=useRef(proportions);
  size.current=proportions;
  const sized=!!proportions;
  const state = useRef(preview);
  state.current = preview;
  const clip = preview?.clip;
  useEffect(()=>{
    const viewer = ctx.current;
    if(!viewer || !loaded || (!clip && !sized)) return;
    const model = sized ? liveProportions(viewer.root,measure) : undefined;
    const mixer = new AnimationMixer(viewer.root);
    const action = clip && mixer.clipAction(clip).play();
    const clearance = humanArmClearance(viewer.root) ?? orcArmClearance(viewer.root);
    let last = performance.now(), reported = last;
    viewer.animateRig = ()=>{
      const current = state.current;
      if(current?.clip!==clip) return;
      if(!current || !clip || !action){
        model?.restore();
        if(size.current) model?.apply(size.current);
        return;
      }
      clearance?.restore();
      model?.restore();
      const now = performance.now();
      if(current.paused){
        action.time = Math.min(current.seek,clip.duration-1e-6);
        mixer.update(0);
      }else{
        mixer.update(Math.min(.1,(now-last)/1000));
        if(now-reported>80){
          current.onTime(action.time);
          reported=now;
        }
      }
      if(size.current) model?.apply(size.current,clip.name);
      clearance?.apply(size.current);
      last=now;
    };
    return ()=>{
      delete viewer.animateRig;
      if(clip) clearance?.restore();
      model?.restore();
      model?.dispose();
      mixer.stopAllAction();
      mixer.uncacheRoot(viewer.root);
    };
  },[ctx,loaded,clip,sized]);
}
