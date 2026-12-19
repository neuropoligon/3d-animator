import { Object3D, Quaternion, Vector3 } from 'three';
import type { Proportions, FieldMap } from '../components/humanProportions';
import { bindFantasyArms } from '../components/useMotionPreview';
import { pack } from './faceShape';

type Rig = {
  ids:number[]; parents:number[]; local:Vector3[]; rest:Vector3[];
  lift:(rotations:Quaternion[])=>number;
};
type Channel = {target:{node:number;path:string};sampler:number};

//#GPT: the pilot QA takes use a shared time accessor and only the pelvis has translation.
// Match nodes by name so a different mesh order cannot redirect an animation channel.
export function addFantasyMotion(json:any,bin:Uint8Array,clips:ArrayBuffer,rig:Rig,
  field:FieldMap,p:Proportions,weights:Record<string,number>,runtime=false) {
  const size=new DataView(clips).getUint32(12,true);
  const src=JSON.parse(new TextDecoder().decode(new Uint8Array(clips,20,size)));
  const {ids,parents,local,rest,lift}=rig;
  const root=new Object3D();
  const joints=ids.map((id,i)=>{
    const node=json.nodes[id], obj=new Object3D();
    obj.name=node.name.replace(':','');
    obj.position.copy(local[i]);
    obj.quaternion.fromArray(node.rotation);
    return obj;
  });
  joints.forEach((obj,i)=>(parents[i]<0 ? root : joints[parents[i]]).add(obj));
  const solver=bindFantasyArms(root,key=>weights[key]??0);
  if(!solver) throw Error('Missing pilot arm chain');
  const chunks=[bin];
  let length=bin.length;
  function read(id:number,dim:number) {
    const acc=src.accessors[id], view=src.bufferViews[acc.bufferView];
    return new Float32Array(clips,28+size+(view.byteOffset??0)+(acc.byteOffset??0),dim*acc.count).slice();
  }
  function append(values:Float32Array,dim:number) {
    const bufferView=json.bufferViews.push({buffer:0,byteOffset:length,byteLength:values.byteLength})-1;
    chunks.push(new Uint8Array(values.buffer,values.byteOffset,values.byteLength));
    length+=values.byteLength;
    const min=Array(dim).fill(Infinity),max=Array(dim).fill(-Infinity);
    values.forEach((v,i)=>{min[i%dim]=Math.min(min[i%dim],v);max[i%dim]=Math.max(max[i%dim],v);});
    return json.accessors.push({bufferView,componentType:5126,count:values.length/dim,
      type:dim===1?'SCALAR':'VEC'+dim,min,max})-1;
  }
  json.animations=src.animations.map((clip:any)=>{
    const input=clip.samplers[0].input, times=read(input,1);
    const rotations=new Map<number,Float32Array>(), moves=new Map<number,Float32Array>();
    for(const ch of clip.channels as Channel[]) {
      const i=ids.findIndex(id=>json.nodes[id].name===src.nodes[ch.target.node].name);
      const sampler=clip.samplers[ch.sampler];
      if(i<0 || sampler.input!==input) throw Error('Unexpected pilot animation');
      if(ch.target.path==='rotation') rotations.set(i,read(sampler.output,4));
      else if(i===0 && ch.target.path==='translation') moves.set(i,read(sampler.output,3));
      else throw Error('Unsupported motion channel');
    }
    const pelvis=moves.get(0)!;
    for(const [i,obj] of joints.entries()) {
      obj.quaternion.fromArray(json.nodes[ids[i]].rotation);
      if(/(Left|Right)Arm$/.test(obj.name)) moves.set(i,new Float32Array(3*times.length));
    }
    const quats=joints.map(obj=>obj.quaternion);
    for(let k=0;k<times.length;k++) {
      for(const [i,track] of rotations) quats[i].fromArray(track,4*k);
      for(const [i] of moves) joints[i].position.copy(local[i]);
      const hips=joints[0].position.fromArray(pelvis,3*k);
      hips.y+=lift(quats);
      hips.z=field.rootDepth(hips.z,rest[0].z,clip.name);
      if(!runtime) solver.apply(p);
      for(const [i,track] of moves) joints[i].position.multiplyScalar(field.scale).toArray(track,3*k);
      for(const [i,track] of rotations) {
        const q=quats[i];
        if(k && q.dot(new Quaternion().fromArray(track,4*k-4))<0) q.set(-q.x,-q.y,-q.z,-q.w);
        q.toArray(track,4*k);
      }
      if(!runtime) solver.restore();
    }
    const stamp=append(times,1), channels:Channel[]=[], samplers:object[]=[];
    for(const [i,track] of [...moves,...rotations]) {
      const dim=track.length/times.length;
      channels.push({target:{node:ids[i],path:dim===3?'translation':'rotation'},sampler:samplers.length});
      samplers.push({input:stamp,output:append(track,dim),interpolation:'LINEAR'});
    }
    return {name:clip.name,channels,samplers};
  });
  json.buffers[0].byteLength=length;
  const result=new Uint8Array(length+8);
  new Uint32Array(result.buffer,0,2).set([length,0x004e4942]);
  let cursor=8;
  for(const chunk of chunks) {result.set(chunk,cursor);cursor+=chunk.byteLength;}
  return pack(json,result);
}
