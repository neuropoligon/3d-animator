import {Vector3} from 'three';
import {clamp,smooth,type Anatomy} from './anatomy';
import type {Glb,Part} from './glb';

type Line={origin:Vector3;axis:Vector3};
type Region=Line & {foot:boolean;length:number;across:Vector3;up:Vector3;digits:Map<number,Line>};
type Samples={palm:number[][];width:number[][];finger:number[][];foot:number[][]};
const bins=()=>Array.from({length:6},()=>[] as number[]);
const quantile=(x:number[],t:number)=>x[Math.floor(t*(x.length-1))];

//#GPT: measure each body in its own bone frames, normalized by standing
// height. An Index-only Mixamo rig often drives all four fingers together.
export function measure(glb:Glb,shape:Anatomy,parts:Part[]) {
  const pos=(i:number)=>shape.local(new Vector3().setFromMatrixPosition(glb.world[i]));
  const nodes=glb.doc.nodes;
  const byBone=new Map<number,Region>();
  for(const s of shape.frame.sides) {
    for(const foot of [false,true]) {
      const root=foot?s.foot:s.hand,origin=pos(root);
      const children:number[]=nodes[root].children??[];
      const base=children.filter(id=>/index|middle|ring|pinky|little/i.test(nodes[id].name));
      const toe=children.find(id=>/toe|ball/i.test(nodes[id].name));
      const axis=new Vector3();
      if(foot) {
        if(toe!==undefined) axis.subVectors(pos(toe),origin);
        axis.y=0;
        if(axis.length()<.015) axis.set(0,0,.09);
      } else {
        for(const i of base) axis.add(pos(i).sub(origin));
        if(!base.length || axis.length()<.01) axis.subVectors(origin,pos(s.elbow));
      }
      const length=foot?clamp(axis.length(),.04,.16):clamp(shape.half-Math.abs(origin.x),.055,.23);
      axis.normalize();
      const across=new Vector3().crossVectors(axis,new Vector3(0,1,0)).normalize();
      const up=new Vector3().crossVectors(across,axis).normalize();
      const region={foot,origin,axis,length,across,up,digits:new Map<number,Line>()};
      function tag(id:number) {
        byBone.set(id,region);
        const kids:number[]=nodes[id].children??[];
        if(!foot && id!==root && base.length>=3) {
          const parent=glb.parent[id];
          const dir=kids.length?pos(kids[0]).sub(pos(id)):pos(id).sub(pos(parent));
          if(dir.lengthSq()>1e-8) region.digits.set(id,{origin:pos(id),axis:dir.normalize()});
        }
        for(const j of kids) tag(j);
      }
      tag(root);
    }
  }
  const slots=new Map<Part,{ids:Float32Array;weights:Float32Array;bones:number[]}>();
  const samples:Samples={palm:bins(),width:bins(),finger:bins(),foot:bins()};
  const p=new Vector3();
  for(const part of parts) {
    const node=nodes.find((n:{mesh?:number})=>n.mesh===part.mesh);
    const skin=glb.doc.skins?.[node?.skin];
    const attr=glb.doc.meshes[part.mesh].primitives[part.part].attributes;
    if(!skin || attr.JOINTS_0===undefined || attr.WEIGHTS_0===undefined) continue;
    const ids=glb.components(attr.JOINTS_0),weights=glb.components(attr.WEIGHTS_0);
    const bones=skin.joints;
    slots.set(part,{ids,weights,bones});
    // Count each geometric sample once even if the UV seam splits it.
    const seen=new Set<string>();
    for(let i=0;i<ids.length;i+=4) {
      let best=i;
      for(let j=i+1;j<i+4;j++) if(weights[j]>weights[best]) best=j;
      const r=byBone.get(bones[ids[best]]);
      if(!r) continue;
      shape.local(p.fromArray(part.points,i/4*3));
      const key=p.toArray().map(x=>Math.round(x*1e6)).join('/');
      if(seen.has(key)) continue;
      seen.add(key);
      p.sub(r.origin);
      const t=p.dot(r.axis)/r.length;
      if(r.foot) {
        const k=Math.floor((t+.26)*4);
        if(k>=0 && k<6 && p.y<0) samples.foot[k].push(p.dot(r.across));
      } else {
        const k=Math.floor((t-.05)*10);
        if(k>=0 && k<6) {
          samples.palm[k].push(p.dot(r.up));
          samples.width[k].push(p.dot(r.across));
        }
        const f=Math.floor((t-.64)*18);
        if(f>=0 && f<6) samples.finger[f].push(p.dot(r.up));
      }
    }
  }
  return {samples,byBone,slots,shape};
}

type Body=ReturnType<typeof measure>;

//#GPT: compare robust spans at matching fractions of the limb. Ignore
// missing samples instead of inventing a finger chain on simpler rigs.
function ratio(a:number[][],b:number[][],fallback=1) {
  const span=(v:number[])=>{
    if(v.length<8) return 0;
    v.sort((x,y)=>x-y);
    return quantile(v,.97)-quantile(v,.03);
  };
  const values:number[]=[];
  for(let i=0;i<a.length;i++) {
    const x=span(a[i]),y=span(b[i]);
    if(x>.002 && y>.002) values.push(y/x);
  }
  if(values.length<2) return fallback;
  values.sort((x,y)=>x-y);
  return clamp((values[values.length>>1]+values[(values.length-1)>>1])/2,.72,1.18);
}

//#GPT: add radial offsets only. Limb length, joint locations and ankle
// translation come from the proportions field. Never lift the sole here.
export function extremities(a:Body,b:Body) {
  const palm=ratio(a.samples.palm,b.samples.palm);
  const width=ratio(a.samples.width,b.samples.width,palm);
  const finger=ratio(a.samples.finger,b.samples.finger,palm);
  const foot=ratio(a.samples.foot,b.samples.foot);
  const {shape}=a;
  const zero=shape.world(new Vector3()),v=new Vector3(),p=new Vector3(),q=new Vector3();
  function apply(part:Part,index:number,rest:Vector3,delta:Vector3) {
    const skin=a.slots.get(part);
    if(!skin) return;
    const {ids,weights,bones}=skin;
    let total=0;
    v.set(0,0,0);
    for(let i=index*4;i<index*4+4;i++) {
      const w=weights[i];
      if(!w) continue;
      total+=w;
      const id=bones[ids[i]],r=a.byBone.get(id);
      if(!r) continue;
      shape.local(p.copy(rest));
      const digit=r.digits.get(id);
      if(digit) {
        p.sub(digit.origin);
        p.addScaledVector(digit.axis,-p.dot(digit.axis));
        v.addScaledVector(p,(finger-1)*w);
      } else {
        p.sub(r.origin);
        const along=p.dot(r.axis);
        if(r.foot) {
          const ankle=smooth(p.y,-.52*r.origin.y,0);
          v.addScaledVector(r.across,p.dot(r.across)*(foot-1)*w);
          v.addScaledVector(r.axis,along*ankle*(foot-1)*w);
        } else {
          const tip=smooth(along/r.length,.46,.74);
          const size=palm+(finger-palm)*tip;
          v.addScaledVector(r.up,p.dot(r.up)*(size-1)*w);
          // Keep the spread of fingers on rigs with a single shared bone.
          v.addScaledVector(r.across,p.dot(r.across)*(width-1)*(1-.72*tip)*w);
        }
      }
    }
    if(total && v.lengthSq()) delta.add(shape.world(q.copy(v).divideScalar(total)).sub(zero));
  }
  return {ratios:{palm,width,finger,foot},apply};
}
