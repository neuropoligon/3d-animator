import {Vector3} from 'three';
import type {faceMap} from './faceMap';
import type {Glb,Part} from './glb';
import {smooth,type Anatomy} from './anatomy';

type Landmarks=ReturnType<typeof faceMap>;
export type ExpressionPlan={scale:number;meshes:number[]};
const interior=/^(?:Eye_[LR]|MouthCavity|(?:Teeth|Gum)_(?:Lower|Upper)|Tongue)$/i;
const expression=/^(?:jawOpen|jawExpress|eye(?:Blink|Squint|Wide)|mouth|brow|cheek|noseSneer)/;

//#GPT: use the same expression names when driving the live fit and baking a pose.
export function expressionKeys(names:string[]) {
  return names.map((name,i)=>expression.test(name)?i:-1).filter(i=>i>=0);
}

//#GPT: preserve the clearances of a cut mouth and independent eyes when
// the reference is a closed skin. Fit their shared frame from paired landmarks.
export function expressionFit(g:Glb,input:Part,from:Landmarks,to:Landmarks,a:Anatomy,b:Anatomy){
  const names:string[]=g.doc.meshes[input.mesh].extras?.targetNames??[];
  if(from.head.sockets.length!==2||to.head.sockets.length||!names.includes('jawOpen')||
    !names.includes('eyeBlinkLeft')||!names.includes('eyeBlinkRight'))return;
  const attached=new Set<number>();
  for(const [i,m] of g.doc.meshes.entries())if(interior.test(m.name))attached.add(i);
  if(![...attached].some(i=>/^Teeth_Lower$/i.test(g.doc.meshes[i].name)))return;
  const anchors=(map:Landmarks,s:Anatomy)=>{
    const at=(name:string)=>s.local(new Vector3(...map.marks.find(m=>m.name===name)!.xyz));
    const left=at('L.eye.center'),right=at('R.eye.center');
    const l=at('L.lip.corner'),r=at('R.lip.corner');
    const eye=left.clone().lerp(right,.5),lip=l.clone().lerp(r,.5);
    return {eye,lip,span:left.distanceTo(right),mouth:l.distanceTo(r),height:eye.y-lip.y};
  };
  const src=anchors(from,a),dst=anchors(to,b);
  const scale=.5*dst.height/src.height+.25*(dst.span/src.span+dst.mouth/src.mouth);
  if(!(scale>.55&&scale<1.6))return;
  const origin=src.eye.clone().lerp(src.lip,.5),goal=dst.eye.clone().lerp(dst.lip,.5);
  const plan:ExpressionPlan={scale,meshes:[input.mesh,...attached]};
  const p=new Vector3(),target=new Vector3();
  // Give the orbital rims, lips, internal parts and their pivots the same
  // similarity transform. Fall off toward the temples, ears and nape.
  function move(point:Vector3,result:Vector3,whole:boolean){
    a.local(p.copy(point));
    const x=Math.abs(p.x-origin.x)/src.span,y=(p.y-src.eye.y)/src.height,z=(p.z-src.lip.z)/src.span;
    const weight=whole?1:(1-smooth(x,.83,1.36))*(1-smooth(y,.47,1.31))*
      smooth(y,-2.27,-1.79)*smooth(z,-1.59,-1.02);
    if(!weight)return result;
    target.copy(p).sub(origin).multiplyScalar(scale).add(goal);
    return result.lerp(a.world(target),weight);
  }
  function apply(part:Part,rest:Vector3[],d:Vector3[]){
    const pr=g.doc.meshes[part.mesh].primitives[part.part];
    const rigid=attached.has(part.mesh)||/^(lip_inner|eyelid_skin|eyelid_rim)$/.test(g.doc.materials?.[pr.material]?.name);
    if(!rigid&&part.mesh!==input.mesh)return;
    const v=new Vector3();
    for(let i=0;i<rest.length;i++){
      v.addVectors(rest[i],d[i]);
      move(rest[i],v,rigid);
      d[i].subVectors(v,rest[i]);
    }
  }
  return {plan,apply,move};
}


//#GPT: the mixer writes raw weights. Restore them before each update and
// apply the size factor exactly once, including paused and repeated frames.
export function expressionDriver(plan?:ExpressionPlan){
  const entries:{values:number[];index:number;raw:number;written:number}[]=[];
  function bind(mesh:number|undefined,dict:Record<string,number>,values:number[]){
    if(mesh===undefined||!plan?.meshes.includes(mesh))return;
    for(const [name,index] of Object.entries(dict)){
      if(expression.test(name))entries.push({values,index,raw:values[index],written:values[index]});
    }
  }
  function restore(){
    for(const e of entries)if(e.values[e.index]===e.written)e.values[e.index]=e.raw;
  }
  function apply(t:number){
    if(!plan)return;
    const gain=1+(plan.scale-1)*t;
    for(const e of entries){
      e.raw=e.values[e.index];
      e.written=e.raw*gain;
      e.values[e.index]=e.written;
    }
  }
  return {bind,restore,apply};
}

//#GPT: a metre of morph displacement has to follow the scale of the
// expression frame. Normal deltas are directions and stay unscaled.
export function bakeExpressions(g:Glb,plan:ExpressionPlan,t:number){
  const scale=1+(plan.scale-1)*t;
  if(scale===1)return;
  const copied=new Map<number,number>();
  for(const id of plan.meshes){
    const mesh=g.doc.meshes[id];
    for(const k of expressionKeys(mesh.extras?.targetNames??[]))for(const p of mesh.primitives){
      const target=p.targets?.[k],index=target?.POSITION;
      if(index===undefined)continue;
      if(!copied.has(index))copied.set(index,g.scaleDeltas(index,scale));
      target.POSITION=copied.get(index);
    }
  }
}
