import {Matrix4,Quaternion,Vector3} from 'three';
import type {Glb} from './glb';
import type {Layout} from './handLayout';

export type RigHand={layout:Layout;ids:number[][];basis:Matrix4;side:string;wrist:number};
const rad=Math.PI/180;

//#GPT: opposed thumb plus three independent flexion axes per digit.
// Convert absolute segment directions into local joint rotations.
export function handClips(g:Glb,hands:RigHand[]) {
  const clips=g.doc.animations??=[];
  for(const name of ['Fist','Grip']) {
    if(clips.some((c:any)=>c.name===name)) continue;
    const grip=name==='Grip';
    const channels:{target:{node:number;path:string};sampler:number}[]=[];
    const samplers:{input:number;output:number}[]=[];
    const time=g.append(new Float32Array([0,.14,.38,.65,.90,1.58,1.83,2.1,2.34,2.48]),1,true);
    for(const {ids,layout,basis} of hands) {
      for(let f=0;f<5;f++) {
        const line=layout.lines[f],thumb=f===4;
        const tracks=ids[f].map(()=>[] as number[]);
        for(const t of [0,0,.24,.74,1,1,.74,.24,0,0]) {
          let prev=new Quaternion();
          for(let k=0;k<3;k++) {
            const id=ids[f][k],parent=g.parent[id];
            const base=new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(g.world[parent]));
            const rest=new Quaternion().fromArray(g.doc.nodes[id].rotation??[0,0,0,1]);
            const dir=line[k+1].clone().sub(line[k]);
            const angle=(grip?[[39,106,159],[45,109,170],[46,112,171],[37,93,145]][f%4][k]:[84,174,237][k])*rad;
            const aim=thumb?new Vector3(...(grip?
              [[.52,-.82,.15],[.9,-.31,-.23],[.92,.17,-.37]]:
              [[.62,-.69,.45],[.8,-.34,-.53],[.31,.24,-.91]])[k]):
              new Vector3(Math.cos(angle),-Math.sin(angle),(1.5-f)*.014);
            const swing=new Quaternion().setFromUnitVectors(dir.transformDirection(basis),aim.transformDirection(basis));
            const absolute=swing;
            const rot=base.clone().invert().multiply(prev.invert()).multiply(absolute).multiply(base).multiply(rest).normalize();
            tracks[k].push(...rest.slerp(rot,thumb?(grip?1:t*t):t).normalize().toArray());
            prev=absolute;
          }
        }
        tracks.forEach((v,k)=>{
          channels.push({target:{node:ids[f][k],path:'rotation'},sampler:samplers.length});
          samplers.push({input:time,output:g.append(new Float32Array(v),4)});
        });
      }
    }
    clips.push({name,channels,samplers,extras:{sf3dPose:true}});
  }
}
