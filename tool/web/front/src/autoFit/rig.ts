import {Vector3} from 'three';
import type {Glb} from './glb';

const roles=['arm','elbow','hand','hip','knee','foot'] as const;
type Role=typeof roles[number];
type Chain=Record<Role,number>;
export type Frame=Record<Role,Vector3>&{head:Vector3;sides:Chain[]};

//#GPT: match joint roles, not bone indices. Ignore twist/roll helpers between
// the articulations. Allow Mixamo namespaces, Blender .L/.R, UE and HM08.
function role(name:string) {
  const cleaned=name.toLowerCase().split(':').pop()!.replace(/^mixamorig\d*/,'');
  const right=/right|[._ -]r$|^r[._ -]/.test(cleaned);
  const left=/left|[._ -]l$|^l[._ -]/.test(cleaned);
  if(!left && !right) return;
  const stem=cleaned.replace(/right|left|[._ -][lr]$|^[lr][._ -]/g,'').replace(/[._ -]/g,'').replace(/^(def|bip0*1)/,'').replace(/0?1$/,'');
  const names:Record<string,Role>={
    arm:'arm',upperarm:'arm',humerus:'arm',forearm:'elbow',lowerarm:'elbow',elbow:'elbow',
    hand:'hand',wrist:'hand',thigh:'hip',upleg:'hip',upperleg:'hip',hip:'hip',
    knee:'knee',leg:'knee',lowerleg:'knee',calf:'knee',shin:'knee',foot:'foot',ankle:'foot'
  };
  if(Object.hasOwn(names,stem)) return {side:left?0:1,key:names[stem]};
}

function below(glb:Glb,node:number,ancestor:number) {
  for(let i=glb.parent[node];i>=0;i=glb.parent[i]) if(i===ancestor) return true;
  return false;
}

//#GPT: require the primary triangle surface to be bound to the rig. A detached
// armature, empty weights or a skin belonging only to an accessory is insufficient.
export function checkRig(glb:Glb) {
  const doc=glb.doc;
  let main:any, largest=0;
  for(const [i,node] of doc.nodes.entries()) {
    if(node.mesh===undefined || !glb.world[i]) continue;
    for(const p of doc.meshes[node.mesh].primitives) {
      const count=doc.accessors[p.attributes.POSITION].count;
      if(count>largest) {largest=count;main={p,node};}
    }
  }
  const skin=doc.skins?.[main?.node.skin];
  if(!skin?.joints?.length) throw Error('rig');
  const att=main.p.attributes;
  if(att.JOINTS_0===undefined || att.WEIGHTS_0===undefined || skin.inverseBindMatrices===undefined) throw Error('skin');
  const joints=glb.components(att.JOINTS_0),weights=glb.components(att.WEIGHTS_0);
  if(joints.length!==largest*4 || weights.length!==joints.length) throw Error('skin');
  const used=new Set<number>();
  for(let j=0;j<weights.length;j++) if(weights[j]>0) {
    const node=skin.joints[joints[j]];
    if(node===undefined || !glb.world[node]) throw Error('skin');
    used.add(node);
  }
  if(used.size<7) throw Error('skin');
  const sides:Chain[]=[{} as Chain,{} as Chain];
  let head=-1;
  for(const i of skin.joints) {
    const name=doc.nodes[i].name??'';
    const match=role(name);
    if(match) sides[match.side][match.key]??=i;
    if(/(^|:|mixamorig\d*|[._ -])head(0?1)?$/i.test(name)) head=i;
  }
  if(head<0) throw Error('chain');
  for(const s of sides) {
    if(roles.some(k=>!glb.world[s[k]]) || !below(glb,s.elbow,s.arm) || !below(glb,s.hand,s.elbow)
      || !below(glb,s.knee,s.hip) || !below(glb,s.foot,s.knee)) throw Error('chain');
    for(const start of [s.arm,s.hip]) {
      if(![...used].some(i=>i===start || below(glb,i,start))) throw Error('skin');
    }
  }
  const position=(id:number)=>new Vector3().setFromMatrixPosition(glb.world[id]);
  return (local:(v:Vector3)=>Vector3)=>{
    const frame={head:local(position(head)),sides} as Frame;
    for(const k of roles) {
      const a=local(position(sides[0][k])),b=local(position(sides[1][k]));
      if(a.x*b.x>=0 || Math.abs(a.y-b.y)>.13) throw Error('pose');
      a.x=Math.abs(a.x);b.x=Math.abs(b.x);
      frame[k]=a.lerp(b,.5);
    }
    const {arm,elbow,hand,hip,knee,foot}=frame;
    if(!(frame.head.y>hip.y && arm.y>hip.y && hand.x>elbow.x && elbow.x>arm.x &&
      knee.y>foot.y && hip.y>knee.y && foot.y<.24 && arm.y<1.01 && frame.head.y<1.05)) throw Error('pose');
    return frame;
  };
}
