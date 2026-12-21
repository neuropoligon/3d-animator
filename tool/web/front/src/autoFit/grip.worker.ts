import {twoHand} from './twoHand';
import {bake} from './convert';
import {Glb} from './glb';

//#GPT: sample the same fitted mesh as export without blocking orbit or playback.
self.onmessage=({data})=>{
  try {
    const {source,fit,t,handle,prop}=data;
    if(prop) {
      const equipped=twoHand(bake(source,fit,t),prop,handle.name);
      self.postMessage({equipped},{transfer:[equipped.model]});
      return;
    }
    const g=new Glb(bake(source,fit,t,handle)),doc=g.doc;
    const socket=doc.nodes.find((n:any)=>n.name==='SF3D_Grip_'+handle.side);
    if(socket?.extras?.weapon!==handle.name) throw Error('socket');
    const clip=doc.animations.find((a:any)=>a.name==='Grip'&&a.extras?.sf3dPose);
    const tracks=clip.channels.filter((c:any)=>doc.nodes[c.target.node].name.includes(handle.side+'Hand'))
      .map((c:any)=>{
        const s=clip.samplers[c.sampler];
        return {id:c.target.node,times:g.read(s.input,1),values:g.read(s.output,4)};
      });
    const carry=[];
    for(const motion of ['Walk','Run']) {
      const action=doc.animations.find((a:any)=>a.name===motion+'_'+handle.name);
      if(!action) continue;
      for(const c of action.channels) {
        const n=doc.nodes[c.target.node];
        if(c.target.path!=='rotation'||!['Arm','ForeArm','Hand'].some(k=>n.name?.endsWith(handle.side+k))) continue;
        const s=action.samplers[c.sampler];
        carry.push({motion,id:c.target.node,times:g.read(s.input,1),values:g.read(s.output,4)});
      }
    }
    self.postMessage({tracks,socket,carry});
  } catch(e) {
    console.warn('SF3D grip',e);
    self.postMessage({error:true});
  }
};
