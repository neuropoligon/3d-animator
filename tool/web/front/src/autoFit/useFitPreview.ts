import {useEffect,useRef,type RefObject} from 'react';
import {AnimationMixer,Box3,Matrix4,Mesh,SkinnedMesh,Vector3,type Object3D} from 'three';
import type {GLTF} from 'three/examples/jsm/loaders/GLTFLoader.js';
import type {Held} from './useWeapon';
import {previewGrip} from './gripPreview';
import {Glb} from './glb';
import {expressionDriver} from './expressionFit';
import {footRig} from './groundIK';
import type {Fit} from './convert';

export type Preview={fit:Fit; equipped?:boolean; held?:Held; value:number; clip:number; paused:boolean; seek:number; time:(v:number)=>void};
type Scene={fitScene?:GLTF;animateRig?:()=>void;box:Box3};

//#GPT: solve after the mixer at the current slider value, just like bake().
// Restore sampled translations before the next tick to avoid additive drift.
export function useFitPreview(ctx:RefObject<Scene>,loaded:unknown,state?:Preview) {
  const ref=useRef(state);
  ref.current=state;
  const fit=state?.fit,id=state?.clip,held=state?.held,equipped=state?.equipped;
  useEffect(()=>{
    const viewer=ctx.current, gltf=viewer?.fitScene;
    if(!viewer || !gltf || !loaded || !fit || id===undefined) return;
    const mixer=new AnimationMixer(gltf.scene);
    const clip=gltf.animations[id];
    const source=clip && !equipped && fit.demo?new Glb(fit.model):undefined;
    const ground=source && source.doc.animations[id]?.extras?.sf3dDemo ?
      footRig(source,fit.shifts)?.(source.doc.animations[id]):undefined;
    const legs=new Map<number,Object3D>();
    const action=clip?mixer.clipAction(clip).play():undefined;
    const byId=new Map((equipped?[]:fit.shifts).map(s=>[s.node,s]));
    const expressions=expressionDriver(equipped?undefined:fit.expressions);
    const targets:{array:number[]; index:number}[]=[];
    const joints:{obj:Object3D; rest:Vector3; delta:Vector3}[]=[];
    const matrices=new Map<Matrix4,{bind:Matrix4;d:Vector3}>();
    const association=(node:Object3D)=>gltf.parser.associations.get(node)?.nodes;
    gltf.scene.traverse(obj=>{
      const node=association(obj)??-1;
      if(ground && (ground.hip===node || ground.ids.includes(node))) legs.set(node,obj);
      const shift=byId.get(node);
      if(shift) joints.push({obj,rest:obj.position.clone(),delta:new Vector3().fromArray(shift.local)});
      if(!(obj instanceof Mesh)) return;
      const slot=equipped?undefined:obj.morphTargetDictionary?.[fit.key];
      if(slot!==undefined && obj.morphTargetInfluences)
        targets.push({array:obj.morphTargetInfluences,index:slot});
      if(obj.morphTargetDictionary&&obj.morphTargetInfluences)
        expressions.bind(gltf.parser.associations.get(obj)?.meshes,obj.morphTargetDictionary,obj.morphTargetInfluences);
      if(obj instanceof SkinnedMesh) {
        obj.frustumCulled=false;
        obj.skeleton.bones.forEach((bone,i)=>{
          const s=byId.get(association(bone)??-1);
          const inv=obj.skeleton.boneInverses[i];
          if(s) matrices.set(inv,{bind:inv.clone(),d:new Vector3().fromArray(s.bone)});
        });
      }
    });
    const grip=held?previewGrip(gltf,held,clip?.name??''):undefined;
    let last=performance.now(),report=last,previous=-1;
    const v=new Vector3(),translate=new Matrix4();
    viewer.animateRig=()=>{
      const next=ref.current;
      if(!next || next.fit!==fit) return;
      const now=performance.now();
      expressions.restore();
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
      if(ground && action && legs.size===ground.ids.length+1) {
        ground.sample(action.time,t);
        legs.get(ground.hip)!.position.copy(ground.root);
        for(const node of ground.ids) legs.get(node)!.quaternion.copy(ground.q[node]);
      }
      grip?.apply(action?.time??0);
      expressions.apply(t);
      for(const x of targets) x.array[x.index]=t;
      if(t!==previous) {
        matrices.forEach(({bind,d},inv)=>inv.copy(bind).premultiply(translate.makeTranslation(v.copy(d).multiplyScalar(-t))));
        previous=t;
      }
    };
    return ()=>{
      expressions.restore();
      grip?.cleanup();
      delete viewer.animateRig;
      for(const j of joints) j.obj.position.copy(j.rest);
      matrices.forEach(({bind},inv)=>inv.copy(bind));
      mixer.stopAllAction();
      mixer.uncacheRoot(gltf.scene);
    };
  },[ctx,loaded,fit,id,held,equipped]);
}
