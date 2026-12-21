import {Matrix4,Quaternion,Vector3} from 'three';
import {Glb} from './glb';
import {pelvisSkin} from './pelvisSkin';

const key=(name?:string)=>name?.replace(/^mixamorig\d*:?/i,'');
const world=(g:Glb,i:number)=>i<0?new Matrix4():g.world[i];
const rotation=(g:Glb,i:number)=>new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(world(g,i)));
const origin=(g:Glb,i:number)=>new Vector3().setFromMatrixPosition(world(g,i));

//#GPT: Mixamo T-pose downloads contain a two-key pose but no usable motion.
// Transfer the local demo clips in world rest frames, accounting for FBX cm,
// different joint axes and absent finger chains. Keep authored motion intact.
export async function mixamoMotion(bytes:ArrayBuffer,url:string) {
  const dst=new Glb(bytes),doc=dst.doc;
  const previews=doc.extras?.sf3dHands ? doc.animations.filter((a:any)=>['Fist','Grip'].includes(a.name)) : [];
  if(doc.animations?.filter((a:any)=>!previews.includes(a)).some((a:any)=>a.name!=='mixamo.com' ||
    a.samplers.some((s:any)=>doc.accessors[s.input].count>2 || doc.accessors[s.input].max?.[0]>.05))) return bytes;
  const nodes=new Map<string,number>();
  for(const id of doc.skins?.[0]?.joints??[]) {
    const name=doc.nodes[id].name;
    if(/^mixamorig/i.test(name)) nodes.set(key(name)!,id);
  }
  const hips=nodes.get('Hips'),foot=nodes.get('LeftFoot');
  if(hips===undefined || foot===undefined || !nodes.has('RightHand') || !nodes.has('Head')) return bytes;
  const response=await fetch(url);
  if(!response.ok) return bytes;
  const src=new Glb(await response.arrayBuffer(),true);
  const from=(name:string)=>src.doc.nodes.findIndex((n:any)=>key(n.name)===name);
  const root=from('Hips'),ankle=from('LeftFoot');
  if(root<0 || ankle<0) return bytes;
  const scale=(origin(dst,hips).y-origin(dst,foot).y)/(origin(src,root).y-origin(src,ankle).y);
  if(!(scale>0)) return bytes;
  const hipsParent=world(dst,dst.parent[hips]).clone().invert();
  const clips=[];
  for(const clip of src.doc.animations) {
    const samplers=[],channels=[],times=new Map<number,number>();
    for(const c of clip.channels) {
      const {node:i,path}=c.target,s=clip.samplers[c.sampler];
      const j=nodes.get(key(src.doc.nodes[i].name)!);
      if(j===undefined || (s.interpolation??'LINEAR')!=='LINEAR') continue;
      const width=path==='rotation'?4:path==='translation' && j===hips?3:0;
      if(!width) continue;
      const values=src.read(s.output,width);
      if(width===4) {
        const a=rotation(dst,dst.parent[j]).invert().multiply(rotation(src,src.parent[i]));
        const b=rotation(src,i).invert().multiply(rotation(dst,j));
        const q=new Quaternion();
        for(let k=0;k<values.length;k+=4)
          q.fromArray(values,k).premultiply(a).multiply(b).normalize().toArray(values,k);
      } else {
        const v=new Vector3(),start=origin(src,i),end=origin(dst,j);
        for(let k=0;k<values.length;k+=3)
          v.fromArray(values,k).applyMatrix4(world(src,src.parent[i])).sub(start)
            .multiplyScalar(scale).add(end).applyMatrix4(hipsParent).toArray(values,k);
      }
      if(!times.has(s.input)) times.set(s.input,dst.append(src.read(s.input,1),1,true));
      channels.push({target:{node:j,path},sampler:samplers.length});
      samplers.push({input:times.get(s.input),output:dst.append(values,width)});
    }
    if(channels.length) clips.push({name:clip.name,channels,samplers,extras:{sf3dDemo:true}});
  }
  if(!clips.length) return bytes;
  for(const part of dst.parts()) pelvisSkin(dst,part);
  doc.animations=[...clips,...previews];
  return dst.pack();
}
