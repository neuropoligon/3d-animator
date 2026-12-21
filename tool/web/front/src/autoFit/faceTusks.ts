import {Vector3} from 'three';
import type {Anatomy} from './anatomy';
import type {Glb,Part} from './glb';
import type {faceMap} from './faceMap';
import {addAttachment,type Attachment} from './fitAttachment';

type Landmarks=ReturnType<typeof faceMap>;
type Pose={shape:Anatomy;map:Landmarks};
export type TuskData=Attachment;

//#GPT: only transfer a dedicated, untextured SF3D ivory primitive.
// Never infer that an ordinary tooth mesh is a tusk.
function ivory(g:Glb,parts:Part[]) {
  return parts.find(p=>{
    const mesh=g.doc.meshes[p.mesh],pr=mesh.primitives[p.part];
    return /^Teeth_Lower/.test(mesh.name) && g.doc.materials?.[pr.material]?.name==='tusk_ivory';
  });
}

//#GPT: retract the pair towards the lower gum, preserving each tooth's
// orientation. A small nonzero size avoids degenerate faces at rest.
function hidden({shape,map}:Pose) {
  const lip=shape.local(new Vector3(...map.marks.find(m=>m.name==='lip.lower')!.xyz));
  const chin=shape.local(new Vector3(...map.marks.find(m=>m.name==='chin.front')!.xyz));
  const pivot=lip.lerp(chin,.34);
  pivot.z-=.105*map.head.unit;
  return (v:Vector3)=>v.multiplyScalar(.018).add(pivot);
}

export function tuskFit(g:Glb,goal:Glb,parts:Part[],other:Part[],a:Pose,b:Pose) {
  const original=ivory(g,parts),reference=ivory(goal,other);
  let added:TuskData|undefined;
  const shrink=hidden(b);
  if(!original && reference) {
    const body=parts.find(p=>p.mesh===a.map.dense[0].mesh)!;
    const skin=g.doc.nodes.find((n:any)=>n.mesh===body.mesh).skin;
    const slot=g.doc.skins[skin]?.joints.findIndex((i:number)=>/(^|:)jaw$/i.test(g.doc.nodes[i].name));
    if(slot>=0) {
      const start=new Float32Array(reference.points.length),end=start.slice();
      const p=new Vector3(),inv=body.matrix.clone().invert(),inside=hidden(a);
      for(let j=0;j<start.length;j+=3) {
        b.shape.local(p.fromArray(reference.points,j));
        a.shape.world(p.clone()).applyMatrix4(inv).toArray(end,j);
        a.shape.world(inside(p.sub(b.shape.frame.head))).applyMatrix4(inv).toArray(start,j);
      }
      added={start,end,indices:reference.indices,skin,slot};
    }
  }
  function retract(part:Part,rest:Vector3[],d:Vector3[]) {
    if(original!==part || reference)return false;
    for(let i=0;i<rest.length;i++) {
      const local=a.shape.local(rest[i].clone()).sub(a.shape.frame.head);
      d[i].copy(a.shape.world(shrink(local))).sub(rest[i]);
    }
    return true;
  }
  return {added,retract};
}

//#GPT: the preview and the standalone file share the same jaw binding.
// The extra mesh has only the new channel, independent of body expressions.
export function addTusks(g:Glb,data:TuskData,key:string,t?:number) {
  g.doc.materials??=[];
  const material=g.doc.materials.push({name:'tusk_ivory',pbrMetallicRoughness:{
    baseColorFactor:[.77,.66,.47,1],metallicFactor:0,roughnessFactor:.42}})-1;
  addAttachment(g,data,key,t,'Teeth_Lower_Tusks',material);
}
