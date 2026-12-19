import { bindHeight, previewChitin, previewLids } from './chitinSkin';
import { giantRelief, chitinRelief } from './giantRelief';
import { giantRelax } from './giantRelax';
import * as T from 'three';
import { useLayoutEffect } from 'react';
import { fantasyField } from './fantasyProportions';
import type { Proportions } from './humanProportions';
import { neutral, warp, type Face } from '../screens/faceShape';
import type { Kit } from '../screens/insertKit';
import type { Arch } from '../screens/liveTeeth';

type State = { face: Face; kit?: Kit };
interface Rest {
  pos: Float32Array; normals: Float32Array; ids: number[];
  face?: Face; active?: string; size?: Proportions;
}
const cache = new WeakMap<T.BufferGeometry,Rest>();

//#GPT: animation clips may switch after the bind mesh has already been resized.
export function restPoints(geo:T.BufferGeometry) {
  return cache.get(geo)?.pos ?? geo.attributes.position.array;
}

//#GPT: compose the plated skin independently of physique and face targets.
export function reshape(mesh: T.Mesh, face: Face, size?:Proportions) {
  const tooth=mesh.name.startsWith('Teeth_');
  const geo=mesh.geometry, pos=geo.attributes.position, nor=geo.attributes.normal;
  if (!pos || !nor) return;
  let rest=cache.get(geo);
  if (!rest) {
    const ids:number[]=[];
    for(let i=0;i<pos.count;i++) if(pos.getY(i)>.79) ids.push(i*3);
    rest={ids,pos:new Float32Array(pos.array),normals:new Float32Array(nor.array)};
    cache.set(geo,rest);
  }
  const weights=mesh.morphTargetInfluences ?? [];
  const active=weights.map((w,i)=>w ? i : -1).filter(i=>i>=0 && geo.morphAttributes.position?.[i]);
  const key=active.map(i=>i+':'+weights[i]).join('|');
  const changed=rest.face!==face || rest.size!==size;
  if(!changed && rest.active===key) return;
  rest.face=face; rest.active=key; rest.size=size;
  const chitin=size?.species==='goblin' ? (size.chitin??0)*.01 : 0;
  const plates=chitinRelief(rest.pos.length);
  if(plates) previewChitin(mesh,chitin);
  else previewLids(mesh,chitin);
  const shape=size && fantasyField(size);
  const resize=shape && !shape.neutral;
  const sculpt=Object.values(face).some(Boolean);
  if(!resize && !sculpt) {
    if(changed) {
      pos.array.set(rest.pos); nor.array.set(rest.normals);
      pos.needsUpdate=nor.needsUpdate=true;
    }
    return;
  }
  const muscle=mesh.morphTargetDictionary?.muscle;
  const amount=size?.species==='goblin' && muscle!==undefined ? (size.giant??0)*.01*weights[muscle] : 0;
  const relax=amount && muscle!==undefined && geo.index ?
    giantRelax(rest.pos,geo.morphAttributes.position[muscle].array,geo.index.array) : null;
  const relief=relax && giantRelief(rest.pos.length);
  const muscleNormal=muscle!==undefined ? geo.morphAttributes.normal?.[muscle]?.array : undefined;
  const p=new T.Vector3(), q=new T.Vector3(), out=new T.Vector3(), delta=new T.Vector3();
  const axis=[new T.Vector3(),new T.Vector3(),new T.Vector3()];
  const normal=new T.Vector3(), tmp=new T.Vector3();
  const transform=(v:T.Vector3)=>{
    if(sculpt && v.y>.79) warp(v,face,tooth);
    return resize ? shape.move(v) : v;
  };
  if(changed && !resize) { pos.array.set(rest.pos); nor.array.set(rest.normals); }
  const count=resize ? pos.count : rest.ids.length;
  for(let n=0;n<count;n++) {
    const j=resize ? n*3 : rest.ids[n];
    p.fromArray(rest.pos,j);
    transform(q.copy(p));
    if(changed || size?.giant) {
      if(q.equals(p)) normal.fromArray(rest.normals,j);
      else {
        for(let k=0;k<3;k++) {
          const d=axis[k].copy(p);
          d.setComponent(k,d.getComponent(k)+.000001);
          transform(d).sub(q);
        }
        normal.set(0,0,0);
        for(let k=0;k<3;k++)
          normal.addScaledVector(tmp.crossVectors(axis[(k+1)%3],axis[(k+2)%3]),rest.normals[j+k]);
        normal.normalize();
      }
      if(relief && relief.weights[j]) {
        // The GPU adds the regular muscle normal after this base attribute.
        tmp.copy(normal);
        if(muscleNormal) tmp.add(delta.fromArray(muscleNormal,j));
        normal.addScaledVector(tmp,-amount*relief.weights[j])
          .addScaledVector(tmp.fromArray(relief.normals,j),amount);
      }
      if(plates && chitin) normal.addScaledVector(tmp.fromArray(plates.normals,j),chitin);
      normal.toArray(nor.array,j);
    }
    out.copy(q);
    for(const i of active) {
      delta.fromArray(geo.morphAttributes.position[i].array,j);
      if(!delta.lengthSq()) continue;
      // W(p+d)-W(p)-d corrects the expression in the new proportions without rebuilding its texture.
      out.addScaledVector(transform(tmp.copy(p).add(delta)).sub(q).sub(delta),weights[i]);
    }
    if(relax) out.addScaledVector(tmp.fromArray(relax,j),amount);
    if(plates && chitin) out.addScaledVector(tmp.fromArray(plates.positions,j),chitin*bindHeight);
    out.toArray(pos.array,j);
  }
  pos.needsUpdate=true;
  if(changed || size?.giant) nor.needsUpdate=true;
}

//#GPT: build only the edited arch. Preserve its bone indices, jaw motion and original mesh for reset.
function archGeometry(original:T.BufferGeometry, arch:Arch) {
  const geo=new T.BufferGeometry();
  const count=arch.pos.length/3, joints=new Uint8Array(count*4), weights=new Float32Array(count*4);
  const ji=original.attributes.skinIndex.array.slice(0,4), wt=original.attributes.skinWeight.array.slice(0,4);
  for(let i=0;i<count;i++) { joints.set(ji,i*4); weights.set(wt,i*4); }
  geo.setIndex(new T.BufferAttribute(arch.indices,1));
  geo.setAttribute('position',new T.BufferAttribute(arch.pos.slice(),3));
  geo.setAttribute('normal',new T.BufferAttribute(arch.normals.slice(),3));
  geo.setAttribute('uv',new T.BufferAttribute(arch.uv,2));
  geo.setAttribute('skinIndex',new T.BufferAttribute(joints,4));
  geo.setAttribute('skinWeight',new T.BufferAttribute(weights,4));
  geo.morphTargetsRelative=true;
  geo.morphAttributes.position=[new T.BufferAttribute(arch.delta,3)];
  geo.morphAttributes.normal=[new T.BufferAttribute(arch.dn,3)];
  return geo;
}

const originals=new WeakMap<T.Mesh,{geo:T.BufferGeometry; arch?:Arch|null}>();
const maps=new WeakMap<T.Material,{base:T.Texture; live?:T.CanvasTexture}>();
function applyKit(mesh:T.Mesh, kit?:Kit) {
  const tooth=mesh.name.startsWith('Teeth_');
  if(!tooth && !/^Eye_[LR]$/.test(mesh.name)) return;
  const arch=kit?.teeth?.[mesh.name];
  if(tooth) {
    let entry=originals.get(mesh);
    if(!entry) { entry={geo:mesh.geometry}; originals.set(mesh,entry); }
    if(entry.arch!==arch) {
      if(mesh.geometry!==entry.geo) mesh.geometry.dispose();
      mesh.geometry=arch ? archGeometry(entry.geo,arch) : entry.geo;
      mesh.visible=arch!==null;
      entry.arch=arch;
    }
  }
  const canvas=tooth ? arch?.map : kit?.eyes;
  const mat=(mesh.userData.lit ?? mesh.material) as T.MeshStandardMaterial;
  let entry=maps.get(mat);
  if(!entry && mat.map) { entry={base:mat.map}; maps.set(mat,entry); }
  if(!entry) return;
  if(canvas) {
    if(!entry.live) {
      entry.live=new T.CanvasTexture(canvas);
      entry.live.flipY=false;
      entry.live.colorSpace=T.SRGBColorSpace;
      entry.live.wrapS=entry.base.wrapS;
    } else if(entry.live.image!==canvas) {
      entry.live.image=canvas;
      entry.live.needsUpdate=true;
    }
    mat.map=entry.live;
  } else {
    mat.map=entry.base;
    entry.live?.dispose();
    entry.live=undefined;
  }
  if(mesh.userData.flat) mesh.userData.flat.map=mat.map;
}

export type PortraitState = State;

//#GPT: coalesce rapid slider events into a single scene update per animation frame.
export function usePortrait(ctx: {current:any}, loaded: unknown, state?:State, morphs?:Record<string,number>, gaze?:number, size?:Proportions) {
  useLayoutEffect(()=>{
    if(!loaded || !morphs) return;
    const viewer=ctx.current;
    if (!viewer) return;
    viewer.updatePortrait=()=>{
      ctx.current?.root.traverse((obj:T.Object3D)=>{
        if(obj instanceof T.Bone && /(Left|Right)Eye$/.test(obj.name)) {
          const rest=obj.userData.restGaze ??= obj.quaternion.clone();
          obj.quaternion.copy(rest);
          obj.rotateZ((gaze ?? 0)*.31);
          // Keep the new centre stationary when the eye spacing and gaze are changed together.
          const origin=obj.userData.restPosition ??= obj.position.clone();
          const dx=(obj.name.endsWith('LeftEye') ? -1 : 1)*((state?.face.spacing ?? 0)*.000024+(state?.face.ogre ?? 0)*.000028);
          const shift = new T.Vector3(dx,0,0);
          const gazeShift:T.Vector3=obj.userData.gazeShift ??= new T.Vector3();
          gazeShift.copy(shift).sub(shift.applyQuaternion(rest.clone().invert()).applyQuaternion(obj.quaternion));
          obj.position.copy(origin).add(gazeShift);
        }
        if(!(obj instanceof T.Mesh)) return;
        for(const [name,value] of Object.entries(morphs)) {
          const index=obj.morphTargetDictionary?.[name];
          if(index!==undefined && obj.morphTargetInfluences) obj.morphTargetInfluences[index]=value;
        }
        if(state) {
          applyKit(obj,state.kit);
        }
        if(state || size?.species) reshape(obj,state?.face ?? neutral,size?.species ? size : undefined);
      });
    };
    return ()=>{ viewer.updatePortrait=undefined; };
  },[ctx,loaded,state,morphs,gaze,size]);
}
