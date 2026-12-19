import { Matrix4, Quaternion, Vector3 } from 'three';
import { footSupport } from '../components/footSupport';
import { proportionField, resizeSkeleton, reshapeSurface, surfaceNormals, type Proportions } from '../components/humanProportions';
import type { Template } from './bakeHumanArms';

type MaleTemplate = Template & {
  skins:{joints:number[];inverseBindMatrices:number}[];
  meshes:{primitives:{attributes:Record<string,number>;indices:number;targets:{POSITION:number}[]}[]}[];
};

//#GPT: the generated HM08 template stores each dense attribute in a dedicated view.
// Rebuild translation keys and inverse binds with the same proportions and foot support as the preview.
export function sizeHuman(data:MaleTemplate,binary:ArrayBuffer,params:Proportions) {
  const shape=proportionField(params);
  if(shape.neutral) return 1;
  const {scale}=shape;
  const offset=(id:number)=>8+data.bufferViews[data.accessors[id].bufferView].byteOffset;
  const vec=(id:number,width=3)=>new Float32Array(binary,offset(id),data.accessors[id].count*width);
  const ints=(id:number,width=1)=>new Uint16Array(binary,offset(id),data.accessors[id].count*width);
  const skin=data.skins[0];
  const matrices=vec(skin.inverseBindMatrices,16);
  const bones=skin.joints.map(i=>data.nodes[i] as Template['nodes'][number] & {children?:number[]});
  const parents=bones.map(()=>-1);
  bones.forEach((b,i)=>b.children?.forEach(child=>{ parents[skin.joints.indexOf(child)]=i; }));
  const rest=bones.map(n=>new Vector3().fromArray(n.translation));
  const inverses=bones.map((_,i)=>new Matrix4().fromArray(matrices,16*i));
  const {inverse,local}=resizeSkeleton(inverses,parents,shape);
  const attrs=data.meshes[0].primitives[0].attributes;
  const lift=footSupport({rest,inverses,parents},{
    positions:vec(attrs.POSITION),joints:ints(attrs.JOINTS_0,4),weights:vec(attrs.WEIGHTS_0,4),
  })(shape,local,inverse);
  for(const clip of data.animations??[]) {
    const rotations=bones.map(n=>new Quaternion().fromArray(n.rotation));
    const turns: Array<[number,Float32Array]> = [];
    const moves: Array<[number,Float32Array,number]> = [];
    for(const channel of clip.channels) {
      const i=skin.joints.indexOf(channel.target.node);
      const id=clip.samplers[channel.sampler].output;
      if(channel.target.path==='rotation') turns.push([i,vec(id,4)]);
      if(channel.target.path==='translation') moves.push([i,vec(id),id]);
    }
    const count=data.accessors[clip.samplers[0].input].count;
    for(let k=0;k<count;k++) {
      for(const [i,track] of turns) rotations[i].fromArray(track,k*4);
      for(const [i,track] of moves) {
        if(i===0) {
          track[k*3+1]+=lift(rotations);
          track[k*3+2]=shape.rootDepth(track[k*3+2],rest[0].z,clip.name);
          for(let j=0;j<3;j++) track[k*3+j]*=scale;
        } else {
          local[i].clone().multiplyScalar(scale).toArray(track,k*3);
        }
      }
    }
    for(const [,track,id] of moves) {
      const acc=data.accessors[id];
      for(let j=0;j<3;j++) {
        const axis=track.filter((_,k)=>k%3===j);
        acc.min[j]=Math.min(...axis);
        acc.max[j]=Math.max(...axis);
      }
    }
  }
  bones.forEach((b,i)=>{
    b.translation=local[i].clone().multiplyScalar(scale).toArray();
    const m=inverse[i];
    for(let j=12;j<15;j++) m.elements[j]*=scale;
    m.toArray(matrices,i*16);
  });
  for(const primitive of data.meshes[0].primitives) {
    const pos=vec(primitive.attributes.POSITION),normals=vec(primitive.attributes.NORMAL);
    const index=ints(primitive.indices);
    reshapeSurface(shape,pos.slice(),normals.slice(),index,surfaceNormals(pos,index),pos,normals);
    // exportHuman recalculates bounds and rebases all endpoints after this operation.
    for(const target of [pos,...primitive.targets.map(t=>vec(t.POSITION))]) {
      for(let i=0;i<target.length;i++) target[i]*=scale;
    }
  }
  return scale;
}
