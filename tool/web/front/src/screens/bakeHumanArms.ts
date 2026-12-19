import { Quaternion, Vector3 } from 'three';
import type { Proportions } from '../components/humanProportions';
import { bindArm, chain, fitProfile } from '../components/humanArmClearance';

type Channel = {target:{node:number; path:string}; sampler:number};
type Node = {name:string; translation:number[]; rotation:number[]};
export type Template = {
  nodes:Node[];
  animations:{name:string; channels:Channel[]; samplers:{input:number; output:number}[]}[];
  accessors:{count:number; bufferView:number; type:string; min:number[]; max:number[]}[];
  bufferViews:{byteOffset:number}[];
};

//#GPT: the generated human clip uses one timeline, constant rest translations and dense local keys.
// Re-evaluate the preview correction at each key on a private copy; never edit the shared model.
export function bakeHumanArms(data:Template, binary:ArrayBuffer, weights:Record<string,number>,
  proportions:Proportions,scale:number) {
  const [shift,spread]=fitProfile(k=>weights[k]??0,proportions);
  for(const clip of data.animations) {
    const count=data.accessors[clip.samplers[0].input].count;
    function stream(node:number,path:string) {
      const track=clip.channels.find(c=>c.target.node===node && c.target.path===path);
      if(!track) return null;
      const acc=data.accessors[clip.samplers[track.sampler].output];
      const width=path==='rotation'?4:3;
      if(acc.count!==count || acc.type!=='VEC'+width) throw Error('Incompatible human motion');
      return {acc,values:new Float32Array(binary,8+data.bufferViews[acc.bufferView].byteOffset,count*width)};
    }
    for(const side of ['L','R']) {
      const ids=chain.map(part=>data.nodes.findIndex(n=>n.name===part+'.'+side));
      const joints=ids.map(i=>({
        position:new Vector3().fromArray(data.nodes[i].translation),
        quaternion:new Quaternion().fromArray(data.nodes[i].rotation),
      }));
      const solver=bindArm(joints,side==='L'?1:-1);
      const rotations=ids.map(i=>stream(i,'rotation'));
      const pos=stream(ids[2],'translation');
      if(!pos || !rotations[2] || !rotations[4]) throw Error('Missing human arm tracks');
      for(let f=0;f<count;f++) {
        joints[2].position.fromArray(pos.values,f*3);
        rotations.forEach((track,i)=>{ if(track) joints[i].quaternion.fromArray(track.values,f*4); });
        solver.apply(shift,spread,scale);
        joints[2].position.toArray(pos.values,f*3);
        joints[2].quaternion.toArray(rotations[2].values,f*4);
        joints[4].quaternion.toArray(rotations[4].values,f*4);
      }
      for(const track of [pos,rotations[2],rotations[4]]) {
        const {acc,values}=track;
        for(let i=0;i<acc.min.length;i++) {
          const samples=values.filter((_,k)=>k%acc.min.length===i);
          acc.min[i]=Math.min(...samples);
          acc.max[i]=Math.max(...samples);
        }
      }
    }
  }
}
