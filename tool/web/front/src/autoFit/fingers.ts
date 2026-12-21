import {Vector3} from 'three';
import type {Glb,Part} from './glb';
import {refineDigits} from './jointSkin';
import {fingerPoses,rotations} from './fingerPoses';
import {sample,solve,type Point,type Edge} from './fingerStrain';

type Chain={palm:number;digits:number[]};

//#GPT: use actual descendants, never infer five separate fingers on a
// reduced rig. Separate chains do not exchange weights across webbing.
function chains(g:Glb,bones:number[]) {
  const out:Chain[]=[];
  for(const palm of bones) {
    if(!/(?:hand|wrist)(?:[._ -][lr])?$/i.test(g.doc.nodes[palm].name)) continue;
    for(const root of g.doc.nodes[palm].children??[]) {
      if(g.doc.nodes[root].extras?.sf3dDigit) continue;
      if(!/index|thumb|ring|pinky|middle|little|finger/i.test(g.doc.nodes[root].name)) continue;
      const digits:number[]=[];
      let id=root;
      while(id!==undefined && bones.includes(id) && digits.length<3) {
        digits.push(id);
        const children=g.doc.nodes[id].children??[];
        id=children.length===1?children[0]:undefined;
      }
      if(digits.length>=2) out.push({palm,digits});
    }
  }
  return out;
}

//#GPT: solve once for the welded surface and write through all UV copies.
// Keep vertices shared with the forearm, another digit or a prop untouched.
export function correctFingers(g:Glb,part:Part,end:Float32Array,shift:Map<number,Vector3>) {
  if(g.doc.extras?.sf3dHands) return refineDigits(g,part,end,shift);
  const {mesh,indices,points}=part;
  const node=g.doc.nodes.find((n:any)=>n.mesh===mesh);
  const bones:number[]=g.doc.skins?.[node?.skin]?.joints;
  const attr=g.doc.meshes[mesh].primitives[part.part].attributes;
  if(!bones || attr.JOINTS_0===undefined || attr.WEIGHTS_0===undefined || attr.JOINTS_1!==undefined) return 0;
  const hands=chains(g,bones);
  if(!hands.length) return 0;
  const src=g.components(attr.JOINTS_0),weight=g.components(attr.WEIGHTS_0);
  const desc=g.doc.accessors[attr.WEIGHTS_0];
  if(desc.normalized) {
    const scale=desc.componentType===5121?255:65535;
    for(let i=0;i<weight.length;i++) weight[i]/=scale;
  }
  const joints=new Uint16Array(src),out=weight.slice();
  let corrected=0;
  for(const {palm,digits} of hands) {
    const slots=[palm,...digits].map(i=>bones.indexOf(i));
    const poses=fingerPoses(g,digits);
    if(!poses.length) continue;
    const vertices:Point[]=[],edges:Edge[]=[];
    const weld=new Map<string,number>(),ids=new Int32Array(points.length/3).fill(-1);
    const seen=new Set<number>();
    for(let i=0;i<ids.length;i++) {
      const row=4*i;
      let total=0,bad=false;
      const w=slots.map(()=>0);
      for(let j=row;j<row+4;j++) {
        if(!weight[j]) continue;
        const k=slots.indexOf(src[j]);
        if(k<0) {bad=true;continue;}
        total+=weight[j];w[k]+=weight[j];
      }
      // Keep neighbouring wrist weights fixed as boundary conditions.
      // Their tiny arm component follows the palm in this local solve.
      if(!total || (bad && (w[0]<total*.8 || total<.5))) continue;
      for(let j=0;j<w.length;j++) w[j]/=total;
      const key=points[3*i]+','+points[3*i+1]+','+points[3*i+2];
      let id=weld.get(key);
      if(id===undefined) {
        id=vertices.length;weld.set(key,id);
        vertices.push({ids:[],rest:new Vector3().fromArray(points,3*i),
          end:new Vector3().fromArray(end,3*i).applyMatrix4(part.matrix),base:w.slice(),w,fixed:bad || w[0]>.99999});
      }
      if(bad) vertices[id].fixed=true;
      ids[i]=id;
      vertices[id].ids.push(i);
    }
    for(let i=0;i<indices.length;i++) {
      const a=ids[indices[i]],b=ids[indices[i%3===2?i-2:i+1]];
      if(a<0 || b<0 || a===b || (vertices[a].fixed && vertices[b].fixed)) continue;
      const k=Math.min(a,b)*vertices.length+Math.max(a,b);
      if(!seen.has(k)) {seen.add(k);edges.push({a,b});}
    }
    if(!edges.length) continue;
    const samples=poses.flatMap(pose=>[
      sample(vertices,edges,rotations(g,digits,pose,new Map()),'rest'),
      sample(vertices,edges,rotations(g,digits,pose,shift),'end')
    ]);
    solve(vertices,edges,samples);
    for(const p of vertices) {
      const total=p.w.reduce((s,w)=>s+w,0);
      if(!Number.isFinite(total) || total<=0) continue;
      for(let j=0;j<p.w.length;j++) p.w[j]/=total;
      if(p.fixed || p.w.every((w,i)=>Math.abs(w-p.base[i])<1e-6)) continue;
      for(const i of p.ids) {
        for(let j=0;j<4;j++) {
          joints[i*4+j]=slots[j]??0;
          out[i*4+j]=p.w[j]??0;
        }
        corrected++;
      }
    }
  }
  if(corrected) {
    attr.JOINTS_0=g.append(joints,4);
    attr.WEIGHTS_0=g.append(out,4);
  }
  return corrected;
}
