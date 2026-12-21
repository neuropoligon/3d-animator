import {Matrix4,Quaternion,Vector3} from 'three';
import {carry} from './carry';
import {Glb} from './glb';

export const weapons=['sword','axe','spear','bow'] as const;
export type Weapon=typeof weapons[number];
export type Handle={name:Weapon;side:'Left'|'Right';sections:number[];radius:number};
const extent=.09;

//#GPT: sample the actual triangles, even on a shaft with no vertices near
// the palm. Prepared props are in metres with the handle centred on +Z.
export function measureHandle(bytes:ArrayBuffer,name:Weapon,center=0):Handle {
  const parts=new Glb(bytes).parts();
  const sections=Array.from({length:19},(_,k)=>{
    const plane=center+k*.01-extent;
    let radius=0;
    for(const {points:p,indices} of parts) {
      for(let i=0;i<indices.length;i+=3) for(let j=0;j<3;j++) {
        const a=indices[i+j]*3,b=indices[i+(j+1)%3]*3;
        if((p[a+2]>plane)===(p[b+2]>plane)) continue;
        const t=(plane-p[a+2])/(p[b+2]-p[a+2]);
        const r=Math.hypot(p[a]+t*(p[b]-p[a]),p[a+1]+t*(p[b+1]-p[a+1]));
        if(r<.045) radius=Math.max(radius,r); // exclude string and guard
      }
    }
    if(radius<.005) throw Error('handle');
    return radius;
  });
  return {name,side:name==='bow'?'Left':'Right',sections,radius:Math.max(...sections)};
}

export function radiusAt(handle:Handle,z:number) {
  const u=Math.max(0,Math.min(18,(extent+z)*100)),i=Math.min(17,Math.floor(u));
  return handle.sections[i]+(u-i)*(handle.sections[i+1]-handle.sections[i]);
}

//#GPT: place the prop relative to the wrist. Store a metre-to-local transform
// for Godot and the web viewer. Never resize equipment to match a hand.
export function placeHandle(g:Glb,id:number,handle:Handle,axis:Vector3,center:Vector3) {
  const node=g.doc.nodes[id],wrist=g.world[g.parent[id]],inv=wrist.clone().invert();
  const palm=new Vector3(0,1,0).addScaledVector(axis,-axis.y).normalize();
  const offset=handle.radius-node.extras.radius;
  center.addScaledVector(palm,-offset);
  node.translation=center.clone().applyMatrix4(inv).toArray();
  const x=palm.clone().cross(axis);
  const basis=new Matrix4().makeBasis(x,palm,axis);
  const rot=new Quaternion().setFromRotationMatrix(basis)
    .premultiply(new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(wrist)).invert());
  node.extras={...node.extras,radius:handle.radius,localRadius:handle.radius*inv.getMaxScaleOnAxis(),
    weapon:handle.name,orientation:rot.normalize().toArray(),units:inv.getMaxScaleOnAxis()};
}

//#GPT: duplicate only motion channels. Override finger rotations on the
// holding hand alone, retaining the other hand and authored body motion.
export function holdMotion(g:Glb,grip:any,handle:Handle,points:Float32Array,tracks:Map<number,{values:Float32Array}>) {
  const doc=g.doc,clips=doc.animations;
  const fingers=grip.channels.filter((c:any)=>doc.nodes[c.target.node].name.includes(handle.side+'Hand'));
  const keys=new Set(fingers.map((c:any)=>c.target.node));
  const input=g.append(new Float32Array([0]),1,true);
  const fixed=fingers.map((c:any)=>({input,output:g.append(
    tracks.get(c.target.node)!.values.slice(16,20),4)}));
  for(const src of [...clips]) {
    if(!['Walk','Run','Punch','Squat'].includes(src.name)) continue;
    const name=src.name+'_'+handle.name;
    if(clips.some((c:any)=>c.name===name)) continue;
    const channels=src.channels.filter((c:any)=>c.target.path!=='rotation'||!keys.has(c.target.node)).map((c:any)=>({...c}));
    const samplers=[...src.samplers];
    carry(g,{name:src.name,channels,samplers},handle,points);
    fingers.forEach((c:any,k:number)=>channels.push({target:c.target,sampler:samplers.push(fixed[k])-1}));
    clips.push({name,channels,samplers,extras:{sf3dHeld:handle.name}});
  }
  doc.extras.sf3dWeapon=handle;
}
