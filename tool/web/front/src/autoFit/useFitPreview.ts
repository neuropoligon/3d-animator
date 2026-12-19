import {useEffect,useRef,type RefObject} from 'react';
import {AnimationMixer,Box3,Matrix4,Mesh,SkinnedMesh,Vector3,type Object3D} from 'three';
import type {GLTF} from 'three/examples/jsm/loaders/GLTFLoader.js';
import type {Fit} from './convert';

export type Preview={fit:Fit; value:number; clip:number; paused:boolean; seek:number; time:(v:number)=>void};
type Scene={fitScene?:GLTF;animateRig?:()=>void;box:Box3};

//#GPT: sample the source clip first. The same offsets are used by bake().
// Restore sampled translations before the next tick to avoid additive drift.
export function useFitPreview(ctx:RefObject<Scene>,loaded:unknown,state?:Preview) {
  const ref=useRef(state);
  ref.current=state;
  const fit=state?.fit,id=state?.clip;
  useEffect(()=>{
    const viewer=ctx.current, gltf=viewer?.fitScene;
    if(!viewer || !gltf || !loaded || !fit || id===undefined) return;
    const mixer=new AnimationMixer(gltf.scene);
    const clip=gltf.animations[id];
    const action=clip?mixer.clipAction(clip).play():undefined;
    const byId=new Map(fit.shifts.map(s=>[s.node,s]));
    const targets:{array:number[]; index:number}[]=[];
    const joints:{obj:Object3D; rest:Vector3; delta:Vector3}[]=[];
    const matrices=new Map<Matrix4,{bind:Matrix4;d:Vector3}>();
    const association=(node:Object3D)=>gltf.parser.associations.get(node)?.nodes;
    gltf.scene.traverse(obj=>{
      const shift=byId.get(association(obj)??-1);
      if(shift) joints.push({obj,rest:obj.position.clone(),delta:new Vector3().fromArray(shift.local)});
      if(!(obj instanceof Mesh)) return;
      const slot=obj.morphTargetDictionary?.[fit.key];
      if(slot!==undefined && obj.morphTargetInfluences)
        targets.push({array:obj.morphTargetInfluences,index:slot});
      if(obj instanceof SkinnedMesh) {
        obj.frustumCulled=false;
        obj.skeleton.bones.forEach((bone,i)=>{
          const s=byId.get(association(bone)??-1);
          const inv=obj.skeleton.boneInverses[i];
          if(s) matrices.set(inv,{bind:inv.clone(),d:new Vector3().fromArray(s.bone)});
        });
      }
    });
    let last=performance.now(),report=last,previous=-1;
    const v=new Vector3(),translate=new Matrix4();
    viewer.animateRig=()=>{
      const next=ref.current;
      if(!next || next.fit!==fit) return;
      const now=performance.now();
      for(const j of joints) j.obj.position.copy(j.rest);
      if(clip && action) {
        if(next.paused) {action.time=next.seek*Math.max(0,clip.duration-1e-6);mixer.update(0);}
        else {
          mixer.update(Math.min(.08,(now-last)/1000));
          if(now-report>90) {next.time(action.time/clip.duration);report=now;}
        }
      }
      last=now;
      const t=next.value;
      for(const j of joints) {
        j.rest.copy(j.obj.position);
        j.obj.position.addScaledVector(j.delta,t);
      }
      for(const x of targets) x.array[x.index]=t;
      if(t!==previous) {
        matrices.forEach(({bind,d},inv)=>inv.copy(bind).premultiply(translate.makeTranslation(v.copy(d).multiplyScalar(-t))));
        previous=t;
      }
    };
    return ()=>{
      delete viewer.animateRig;
      for(const j of joints) j.obj.position.copy(j.rest);
      matrices.forEach(({bind},inv)=>inv.copy(bind));
      mixer.stopAllAction();
      mixer.uncacheRoot(gltf.scene);
    };
  },[ctx,loaded,fit,id]);
}
