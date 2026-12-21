import {Matrix4,Quaternion,Vector3} from 'three';
import {Glb} from './glb';
import {seatGrip} from './gripContact';
import {measureHandle} from './weaponGrip';
import {arm,constrain,frame,pos,rot,solve,target,V} from './armIK';
import {brace,equip,stages} from './ikEquipment';

export type Action='SpearWalk'|'SpearThrust'|'BowDraw';
const rear=.237;
const ease=(t:number)=>t<=0?0:t>=1?1:t*t*(3-2*t);
const y=V(0,1,0),z=V(0,0,1);
type Track={node:number;path:string;data:Float32Array;width:number};

//#GPT: sample the source walk in model space. Solve the arms again at
// each sample, including when a shoulder rises or turns with the torso.
function locomotion(g:Glb) {
  const walk=g.doc.animations.find((a:any)=>a.name==='Walk');
  if(!walk) return [];
  return walk.channels.flatMap((c:any)=>{
    const {node,path}=c.target,s=walk.samplers[c.sampler];
    if(!['translation','rotation'].includes(path) || g.doc.nodes[node].extras?.sf3dDigit ||
      ![undefined,'LINEAR'].includes(s.interpolation)) return [];
    const times=g.read(s.input,1),w=path==='rotation'?4:3;
    const values=g.read(s.output,w);
    if(times.length<2) return [];
    return [(u:number)=>{
      let k=0;
      const t=u*times[times.length-1];
      while(k+2<times.length && t>times[k+1]) k++;
      const h=Math.max(0,Math.min(1,(t-times[k])/(times[k+1]-times[k])));
      const v=w===4?new Quaternion().fromArray(values,k*w).slerp(new Quaternion().fromArray(values,k*w+w),h):
        V().fromArray(values,k*w).lerp(V().fromArray(values,k*w+w),h);
      return {node,path,v};
    }];
  });
}

//#GPT: both grips are offsets on the same rigid shaft. Bow contact and
// draw morph weights use the same length and the bow's local +Y axis.
function motion(g:Glb,prop:number,action:Action,maxDraw:number,spacing:number) {
  const doc=g.doc,nodes=doc.nodes,L=arm(g,'Left'),R=arm(g,'Right');
  const bow=action==='BowDraw',walk=action==='SpearWalk';
  const gait=walk?locomotion(g):[];
  const duration=walk?1.12:bow?3.6:2.4;
  const count=Math.ceil(duration*(walk?96:48))+1;
  const keys=new Map<string,Track>();
  const add=(node:number,path:string,v:number[],i:number)=>{
    const key=node+path;
    if(!keys.has(key)) keys.set(key,{node,path,data:new Float32Array(count*v.length),width:v.length});
    const {data,width}=keys.get(key)!;
    if(i>0 && path==='rotation' && v.reduce((sum,n,k)=>sum+n*data[(i-1)*width+k],0)<0) v=v.map(x=>-x);
    data.set(v,i*width);
  };
  const lookup=(key:string)=>nodes.findIndex((n:any)=>n.name?.endsWith(key));
  const head=lookup('Head'),neck=lookup('Neck'),chest=lookup('Spine2'),hips=lookup('Hips');
  const grip=doc.animations.find((a:any)=>a.name==='Grip'&&a.extras?.sf3dPose);
  const close=grip.channels.map((c:any)=>({id:c.target.node,
    q:new Quaternion().fromArray(g.read(grip.samplers[c.sampler].output,4),16)}));
  const paths=new Set<number>();
  for(const node of [L.upper,R.upper,head,chest,hips]) for(let i=node;i>=0;i=g.parent[i]) paths.add(i);
  const rest=nodes.map((n:any)=>new Quaternion().fromArray(n.rotation??[0,0,0,1]));
  for(let i=0;i<count;i++) {
    const u=i/(count-1),cycle=u*Math.PI*2;
    const pull=ease((u-.065)/.43)*(1-ease((u-.65)/.3));
    const stab=ease((u-.29)/.19)*(1-ease((u-.55)/.34));
    const load=ease((u-.04)/.21)*(1-ease((u-.3)/.15));
    const angle=bow?.24+.28*pull:walk?.03*Math.sin(cycle):.08+.22*stab-.12*load;
    const rotations=new Map<number,Quaternion>(),translations=new Map<number,Vector3>();
    for(const sample of gait) {
      const {node,path,v}=sample(u);
      if(v instanceof Quaternion) rotations.set(node,v);
      else if(path==='translation') translations.set(node,v);
    }
    const world:Matrix4[]=[];
    const visit=(id:number,parent:Matrix4)=>{
      if(!paths.has(id)) return;
      const n=nodes[id];
      let q=rotations.get(id)??rest[id];
      const p=translations.get(id)??V().fromArray(n.translation??[0,0,0]);
      if(id===chest||id===head||id===neck) {
        const look=bow?.39+.31*pull:walk?.32:.70+.16*stab;
        const a=id===chest?-angle:(look+angle)*(id===neck?.45:.55);
        const tilt=id===chest?(bow?-.03:.18*stab-.07*load):id===head?-.07*stab:0;
        const base=rot(parent);
        q=base.clone().invert().multiply(new Quaternion().setFromAxisAngle(y,a))
          .multiply(new Quaternion().setFromAxisAngle(V(1,0,0),tilt)).multiply(base).multiply(q);
        rotations.set(id,q);
      }
      const m=n.matrix?new Matrix4().fromArray(n.matrix):new Matrix4().compose(p,q,V().fromArray(n.scale??[1,1,1]));
      world[id]=parent.clone().multiply(m);
      for(const child of n.children??[])visit(child,world[id]);
    };
    for(const root of doc.scenes[doc.scene??0].nodes) visit(root,new Matrix4());
    const mid=pos(world[L.upper]).lerp(pos(world[R.upper]),.5);
    const reach=Math.min(L.length,R.length);
    const pair=[];
    if(bow) {
      const aim=V(.37+.28*pull,-.32*(1-pull),.93-.17*pull).normalize();
      const up=y.clone().addScaledVector(aim,-aim.y).normalize();
      const contact=mid.clone().add(V(.048-.109*pull,-.045+.145*pull,.395-.176*pull));
      const draw=.165+pull*(maxDraw-.165);
      pair.push(target(R,world,frame(aim.clone().negate(),up),contact,V(-1,-.69+.99*pull,-.25)));
      pair.push(target(L,world,frame(aim,up),contact.clone().addScaledVector(aim,draw),V(.7,-1,-.4)));
      const v=stages*(draw-brace)/(maxDraw-brace);
      add(prop,'weights',Array.from({length:stages},(_,j)=>Math.max(0,1-Math.abs(j+1-v))),i);
    } else {
      const swing=walk?Math.sin(cycle):0;
      const dir=V(1.68-.45*stab+.05*swing,.42-.33*stab+.05*swing,1).normalize();
      const rearPoint=mid.add(V(-.41+.062*stab,-.166+.055*stab+.018*swing,
        .185+reach*(.20+.28*stab-.085*load)+.023*swing));
      const front=rearPoint.clone().addScaledVector(dir,spacing);
      pair.push(target(R,world,frame(V(.6,-.65,-1),dir),rearPoint,V(-.12,-.7,-1)));
      pair.push(target(L,world,frame(V(-.78,.11,.62),dir),front,V(.82,-1,-.23)));
    }
    constrain(pair);
    for(const t of pair) solve(t,(id,q)=>rotations.set(id,q));
    for(const {id,q} of close) rotations.set(id,q);
    rotations.forEach((v,id)=>add(id,'rotation',v.clone().normalize().toArray(),i));
    translations.forEach((v,id)=>add(id,'translation',v.toArray(),i));
  }
  const time=g.append(Float32Array.from({length:count},(_,i)=>duration*i/(count-1)),1,true);
  const samplers=[],channels=[];
  for(const {node,path,width,data} of keys.values()) {
    const output=g.append(data,path==='weights'?1:width);
    channels.push({target:{node,path},sampler:samplers.push({input:time,output})-1});
  }
  return {name:action,channels,samplers,extras:{sf3dIK:true}};
}

//#GPT: a separate equipped export keeps the original unarmed clips intact.
export function twoHand(bytes:ArrayBuffer,asset:ArrayBuffer,kind:'spear'|'bow') {
  const bow=kind==='bow';
  const source=new Glb(bytes);
  const spacing=Math.min(.55,arm(source,'Left').length*.88);
  const right=bow?{...measureHandle(asset,kind),side:'Right' as const,radius:.006,
    sections:Array(19).fill(.006)}:measureHandle(asset,kind,-rear);
  const left={...measureHandle(asset,kind,bow?0:spacing-rear),side:'Left' as const};
  const first=seatGrip(bytes,right,0,true);
  const g=new Glb(seatGrip(first,left,0,true));
  const L=arm(g,'Left'),R=arm(g,'Right');
  const main=bow?L:R;
  const e=g.doc.nodes[main.socket].extras;
  if(bow) e.orientation=new Quaternion().fromArray(e.orientation)
    .multiply(new Quaternion().setFromAxisAngle(z,-Math.PI/2)).toArray();
  const aim=V(.65,0,.76).normalize();
  const shoulder=pos(g.world[L.upper]).sub(pos(g.world[R.upper])).multiplyScalar(.5).applyAxisAngle(y,-.52);
  const base=V(-.061,.10,.219).sub(shoulder).sub(L.offset.clone().applyQuaternion(frame(aim,y)));
  const along=base.dot(aim);
  const draw=bow?Math.min(1.08,Math.sqrt(Math.max(.04,(L.length*.975)**2-base.lengthSq()+along*along))-along):0;
  const prop=equip(g,new Glb(asset),main.socket,draw,bow?0:rear);
  const actions:Action[]=bow?['BowDraw']:['SpearThrust'];
  if(!bow && locomotion(g).length) actions.push('SpearWalk');
  g.doc.animations=actions.map(a=>motion(g,prop,a,draw,spacing));
  g.doc.extras.sf3dIK={kind,draw,spacing:bow?0:spacing,rear:bow?0:rear,actions};
  g.doc.nodes[prop].extras={...g.doc.extras.sf3dIK,brace};
  return {model:g.pack(),actions};
}
