import { Box3, SkinnedMesh, type Object3D } from 'three';
import { fantasyField } from './fantasyProportions';
import { restPoints } from './livePortrait';
import { footSupport } from './footSupport';
import { proportionField, resizeSkeleton, reshapeSurface, surfaceNormals, type FieldMap, type Proportions } from './humanProportions';

//#GPT: resize the whole skin including the pilot's separate eyes and oral meshes.
export function liveProportions(root:Object3D, measure?:(box:Box3)=>void) {
  const meshes:SkinnedMesh[]=[];
  root.traverse(o=>{if(o instanceof SkinnedMesh) meshes.push(o);});
  const body=meshes.find(m=>m.geometry.attributes.position.count>10000);
  if(!body) return;
  const fantasy=body.morphTargetDictionary?.regular===undefined;
  const {bones,boneInverses}=body.skeleton;
  const rest=bones.map(b=>b.position.clone()), sampled=rest.map(p=>p.clone());
  const rotations=bones.map(b=>b.quaternion);
  const parents=bones.map(b=>bones.indexOf(b.parent as typeof b));
  const inverses=boneInverses.map(m=>m.clone());
  const surfaces=(fantasy ? [] : meshes).map(mesh=>{
    const {attributes,index}=mesh.geometry;
    const pos=attributes.position.array as Float32Array;
    const normal=attributes.normal.array as Float32Array;
    return {mesh,pos,normal,positions:pos.slice(),normals:normal.slice(),index:index!.array,
      originalNormals:surfaceNormals(pos,index!.array)};
  });
  const a=body.geometry.attributes;
  const support=footSupport({rest,inverses,parents},{
    positions:restPoints(body.geometry),joints:a.skinIndex.array,weights:a.skinWeight.array,
  },fantasy);
  const scale=root.scale.clone();
  let active=false, previous:Proportions|undefined, eyeScale=1;
  let depth:FieldMap['rootDepth'];
  let rig:ReturnType<typeof resizeSkeleton>;
  let lift:ReturnType<typeof support>;
  function geometry(p?:Proportions) {
    previous=p;
    const map=p && (p.species ? fantasyField(p) : proportionField(p));
    active=!!map && !map.neutral;
    if(map && active) {
      rig=resizeSkeleton(inverses,parents,map);
      lift=support(map,rig.local,rig.inverse);
      depth=map.rootDepth;
      if(fantasy) eyeScale=map.move(rest[0].clone().set(.02164,.9284,.0472)).x/.02164;
    }
    const box=new Box3();
    root.scale.copy(scale).multiplyScalar(map?.scale??1);
    // The pilot surface is composed with the face editor by usePortrait before this tick.
    if(fantasy) {
      for(const mesh of meshes) {
        mesh.frustumCulled=false;
        mesh.skeleton.boneInverses.forEach((inv,i)=>inv.copy(active?rig.inverse[i]:inverses[i]));
      }
      box.setFromArray(a.position.array);
    }
    for(const s of surfaces) {
      const {geometry:g,skeleton}=s.mesh;
      if(active && map) reshapeSurface(map,s.positions,s.normals,s.index,s.originalNormals,s.pos,s.normal);
      else {
        s.pos.set(s.positions);
        s.normal.set(s.normals);
      }
      g.attributes.position.needsUpdate=g.attributes.normal.needsUpdate=true;
      s.mesh.frustumCulled=false;
      skeleton.boneInverses.forEach((inv,i)=>inv.copy(active?rig.inverse[i]:inverses[i]));
      if(s.mesh===body) box.setFromArray(s.pos);
    }
    if(p && measure) {
      box.min.multiplyScalar(map!.scale);
      box.max.multiplyScalar(map!.scale);
      measure(box);
    }
  }
  return {
    restore() {
      if(active) bones.forEach((b,i)=>b.position.copy(sampled[i]));
    },
    apply(p:Proportions, clip?:string) {
      if(p!==previous) geometry(p);
      if(!active) return;
      bones.forEach((b,i)=>{
        sampled[i].copy(b.position);
        if(i!==0 || !clip) b.position.copy(rig.local[i]);
        if(b.userData.gazeShift) b.position.addScaledVector(b.userData.gazeShift,eyeScale);
      });
      if(clip) {
        bones[0].position.y+=lift(rotations);
        bones[0].position.z=depth(sampled[0].z,rest[0].z,clip);
      }
    },
    dispose() { if(active) geometry(); },
  };
}
