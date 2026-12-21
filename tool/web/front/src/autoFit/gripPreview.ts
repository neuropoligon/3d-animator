import {Group,Mesh,Quaternion,type Object3D,type Texture} from 'three';
import type {GLTF} from 'three/examples/jsm/loaders/GLTFLoader.js';
import type {Held} from './useWeapon';
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';

//#GPT: sample the same fitted finger keys as the GLB and apply after
// body motion. Socket and fingers revert to their own pose on cleanup.
export function previewGrip(gltf:GLTF,held:Held,motion:string) {
  const {handle,url}=held.asset;
  const socket=gltf.scene.getObjectByName('SF3D_Grip_'+handle.side);
  if(!socket?.userData.sf3dGrip) return;
  const handles=new Map([...held.tracks,...held.carry.filter(c=>c.motion===motion)].map(track=>[track.id,track]));
  const keys:{node:Object3D;body:boolean;rest:Quaternion;times:Float32Array;values:Float32Array}[]=[];
  gltf.scene.traverse(node=>{
    const track=handles.get(gltf.parser.associations.get(node)?.nodes??-1);
    if(track && track.times.length>1) keys.push({...track,node,body:'motion' in track,rest:node.quaternion.clone()});
  });
  const group=new Group(),q=new Quaternion();
  group.quaternion.fromArray(held.socket.extras.orientation);
  group.scale.setScalar(held.socket.extras.units);
  socket.add(group);
  let disposed=false;
  let asset:Object3D|undefined;
  function release(root:Object3D) {
    root.traverse(m=>{
      if(!(m instanceof Mesh)) return;
      m.geometry.dispose();
      for(const mat of [m.material].flat()) {
        for(const tex of Object.values(mat)) if((tex as Texture)?.isTexture) (tex as Texture).dispose();
        mat.dispose();
      }
    });
  }
  new GLTFLoader().load(url,model=>{
    if(disposed) {release(model.scene);return;}
    asset=model.scene;
    group.add(asset);
  },undefined,e=>console.warn('SF3D grip',e));
  return {
    apply(position:number) {
      group.position.fromArray(held.socket.translation).sub(socket.position);
      for(const {node,times,values,body} of keys) {
        const time=body||motion==='Grip'?position:.9;
        let k=0;
        while(k+2<times.length && time>times[k+1]) k++;
        const t=Math.max(0,Math.min(1,(time-times[k])/(times[k+1]-times[k])));
        node.quaternion.fromArray(values,k*4).slerp(q.fromArray(values,k*4+4),t);
      }
    },
    cleanup() {
      disposed=true;
      group.removeFromParent();
      for(const {node,rest} of keys) node.quaternion.copy(rest);
      if(asset) release(asset);
    }
  };
}
