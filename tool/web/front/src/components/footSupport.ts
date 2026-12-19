import { Matrix4, Quaternion, Vector3 } from 'three';
import type { FieldMap } from './humanProportions';

export type RigLayout = { parents:number[]; inverses:Matrix4[]; rest:Vector3[] };
export type Feet = { positions:ArrayLike<number>; joints:ArrayLike<number>; weights:ArrayLike<number> };

//#GPT: evaluate the same sole samples before and after the edit. The difference preserves
// the source take's flight height, even when both feet are in the air or the heel is raised.
export function footSupport(layout:RigLayout, mesh:Feet, pilot=false) {
  const {parents,inverses,rest}=layout;
  const {positions,joints,weights}=mesh;
  const samples:number[]=[];
  const bones=new Set<number>();
  for(let i=0;i<positions.length/3;i++) {
    //#GPT: on the pilot's elevated toes, subsampling can miss the load-bearing vertex at 3 m.
    if(pilot ? positions[3*i+1]>.136 : positions[3*i+1]>.075 || i%4!==0) continue;
    samples.push(i);
    for(let k=i*4;k<i*4+4;k++) {
      if(!weights[k]) continue;
      for(let j=joints[k];j>=0 && !bones.has(j);j=parents[j]) bones.add(j);
    }
  }
  const chain=[...bones].sort((a,b)=>a-b);
  const world=parents.map(()=>new Matrix4()), skin=parents.map(()=>new Matrix4());
  const original=new Float32Array(samples.length*3);
  const pt=new Vector3();
  samples.forEach((id,i)=>pt.fromArray(positions,id*3).toArray(original,i*3));
  function minimum(translations:Vector3[],inverse:Matrix4[],points:Float32Array,rotations:Quaternion[]) {
    for(const i of chain) {
      // Work relative to the root, whose Y channel is being corrected.
      world[i].makeRotationFromQuaternion(rotations[i]);
      if(parents[i]>=0) world[i].setPosition(translations[i]).premultiply(world[parents[i]]);
      skin[i].multiplyMatrices(world[i],inverse[i]);
    }
    let low=Infinity;
    for(let n=0;n<samples.length;n++) {
      const i=samples[n]*4, p=n*3;
      let y=0;
      for(let k=i;k<i+4;k++) {
        if(!weights[k]) continue;
        const m=skin[joints[k]].elements;
        y+=weights[k]*(points[p]*m[1]+points[p+1]*m[5]+points[p+2]*m[9]+m[13]);
      }
      low=Math.min(low,y);
    }
    return low;
  }
  return (shape:FieldMap,local:Vector3[],inverse:Matrix4[])=>{
    //#GPT: stature changes the leg and foot lengths even with all other sliders at zero.
    if(!shape.supportChanged) return ()=>0;
    //#GPT: simultaneous Godot proportion bases must not overwrite one another's soles.
    const moved=new Float32Array(original.length);
    for(let k=0;k<moved.length;k+=3) shape.move(pt.fromArray(original,k)).toArray(moved,k);
    return (rotations:Quaternion[])=>minimum(rest,inverses,original,rotations)-minimum(local,inverse,moved,rotations);
  };
}

