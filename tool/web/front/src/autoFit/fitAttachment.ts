import {surfaceNormals} from '../components/humanProportions';
import type {Glb} from './glb';

export type Attachment={start:Float32Array;end:Float32Array;indices:Uint32Array;skin:number;slot:number};

//#GPT: use the same joint binding and morph deltas for rigid face attachments.
export function addAttachment(g:Glb,data:Attachment,key:string,t:number|undefined,name:string,material?:number,uv?:Float32Array) {
  const {start,end,indices,slot,skin}=data;
  const pos=start.slice(),delta=end.map((x,i)=>x-start[i]);
  if(t!==undefined)for(let i=0;i<pos.length;i++)pos[i]+=t*delta[i];
  const normal=surfaceNormals(pos,indices);
  const ids=new Uint16Array(pos.length/3*4),weights=new Float32Array(ids.length);
  for(let i=0;i<ids.length;i+=4){ids[i]=slot;weights[i]=1;}
  const primitive:any={material,indices:g.append(indices,1),attributes:{
    POSITION:g.append(pos,3,true),NORMAL:g.append(normal),JOINTS_0:g.append(ids,4),WEIGHTS_0:g.append(weights,4)}};
  if(uv)primitive.attributes.TEXCOORD_0=g.append(uv,2);
  const mesh:any={name,primitives:[primitive]};
  if(t===undefined) {
    const normals=surfaceNormals(end,indices).map((x,i)=>x-normal[i]);
    primitive.targets=[{POSITION:g.append(delta,3,true),NORMAL:g.append(normals)}];
    mesh.weights=[0];mesh.extras={targetNames:[key]};
  }
  const id=g.doc.nodes.push({name,skin,mesh:g.doc.meshes.push(mesh)-1})-1;
  g.doc.scenes[g.doc.scene??0].nodes.push(id);
}
