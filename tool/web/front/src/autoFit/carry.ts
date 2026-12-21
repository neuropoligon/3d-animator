import {Matrix4,Quaternion,Vector3,MathUtils} from 'three';
import type {Glb} from './glb';
import type {Handle} from './weaponGrip';

const origin=(m:Matrix4)=>new Vector3().setFromMatrixPosition(m);
const rotation=(m:Matrix4)=>new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(m));

//#GPT: keep a carried shaft outside the stride. Operate on copies of the
// three rotation tracks, never the source clip or its shared accessors.
export function carry(g:Glb,clip:any,handle:Handle,points:Float32Array) {
  if(!['Walk','Run'].includes(clip.name)) return;
  const nodes=g.doc.nodes,side=handle.side;
  const socket=nodes.findIndex((n:any)=>n.name==='SF3D_Grip_'+side);
  if(socket<0) return;
  const hand=g.parent[socket],fore=g.parent[hand],arm=g.parent[fore];
  const prefix=nodes[hand].name.slice(0,-(side.length+4));
  const get=(k:string)=>nodes.findIndex((n:any)=>n.name===prefix+k);
  const hip=get('Hips'),thigh=get(side+'UpLeg'),knee=get(side+'Leg');
  if([arm,fore,hip,thigh,knee].some(i=>i<0) || arm!==get(side+'Arm') || fore!==get(side+'ForeArm')) return;
  const joints=[arm,fore,hand];
  const chain:number[]=[];
  for(let i=hand;i>=0;i=g.parent[i]) chain.unshift(i);
  if(!chain.includes(hip)) return;
  const tracks=new Map<number,{ch:any;sampler:any;values:Float32Array;out:Float32Array}>();
  let times:Float32Array|undefined;
  for(const ch of clip.channels) {
    if(!chain.includes(ch.target.node)||ch.target.path!=='rotation') continue;
    const sampler=clip.samplers[ch.sampler];
    if((sampler.interpolation??'LINEAR')!=='LINEAR') return;
    const keys=g.read(sampler.input,1);
    if(times && (keys.length!==times.length||keys.some((t,k)=>t!==times![k]))) return;
    times=keys;
    const values=g.read(sampler.output,4);
    tracks.set(ch.target.node,{ch,sampler,values,out:values.slice()});
  }
  if(!times || joints.some(i=>!tracks.has(i))) return;
  const lateral=Math.sign(origin(g.world[arm]).x-origin(g.world[hip]).x);
  const top=origin(g.world[thigh]),bottom=origin(g.world[knee]);
  const flank=origin(g.world[hip]).x;
  let width=0;
  for(let i=0;i<points.length;i+=3) {
    const y=points[i+1];
    if(y>=bottom.y && y<=top.y) width=Math.max(width,lateral*(points[i]-flank));
  }
  const span=top.distanceTo(bottom);
  const clearance=MathUtils.clamp(width,.5*span,.98*span)+Math.max(span*.19,handle.radius*4);
  const plane=new Vector3(lateral,0,0);
  for(let frame=0;frame<times.length;frame++) {
    const world:Matrix4[]=[];
    const compose=()=>{
      let m=new Matrix4();
      for(const i of chain) {
        const n=nodes[i],track=tracks.get(i);
        const local=track?new Matrix4().compose(new Vector3().fromArray(n.translation??[0,0,0]),
          new Quaternion().fromArray(track.out,4*frame),new Vector3().fromArray(n.scale??[1,1,1])):
          g.parent[i]<0?g.world[i]:g.world[g.parent[i]].clone().invert().multiply(g.world[i]);
        world[i]=m=m.clone().multiply(local);
      }
    };
    const turn=(i:number,q:Quaternion)=>{
      const parent=rotation(world[g.parent[i]]),out=tracks.get(i)!.out;
      parent.invert().multiply(q).multiply(rotation(world[i])).normalize().toArray(out,frame*4);
      compose();
    };
    compose();
    const shoulder=origin(world[arm]),wrist=origin(world[hand]);
    const v=wrist.sub(shoulder),length=v.length();
    const target=MathUtils.clamp((clearance-shoulder.sub(origin(world[hip])).dot(plane))/length,0,.72);
    v.normalize();
    if(v.dot(plane)<target) {
      const out=v.clone().addScaledVector(plane,-v.dot(plane)).normalize()
        .multiplyScalar(Math.sqrt(1-target*target)).addScaledVector(plane,target);
      const swing=new Quaternion().setFromUnitVectors(v,out);
      turn(arm,new Quaternion().rotateTowards(swing,.79));
    }
    const shaft=()=>new Vector3().fromArray(nodes[socket].extras.axis).transformDirection(world[hand]);
    const axis=shaft(),along=origin(world[hand]).sub(origin(world[fore])).normalize();
    const elevation=MathUtils.clamp(Math.atan2(along.z,Math.max(.12,-along.y)),-.5,1.42);
    const aim=new Vector3(.06*lateral,Math.sin(elevation),Math.cos(elevation)).normalize();
    const project=(u:Vector3)=>u.clone().addScaledVector(along,-u.dot(along)).normalize();
    const a=project(axis),b=project(aim);
    const twist=Math.atan2(a.clone().cross(b).dot(along),Math.max(.35,a.dot(b)));
    turn(fore,new Quaternion().setFromAxisAngle(along,MathUtils.clamp(.75*twist,-.98,.98)));
    turn(hand,new Quaternion().rotateTowards(new Quaternion().setFromUnitVectors(shaft(),aim),.84));
  }
  for(const id of joints) {
    const {ch,sampler,out}=tracks.get(id)!;
    // Ease rapid changes near the top of a running swing. Keep the
    // endpoints shared on cycles and untouched on non-looping clips.
    const raw=out.slice(),last=times.length-1;
    const at=(k:number)=>new Quaternion().fromArray(raw,k*4);
    if(last>3) {
      const loop=at(0).angleTo(at(last))<.025;
      for(let k=loop?0:1;k<last;k++) {
        const mid=at(k),avg=at(k?k-1:last-1).slerp(at(k+1),.5);
        mid.slerp(avg,.56).normalize().toArray(out,k*4);
      }
      if(loop) out.set(out.subarray(0,4),last*4);
    }
    ch.sampler=clip.samplers.push({...sampler,output:g.append(out,4)})-1;
  }
}
