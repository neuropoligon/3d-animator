import {Box3,Matrix3,Matrix4,Vector3} from 'three';
import {surfaceNormals} from '../components/humanProportions';
import {bakeGround} from './groundIK';
import {checkRig} from './rig';
import {anatomy} from './anatomy';
import {nape} from './nape';
import {addTusks,type TuskData} from './faceTusks';
import {addEars,type EarData} from './earFit';
import {bakeExpressions,type ExpressionPlan} from './expressionFit';
import {faceTransfer} from './faceTransfer';
import {field} from './field';
import {Glb,invalid} from './glb';
import {surface} from './surface';
import {measure,extremities} from './extremities';
import type {Handle} from './weaponGrip';
import {seatGrip} from './gripContact';
import {correctFingers} from './fingers';
import {slitPatches} from './slits';
import {relax} from './relax';

export type Shift={node:number;local:number[];world:number[];bone:number[]};
export type Fit={
  expressions?:ExpressionPlan;
  shell?:EarData;
  tusks?:TuskData;
  face?:{landmarks:number;samples:number;layered:boolean}; demo?:boolean; grip?:boolean; model:ArrayBuffer; shifts:Shift[]; key:string; clips:string[];
  size:number[]; bones:number; fingers:number; patches:number; creases:number;ratios:ReturnType<typeof extremities>['ratios']; first:number; folds:number; vertices:number; a:number[]; b:number[];
};

//#GPT: express the rest offset in joint space for non-identity mesh bind transforms (FBX).
function joints(glb:Glb,move:(p:Vector3,joint:boolean,id:number)=>Vector3) {
  const all=new Map<number,Vector3>();
  const get=(i:number)=>new Vector3().setFromMatrixPosition(glb.world[i]);
  for(const skin of glb.doc.skins??[]) for(const id of skin.joints) {
    if(!glb.world[id] || glb.doc.nodes[id].matrix) invalid();
    all.set(id,move(get(id),true,id).sub(get(id)));
  }
  // A grip marker follows the palm through a change in hand span.
  for(const [id,n] of glb.doc.nodes.entries()) {
    if(n.extras?.sf3dGrip && glb.world[id]) all.set(id,move(get(id),true,id).sub(get(id)));
  }
  const shifts:Shift[]=[];
  for(const [node,world] of all) {
    let parent=glb.parent[node];
    const inverse=parent<0?new Matrix4():glb.world[parent].clone().invert();
    while(parent>=0 && !all.has(parent)) parent=glb.parent[parent];
    const d=world.clone().sub(all.get(parent)??new Vector3());
    const local=d.applyMatrix4(inverse).sub(new Vector3().setFromMatrixPosition(inverse));
    const bone=world.clone().applyMatrix3(new Matrix3().setFromMatrix4(glb.world[node]).invert());
    shifts.push({node,world:world.toArray(),bone:bone.toArray(),local:local.toArray()});
  }
  return shifts;
}

//#GPT: preserve the channel stride of existing expression animations when a
// new morph is appended. Cubic tangents must keep a zero on the extra channel.
function extendWeights(glb:Glb) {
  for(const clip of glb.doc.animations??[]) for(const channel of clip.channels) {
    if(channel.target.path!=='weights') continue;
    const mesh=glb.doc.meshes[glb.doc.nodes[channel.target.node].mesh];
    const stride=mesh.weights.length-1, s=clip.samplers[channel.sampler];
    const old=glb.read(s.output,1);
    if(!stride || old.length%stride) invalid();
    const out=new Float32Array(old.length+old.length/stride);
    for(let i=0;i<old.length;i+=stride) out.set(old.subarray(i,i+stride),i+i/stride);
    channel.sampler=clip.samplers.push({...s,output:glb.append(out,1)})-1;
  }
}

//#GPT: fit every visible part through one field. No asset names, fixed vertex
// indices, joint conventions or textures from B are used for registration.
//#GPT: keep face transfer opt-in for body-only fits and unsupported heads.
export function convert(source:ArrayBuffer,target:ArrayBuffer,transfer=false):Fit {
  const glb=new Glb(source),doc=glb.doc;
  const goal=new Glb(target);
  function analyse(model:Glb,side:string) {
    try {
      const rig=checkRig(model),parts=model.parts();
      return {parts,shape:anatomy(parts,rig)};
    } catch(e) {throw Error(side+'_'+(e instanceof Error?e.message:'format'));}
  }
  const {parts,shape:a}=analyse(glb,'a'),{parts:other,shape:b}=analyse(goal,'b');
  const refine=surface(other,a,b);
  const move=field(a,b);
  const same=parts.length===other.length && parts.every((p,i)=>p.points.length===other[i].points.length &&
    p.points.every((v,k)=>v===other[i].points[k]));
  let face:ReturnType<typeof faceTransfer>|undefined;
  if(transfer && !same) {
    try {face=faceTransfer(source,target,parts,other,a,b,glb,goal);}
    catch(e) {console.warn('SF3D face transfer',e);throw Error('features');}
  }
  const ends=extremities(measure(glb,a,parts),measure(goal,b,other));
  const shift=face?.shift;
  const shifts=joints(glb,same?p=>p:shift?(p,_,id)=>shift(p,move(p.clone(),true),id):move);
  const warp=same?{move}:nape(parts,other,a,b,move);
  const box=new Box3(),point=new Vector3();
  let key='SF3D_Fit',suffix=1;
  while(doc.meshes.some((m:any)=>m.extras?.targetNames?.includes(key))) key='SF3D_Fit_'+suffix++;
  let first=0,folds=0,vertices=0,creases=0;
  const skin=parts.reduce((best,p)=>p.points.length>best.points.length?p:best);
  const offsets=new Map(shifts.map(s=>[s.node,new Vector3().fromArray(s.world)]));
  let patches=0,fingers=0;
  for(const part of parts) {
    const mesh=doc.meshes[part.mesh],pr=mesh.primitives[part.part];
    const {result,first:start,folds:failed,shade,sharp}=same?{result:new Float32Array(part.points.length),first:0,folds:0,shade:null,sharp:0}:
      relax(part,warp,a,refine,ends,face);
    creases+=sharp;
    if(result.some(v=>!Number.isFinite(v))) invalid();
    vertices+=result.length/3;first+=start;folds+=failed;
    const position=glb.read(pr.attributes.POSITION,3);
    const normals=surfaceNormals(position,part.indices);
    for(let i=0;i<result.length;i++) position[i]+=result[i];
    for(let i=0;i<position.length;i+=3) box.expandByPoint(point.fromArray(position,i).applyMatrix4(part.matrix));
    fingers+=correctFingers(glb,part,position,offsets);
    const dst=surfaceNormals(position,part.indices);
    for(let i=0;i<result.length;i++) dst[i]-=normals[i];
    if(pr.attributes.NORMAL===undefined) pr.attributes.NORMAL=glb.append(normals);
    if(shade) {
      const base=glb.read(pr.attributes.NORMAL,3);
      for(let j=0;j<result.length;j+=3) {
        const f=point.fromArray(shade,j).length();
        if(!f) continue;
        for(let k=j;k<j+3;k++) dst[k]=(1-f)*dst[k]+shade[k]-f*base[k];
      }
    }
    if(part===skin && !same) {
      const fill=slitPatches(part,a);
      if(fill.closed) {
        const joined=new Uint32Array(part.indices.length+fill.patches.length);
        joined.set(part.indices);joined.set(fill.patches,part.indices.length);
        pr.indices=glb.append(joined,1);
        patches+=fill.closed;
      }
    }
    pr.targets??=[];
    if(!part.part) {
      mesh.extras??={};
      const count=pr.targets.length;
      mesh.extras.targetNames??=Array.from({length:count},(_,i)=>String(i));
      mesh.weights??=Array(count).fill(0);
      if(mesh.weights.length!==count || mesh.extras.targetNames.length!==count) invalid();
      mesh.weights.push(0);mesh.extras.targetNames.push(key);
    }
    if(pr.targets.length!==mesh.weights.length-1) invalid();
    pr.targets.push({POSITION:glb.append(result,3,true),NORMAL:glb.append(dst)});
  }
  for(const [i,n] of doc.nodes.entries()) if(n.weights && glb.world[i]) n.weights.push(0);
  extendWeights(glb);
  const shell=face?.shell;
  if(shell)addEars(glb,shell,key);
  const tusks=face?.tusks;
  if(tusks)addTusks(glb,tusks,key);
  const stats=(m:typeof a)=>[m.height,m.half*2,m.join,m.pit,m.armAngle*180/Math.PI];
  const expressions=face?.expressive?.plan;
  if(expressions)doc.extras={...doc.extras,sf3dExpressions:{...expressions,key}};
  return {expressions,shell,tusks,face:face && {landmarks:face.landmarks,samples:face.samples,layered:face.layered},demo:doc.animations?.some((c:any)=>c.extras?.sf3dDemo),grip:!!doc.extras?.sf3dHands && doc.animations?.some((c:any)=>c.name==='Grip'&&c.extras?.sf3dPose),model:glb.pack(),key,shifts,bones:shifts.filter(s=>!doc.nodes[s.node].extras?.sf3dGrip).length,fingers,patches,creases,ratios:ends.ratios,size:box.getSize(point).toArray(),first,folds,vertices,a:stats(a),b:stats(b),
    clips:(doc.animations??[]).map((clip:any,i:number)=>clip.name||String(i+1))};
}

//#GPT: a standalone morph has no live joint solver. Correct the clips
// for its neutral bind pose without removing the adjustable shape.
export function morphFile(fit:Fit) {
  if(!fit.demo) return fit.model;
  const g=new Glb(fit.model);
  bakeGround(g,g,fit.shifts,0);
  return g.pack();
}

//#GPT: export a pose-ready copy with the selected shape baked into the rest
// positions, inverse binds and every translated key. Preserve existing morphs.
export function bake(source:ArrayBuffer,fit:Fit,t:number,handle?:Handle) {
  if(!t && !fit.demo && !fit.fingers && !handle) return source;
  const glb=new Glb(source),extra=new Glb(fit.model);
  for(const part of glb.parts()) {
    const pr=glb.doc.meshes[part.mesh].primitives[part.part];
    const other=extra.doc.meshes[part.mesh].primitives[part.part];
    // The preview and every baked amount use the same corrected skin.
    if(other.attributes.WEIGHTS_0!==pr.attributes.WEIGHTS_0) {
      pr.attributes.JOINTS_0=glb.append(new Uint16Array(extra.components(other.attributes.JOINTS_0)),4);
      pr.attributes.WEIGHTS_0=glb.append(extra.components(other.attributes.WEIGHTS_0),4);
    }
    if(!t) continue;
    if(other.indices!==pr.indices) pr.indices=glb.append(extra.read(other.indices,1,true),1);
    const delta=other.targets.at(-1);
    for(const k of ['NORMAL','POSITION']) {
      const out=pr.attributes[k]===undefined?extra.read(other.attributes[k],3):glb.read(pr.attributes[k],3);
      const change=extra.read(delta[k],3);
      for(let i=0;i<out.length;i++) out[i]+=t*change[i];
      if(k==='NORMAL') {
        const v=new Vector3();
        for(let i=0;i<out.length;i+=3) v.fromArray(out,i).normalize().toArray(out,i);
      }
      pr.attributes[k]=glb.append(out,3,k==='POSITION');
    }
  }
  if(!t) {
    if(fit.demo) bakeGround(glb,extra,fit.shifts,0);
    return handle?seatGrip(glb.pack(),handle):glb.pack();
  }
  if(fit.expressions)bakeExpressions(glb,fit.expressions,t);
  if(fit.shell)addEars(glb,fit.shell,fit.key,t);
  if(fit.tusks)addTusks(glb,fit.tusks,fit.key,t);
  const shifts=new Map(fit.shifts.map(s=>[s.node,s]));
  for(const {node,local} of fit.shifts) {
    const n=glb.doc.nodes[node];
    n.translation=local.map((x,i)=>x*t+(n.translation?.[i]??0));
  }
  for(const skin of glb.doc.skins??[]) {
    const inv=glb.read(skin.inverseBindMatrices,16);
    skin.joints.forEach((id:number,i:number)=>{
      const d=new Vector3().fromArray(shifts.get(id)!.bone).multiplyScalar(-t);
      new Matrix4().fromArray(inv,16*i).premultiply(new Matrix4().makeTranslation(d)).toArray(inv,16*i);
    });
    skin.inverseBindMatrices=glb.append(inv,16);
  }
  for(const clip of glb.doc.animations??[]) for(const c of clip.channels) {
    const shift=shifts.get(c.target.node);
    if(!shift || c.target.path!=='translation') continue;
    const s=clip.samplers[c.sampler], values=glb.read(s.output,3);
    const cubic=s.interpolation==='CUBICSPLINE';
    for(let i=cubic?3:0;i<values.length;i+=cubic?9:3)
      for(let j=0;j<3;j++) values[i+j]+=shift.local[j]*t;
    c.sampler=clip.samplers.push({...s,output:glb.append(values)})-1;
  }
  if(fit.demo) bakeGround(glb,extra,fit.shifts,t);
  return glb.doc.extras?.sf3dHands?seatGrip(glb.pack(),handle):glb.pack();
}
