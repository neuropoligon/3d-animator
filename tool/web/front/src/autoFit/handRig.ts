import {Matrix4,Vector3} from 'three';
import {Glb} from './glb';
import {seatGrip} from './gripContact';
import {checkRig} from './rig';
import {anatomy} from './anatomy';
import {layout,names,paint,splitThumb} from './handLayout';
import {handClips,type RigHand} from './handClips';

//#GPT: upgrade the reduced Mixamo hand in a private GLB. Keep wrist IDs,
// existing animated node references and all non-hand weights intact.
export function completeHands(bytes:ArrayBuffer):ArrayBuffer {
  const g=new Glb(bytes),doc=g.doc,nodes=doc.nodes;
  if(doc.skins?.length!==1 || doc.extras?.sf3dHands) return bytes;
  const skin=doc.skins[0],bones:number[]=skin.joints;
  if(!bones.some(id=>/^mixamorig\d*:?(Right|Left)Hand$/i.test(nodes[id].name))) return bytes;
  const parts=g.parts(),main=parts.reduce((a,b)=>a.points.length>b.points.length?a:b);
  const a=anatomy(parts,checkRig(g));
  const attr=doc.meshes[main.mesh].primitives[main.part].attributes;
  if(attr.JOINTS_1!==undefined || !nodes.some((n:any)=>n.skin===0 && n.mesh===main.mesh)) return bytes;
  const indices=new Uint16Array(g.components(attr.JOINTS_0)),weights=g.components(attr.WEIGHTS_0);
  const descriptor=doc.accessors[attr.WEIGHTS_0];
  if(descriptor.normalized) {
    const factor=descriptor.componentType===5121?255:65535;
    for(let i=0;i<weights.length;i++) weights[i]/=factor;
  }
  const hands:RigHand[]=[];
  const old=g.read(skin.inverseBindMatrices,16);
  const updated=new Set<number>();
  for(const s of a.frame.sides) {
    const wrist=s.hand,hand=nodes[wrist];
    const match=/^(mixamorig\d*:?)(Right|Left)Hand$/i.exec(hand.name);
    if(!match) continue;
    const prefix=hand.name,side=match[2];
    const search=(finger:string,index:number)=>nodes.findIndex((n:any)=>n.name===prefix+finger+index);
    const present=names.filter(name=>search(name,1)>=0);
    if(present.length>=5 || present.some(name=>![1,2,3].every(k=>bones.includes(search(name,k))))) continue;
    if(names.some(f=>[1,2,3].some(k=>{
      const id=search(f,k);
      return id>=0 && (!present.includes(f) || nodes[id].matrix ||
        g.parent[id]!== (k===1?wrist:search(f,k-1)));
    }))) continue;
    if((hand.children??[]).some((i:number)=>!present.some(f=>search(f,1)===i))) continue;
    const original=new Set([wrist,...present.flatMap(f=>[1,2,3].map(k=>search(f,k)))]);
    if((doc.animations??[]).some((c:any)=>c.channels.some((ch:any)=>original.has(ch.target.node)
      && ch.target.node!==wrist && ch.target.path!=='rotation'))) continue;
    const origin=new Vector3().setFromMatrixPosition(g.world[wrist]);
    const world0=a.world(new Vector3());
    const sign=Math.sign(a.local(origin.clone()).x);
    const x=a.world(new Vector3(sign*Math.cos(a.armAngle),-Math.sin(a.armAngle),0)).sub(world0).normalize();
    const z=a.world(new Vector3(0,0,1)).sub(world0).normalize();
    const y=z.clone().cross(x).multiplyScalar(sign);
    const basis=new Matrix4().makeBasis(x,y,z);
    const palm=bones.indexOf(wrist);
    const points=new Map<number,Vector3>();
    let span=0;
    for(let i=0;i<indices.length;i+=4) {
      let own=0;
      for(let j=i;j<i+4;j++) if(original.has(bones[indices[j]])) own+=weights[j];
      if(own<.5) continue;
      const v=new Vector3().fromArray(main.points,i/4*3).sub(origin);
      const p=new Vector3(v.dot(x),v.dot(y),v.dot(z));
      span=Math.max(span,p.x);
      points.set(i,p);
    }
    if(span<a.height*.045 || span>a.height*.28) continue;
    const unique=new Map<string,Vector3>();
    points.forEach(p=>{p.divideScalar(span);unique.set(p.toArray().join(),p);});
    const plan=layout([...unique.values()]);
    if(!plan) continue;
    const world=(v:Vector3)=>v.clone().applyMatrix4(basis).multiplyScalar(span).add(origin);
    const ids:number[][]=[];
    for(const [f,name] of names.entries()) {
      let parent=wrist;
      const chain:number[]=[];
      for(let k=0;k<3;k++) {
        let id=search(name,k+1);
        if(id<0) {
          id=nodes.push({name:prefix+name+(k+1)})-1;
          (nodes[parent].children??=[]).push(id);
          bones.push(id);
          g.parent[id]=parent;
        }
        const pos=world(plan.lines[f][k]),n=nodes[id];
        n.translation=pos.clone().applyMatrix4(g.world[parent].clone().invert()).toArray();
        g.world[id]=(g.world[id]??g.world[parent].clone()).setPosition(pos);
        n.extras={...n.extras,sf3dDigit:true};
        updated.add(id);chain.push(id);
        parent=id;
      }
      ids.push(chain);
      const tip=search(name,4);
      if(tip>=0 && g.parent[tip]===parent) {
        const pos=world(plan.lines[f][3]);
        nodes[tip].translation=pos.clone().applyMatrix4(g.world[parent].clone().invert()).toArray();
        g.world[tip].setPosition(pos);updated.add(tip);
      }
    }
    const lookup=[palm,...ids.flat().map(id=>bones.indexOf(id))];
    const thumb=splitThumb(points,main.indices,plan);
    for(const [i,p] of points) {
      if(p.x<.065) continue;
      const w=paint(p,plan,thumb(i));
      let keep=0;
      const next=new Map<number,number>();
      for(let j=i;j<i+4;j++) {
        if(!weights[j]) continue;
        if(original.has(bones[indices[j]]) || (p.x>.23 && weights[j]<.025 && bones[indices[j]]===s.elbow)) keep+=weights[j];
        else next.set(indices[j],weights[j]);
      }
      w.forEach((v,j)=>{if(v>0) next.set(lookup[j],v*keep);});
      const row=[...next].sort((a,b)=>b[1]-a[1]).slice(0,4);
      const total=row.reduce((n,x)=>n+x[1],0);
      for(let j=0;j<4;j++) {
        indices[i+j]=row[j]?.[0]??0;weights[i+j]=(row[j]?.[1]??0)/total;
      }
    }
    const center=(plan.centers[0]+plan.centers[3])*.5;
    const handle=world(new Vector3(.427,-.185,center));
    const local=g.world[wrist].clone().invert();
    const socket=nodes.push({name:'SF3D_Grip_'+side,translation:handle.clone().applyMatrix4(local).toArray(),
      extras:{sf3dGrip:true,radius:span*.071,localRadius:span*.071*local.getMaxScaleOnAxis(),axis:z.clone().transformDirection(local).toArray()}})-1;
    (hand.children??=[]).push(socket);
    hands.push({layout:plan,ids,basis,side,wrist});
  }
  if(!hands.length) return bytes;
  const inv=new Float32Array(bones.length*16);
  inv.set(old);
  bones.forEach((id,i)=>{
    if(updated.has(id)) g.world[id].clone().invert().multiply(main.matrix).toArray(inv,16*i);
  });
  skin.inverseBindMatrices=g.append(inv,16);
  attr.JOINTS_0=g.append(indices,4);attr.WEIGHTS_0=g.append(weights,4);
  doc.extras={...doc.extras,sf3dHands:hands.map(h=>h.side)};
  handClips(g,hands);
  return seatGrip(g.pack());
}
