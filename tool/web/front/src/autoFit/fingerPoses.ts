import {Matrix4,Quaternion,Vector3} from 'three';
import type {Glb} from './glb';

//#GPT: sample phalanx rotations in the rest frame of the palm. Arm and wrist
// motion is common to the whole hand and cancels in edge-length comparisons.
export function fingerPoses(g:Glb,chain:number[]) {
  const bases=chain.map(id=>{
    const parent=g.world[g.parent[id]];
    const frame=new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(parent));
    const local=new Quaternion().fromArray(g.doc.nodes[id].rotation??[0,0,0,1]);
    return {frame,inverse:local.invert().multiply(frame.clone().invert())};
  });
  const result:Quaternion[][]=[];
  for(const clip of g.doc.animations??[]) {
    if(clip.name==='mixamo.com' && clip.samplers.every((s:any)=>g.doc.accessors[s.input].count<=2)) continue;
    const tracks=chain.map(id=>{
      const c=clip.channels.find((c:any)=>c.target.node===id && c.target.path==='rotation');
      if(!c) return;
      const s=clip.samplers[c.sampler];
      const input=g.doc.accessors[s.input],output=g.doc.accessors[s.output];
      if(input.sparse || output.sparse || output.componentType!==5126 || input.count>12000) return;
      if(output.count!==input.count) return;
      return {time:g.read(s.input,1),q:g.read(s.output,4)};
    });
    const first=tracks.find(t=>t);
    if(!first || !tracks.every(t=>!t || (t.time.length===first.time.length &&
      t.time.every((v,k)=>v===first.time[k])))) continue;
    const stride=Math.max(1,Math.ceil(first.time.length/100));
    for(let i=0;i<first.time.length;i+=stride) {
      const turns=tracks.map((t,j)=>t?new Quaternion().fromArray(t.q,i*4)
        .premultiply(bases[j].frame).multiply(bases[j].inverse).normalize():new Quaternion());
      if(turns.every(q=>Math.abs(q.w)>.9999)) continue;
      if(result.some(p=>p.every((q,j)=>Math.abs(q.dot(turns[j]))>.9993))) continue;
      result.push(turns);
      if(result.length>=128) break;
    }
    if(result.length>=128) break;
  }
  // Prefer dissimilar poses so one long clip cannot consume the entire
  // solver budget before a tight grasp from a later clip is considered.
  if(result.length<=16) return result;
  const selected=[result.shift()!];
  while(selected.length<16) {
    let distance=-1,index=0;
    for(let i=0;i<result.length;i++) {
      let nearest=Infinity;
      for(const other of selected) {
        const error=result[i].reduce((sum,q,j)=>sum+1-Math.abs(q.dot(other[j])),0);
        nearest=Math.min(nearest,error);
      }
      if(nearest>distance) {distance=nearest;index=i;}
    }
    selected.push(result.splice(index,1)[0]);
  }
  return selected;
}

//#GPT: reproduce linear skinning for a chain at the selected shape, including
// the shift of each joint. Leave rest transforms and animation keys untouched.
export function rotations(g:Glb,chain:number[],pose:Quaternion[],shift:Map<number,Vector3>) {
  const model=new Matrix4();
  return pose.map((q,j)=>{
    const id=chain[j];
    const c=new Vector3().setFromMatrixPosition(g.world[id]);
    const d=shift.get(id);
    if(d) c.add(d);
    const bend=new Matrix4().makeRotationFromQuaternion(q);
    bend.setPosition(c.clone().sub(c.clone().applyQuaternion(q)));
    return model.multiply(bend).clone();
  });
}
