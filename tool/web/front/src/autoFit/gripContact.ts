import {Matrix4,Quaternion,Vector3} from 'three';
import {Glb} from './glb';
import {holdMotion,placeHandle,radiusAt,type Handle} from './weaponGrip';
import {names} from './handLayout';

type Sample={p:Vector3;v:Vector3;r:number};
const degrees=Math.PI/180;
function orientation(m:Matrix4) {
  return new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(m));
}

//#GPT: close the generated pose around the actual fitted hand's handle.
// Sweep the proximal joint in the plane normal to the handle. Only the
// generated Grip tracks are edited, never the character's authored clips.
export function seatGrip(bytes:ArrayBuffer,handle?:Handle,pass=0,poseOnly=false):ArrayBuffer {
  const g=new Glb(bytes),doc=g.doc;
  const clip=doc.animations?.find((c:any)=>c.name==='Grip' && c.extras?.sf3dPose);
  if(!clip || !doc.extras?.sf3dHands) return bytes;
  const part=g.parts().reduce((a,b)=>a.points.length>b.points.length?a:b);
  const attr=doc.meshes[part.mesh].primitives[part.part].attributes;
  const joints=g.components(attr.JOINTS_0),weights=g.components(attr.WEIGHTS_0);
  const bones=doc.skins[0].joints;
  const tracks=new Map<number,{values:Float32Array;sampler:any}>();
  for(const ch of clip.channels) {
    const sampler=clip.samplers[ch.sampler];
    tracks.set(ch.target.node,{sampler,values:g.read(sampler.output,4)});
  }
  // A wider grip also opens the middle and distal joints. Measure
  // contact again after this change, before solving the proximal joint.
  if(handle && pass===0) {
    for(const [id,track] of tracks) {
      const n=doc.nodes[id];
      if(!n.name.includes(handle.side+'Hand') || !/(Index|Middle|Ring|Pinky)[23]$/.test(n.name)) continue;
      const socket=doc.nodes.find((s:any)=>s.name==='SF3D_Grip_'+handle.side);
      if(!socket) continue;
      const ratio=handle.radius/socket.extras.radius;
      const factor=Math.min(1.12,Math.max(.78,1-.48*(ratio-1)));
      const rest=new Quaternion().fromArray(n.rotation??[0,0,0,1]);
      for(let k=0;k<track.values.length;k+=4)
        rest.clone().slerp(new Quaternion().fromArray(track.values,k),factor).normalize().toArray(track.values,k);
      track.sampler.output=g.append(track.values,4);
    }
  }
  const posed:Matrix4[]=[],transforms:Matrix4[]=[];
  function pose(id:number,parent:Matrix4) {
    const n=doc.nodes[id],q=tracks.get(id);
    const local=q?new Matrix4().compose(new Vector3().fromArray(n.translation),
      new Quaternion().fromArray(q.values,16),new Vector3().fromArray(n.scale??[1,1,1])):
      g.parent[id]<0?g.world[id]:g.world[g.parent[id]].clone().invert().multiply(g.world[id]);
    posed[id]=parent.clone().multiply(local);
    transforms[id]=posed[id].clone().multiply(g.world[id].clone().invert());
    for(const child of n.children??[]) pose(child,posed[id]);
  }
  for(const id of doc.scenes[doc.scene??0].nodes) pose(id,new Matrix4());
  for(const side of doc.extras.sf3dHands) {
    if(handle && side!==handle.side) continue;
    const socket=doc.nodes.findIndex((n:any)=>n.name==='SF3D_Grip_'+side);
    if(socket<0) continue;
    const wrist=g.parent[socket],prefix=doc.nodes[wrist].name;
    const {axis}=doc.nodes[socket].extras;
    const radius=handle?.radius??doc.nodes[socket].extras.radius;
    const dir=new Vector3().fromArray(axis).transformDirection(g.world[wrist]);
    const center=new Vector3().setFromMatrixPosition(g.world[socket]);
    if(handle) placeHandle(g,socket,handle,dir,center);
    const groups=new Map<number,number>();
    const roots=names.map((name,f)=>{
      for(let k=1;k<=3;k++) {
        const id=doc.nodes.findIndex((n:any)=>n.name===prefix+name+k);
        if(id>=0) groups.set(id,f);
      }
      return doc.nodes.findIndex((n:any)=>n.name===prefix+name+1);
    });
    const data=names.map(()=>[] as Sample[]);
    const tmp=new Vector3(),v=new Vector3(),pt=new Vector3();
    for(let i=0;i<joints.length;i+=4) {
      let f=-1,best=0;
      for(let j=i;j<i+4;j++) {
        const k=groups.get(bones[joints[j]]);
        if(k!==undefined && weights[j]>best) {f=k;best=weights[j];}
      }
      if(f<0 || best<.14) continue;
      const root=roots[f],o=new Vector3().setFromMatrixPosition(g.world[root]);
      pt.fromArray(part.points,3*i/4);
      const p=new Vector3(),delta=new Vector3();
      let amount=0;
      for(let j=i;j<i+4;j++) {
        const id=bones[joints[j]],w=weights[j];
        if(!w) continue;
        tmp.copy(pt).applyMatrix4(transforms[id]);
        p.addScaledVector(tmp,w);
        if(groups.get(id)===f) {delta.addScaledVector(tmp.sub(o),w);amount+=w;}
      }
      p.sub(center);
      if(amount>.3) data[f].push({p,v:delta,r:handle?radiusAt(handle,p.dot(dir)):radius});
    }
    const palm=orientation(g.world[wrist]);
    const lateral=new Vector3().setFromMatrixPosition(g.world[roots[1]]).sub(new Vector3().setFromMatrixPosition(g.world[wrist]));
    const opening=-Math.sign(lateral.cross(new Vector3(0,1,0)).dot(dir))*13*degrees;
    for(const [f,samples] of data.entries()) {
      const track=tracks.get(roots[f]);
      if(!track || samples.length<16) continue;
      const turn=new Quaternion();
      let best=Infinity,angle=0;
      for(let step=-52;step<=52;step++) {
        const candidate=step*.5*degrees;
        turn.setFromAxisAngle(dir,candidate);
        let gap=Infinity;
        for(const s of samples) {
          v.copy(s.v).applyQuaternion(turn).sub(s.v).add(s.p);
          gap=Math.min(gap,v.addScaledVector(dir,-v.dot(dir)).length()-s.r);
        }
        const cost=Math.abs(gap-radius*.045)+(gap<0?-gap*5:0)+radius*.06*Math.abs(candidate);
        if(cost<best) {best=cost;angle=candidate;}
      }
      const localAxis=dir.clone().applyQuaternion(palm.clone().invert());
      const closed=new Quaternion().fromArray(track.values,16);
      for(const [k,t] of [0,0,.24,.74,1,1,.74,.24,0,0].entries()) {
        // Grip starts with the thumb already opposed. Swing it away
        // from the shaft when the palm opens, not through the shaft.
        const q=f===4?closed.clone():new Quaternion().fromArray(track.values,k*4);
        const delta=f===4?angle+opening*(1-t*t):angle*t;
        q.premultiply(turn.setFromAxisAngle(localAxis,delta)).normalize().toArray(track.values,k*4);
      }
      track.sampler.output=g.append(track.values,4);
    }
    if(pass===2 && poseOnly && handle?.name==='bow' && side==='Right') {
      // A thin string can pass between sampled vertices while cutting an
      // edge. Seat the serving against the posed finger pads, in metres.
      for(const id of doc.scenes[doc.scene??0].nodes) pose(id,new Matrix4());
      const skin=new Map<number,Vector3>();
      for(let i=0;i<joints.length;i+=4) {
        pt.fromArray(part.points,3*i/4);
        if(pt.distanceToSquared(center)>.32*.32) continue;
        const p=new Vector3();
        for(let j=i;j<i+4;j++) if(weights[j])
          p.addScaledVector(tmp.copy(pt).applyMatrix4(transforms[bones[joints[j]]]),weights[j]);
        skin.set(i/4,p.sub(center));
      }
      const edges=[];
      for(let i=0;i<part.indices.length;i+=3) for(let j=0;j<3;j++) {
        const a=skin.get(part.indices[i+j]),b=skin.get(part.indices[i+(j+1)%3]);
        if(!a||!b || Math.abs(a.z)>.11 || Math.hypot(a.x,a.y)>.04) continue;
        const dx=b.x-a.x,dy=b.y-a.y;
        edges.push({x:a.x,y:a.y,dx,dy,len:dx*dx+dy*dy+1e-14});
      }
      let offset=0,cost=Infinity;
      for(let k=-22;k<=22;k++) {
        const x=k*.00025;
        let gap=Infinity;
        for(const e of edges) {
          const t=Math.max(0,Math.min(1,((x-e.x)*e.dx-e.y*e.dy)/e.len));
          gap=Math.min(gap,Math.hypot(e.x+t*e.dx-x,e.y+t*e.dy)-.0032);
        }
        const score=Math.abs(gap-.0006)+Math.abs(x)*.04+Math.max(0,-gap)*8;
        if(score<cost) {cost=score;offset=x;}
      }
      center.x+=offset;
      doc.nodes[socket].translation=center.applyMatrix4(g.world[wrist].clone().invert()).toArray();
    }
  }
  // Adjacent fingers share skin at the web. Re-evaluate those vertices
  // with the neighbours already curled before freezing the pose.
  if(handle && pass<2) return seatGrip(g.pack(),handle,pass+1,poseOnly);
  if(handle && !poseOnly) holdMotion(g,clip,handle,part.points,tracks);
  return g.pack();
}
