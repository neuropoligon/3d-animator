import type {Glb,Part} from './glb';
import {toeWeights} from './toeRoll';
import {pos} from './armIK';

type Vertex={ids:number[]; weights:number[]; base:number[]; links:Map<Vertex,number>};

//#GPT: adjust toe pads and diffuse abrupt Mixamo pelvic weights along real mesh edges only.
// Weld UV copies in memory, never connect the two thighs by proximity.
export function pelvisSkin(g:Glb,part:Part) {
  const {doc}=g,{mesh,points,indices}=part;
  const skin=doc.skins[doc.nodes.find((n:any)=>n.mesh===mesh).skin];
  const attr=doc.meshes[mesh].primitives[part.part].attributes;
  if(!skin || attr.WEIGHTS_0===undefined || attr.JOINTS_0===undefined || attr.JOINTS_1!==undefined) return 0;
  const slots=['Hips','LeftUpLeg','RightUpLeg','Spine'].map(name=>
    skin.joints.findIndex((id:number)=>doc.nodes[id].name?.replace(/^mixamorig\d*:?/i,'')===name));
  if(slots.includes(-1)) return 0;
  const origin=pos(g.world[skin.joints[slots[0]]]);
  const span=pos(g.world[skin.joints[slots[1]]]).distanceTo(pos(g.world[skin.joints[slots[2]]]));
  if(!(span>0)) return 0;
  const ids=new Uint16Array(g.components(attr.JOINTS_0)),weights=g.components(attr.WEIGHTS_0);
  const desc=doc.accessors[attr.WEIGHTS_0];
  if(desc.normalized) {
    const scale=desc.componentType===5121?255:65535;
    for(let i=0;i<weights.length;i++) weights[i]/=scale;
  }
  const vertices=new Map<string,Vertex>(),lookup:Vertex[]=[];
  for(let i=0;i<points.length/3;i++) {
    const y=points[i*3+1]-origin.y;
    if(y< -span*1.25 || y>span*.62) continue;
    const w=[0,0,0,0];
    let bad=false;
    for(let k=i*4;k<i*4+4;k++) if(weights[k]) {
      const j=slots.indexOf(ids[k]);
      if(j<0) {bad=true;break;}
      w[j]+=weights[k];
    }
    if(bad || !w.some(Boolean)) continue;
    const key=points[i*3]+','+points[i*3+1]+','+points[i*3+2];
    let v=vertices.get(key);
    if(!v) {
      v={ids:[],weights:w,base:w.slice(),links:new Map()};
      vertices.set(key,v);
    }
    v.ids.push(i);lookup[i]=v;
  }
  for(let k=0;k<indices.length;k++) {
    const i=indices[k],j=indices[k%3===2?k-2:k+1],a=lookup[i],b=lookup[j];
    if(!a || !b || a===b || a.links.has(b)) continue;
    const x=points[i*3]-points[j*3],y=points[i*3+1]-points[j*3+1],z=points[i*3+2]-points[j*3+2];
    const strength=1/Math.max(.00016,(x*x+y*y+z*z)/(span*span));
    a.links.set(b,strength);b.links.set(a,strength);
  }
  // The fidelity term anchors extended regions. A short edge has a
  // stronger continuity constraint than a long one with the same jump.
  for(let pass=0;pass<24;pass++) for(const v of vertices.values()) {
    if(!v.links.size) continue;
    const anchor=85;
    let total=anchor;
    for(let k=0;k<4;k++) v.weights[k]=anchor*v.base[k];
    for(const [other,f] of v.links) {
      total+=f;
      for(let k=0;k<4;k++) v.weights[k]+=f*other.weights[k];
    }
    for(let k=0;k<4;k++) v.weights[k]/=total;
  }
  let changed=toeWeights(g,part,skin.joints,ids,weights);
  for(const v of vertices.values()) {
    if(v.ids.length===1 && v.weights.every((w,k)=>Math.abs(w-v.base[k])<.0001)) continue;
    const sum=v.weights.reduce((a,b)=>a+b,0);
    if(!(sum>0)) continue;
    for(const i of v.ids) {
      for(let k=0;k<4;k++) {
        ids[i*4+k]=slots[k];weights[i*4+k]=v.weights[k]/sum;
      }
      changed++;
    }
  }
  if(changed) {
    attr.JOINTS_0=g.append(ids,4);attr.WEIGHTS_0=g.append(weights,4);
  }
  return changed;
}
