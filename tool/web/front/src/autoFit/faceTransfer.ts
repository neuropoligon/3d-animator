import {Triangle,Vector3} from 'three';
import {smooth,type Anatomy} from './anatomy';
import {shellSupport,followSurface} from './faceShell';
import {tuskFit} from './faceTusks';
import {earFit,type EarData} from './earFit';
import {auricle} from './auricle';
import {submental} from './submental';
import {neckEars} from './neckEars';
import {softTissue,socketHeight} from './softTissue';
import {refineFolds} from './refineFolds';
import {expressionFit} from './expressionFit';
import {riggedFace} from './riggedFace';
import {faceMap} from './faceMap';
import type {Glb,Part} from './glb';
import type {Anchor} from './faceSurface';

type Control={src:Anchor;goal:Vector3;weight:number};
type Patch={triangle:Triangle;normal:Vector3;centre:Vector3;radius:number};
const key=(x:number,y:number,z:number)=>(x*1024+y)*1024+z;

//#GPT: index only the reference head in the source's world frame. This
// makes normals, distances and the body solver's displacements compatible.
function headIndex(part:Part,a:Anatomy,b:Anatomy,unit:number) {
  const size=unit*.078,bins=new Map<number,Patch[]>(),p=new Vector3();
  const cell=(x:number)=>Math.floor(x/size);
  const pts:Vector3[]=[];
  for(let i=0;i<part.points.length;i+=3) {
    b.local(p.fromArray(part.points,i));
    if(p.y<1-1.18*unit/a.height || Math.abs(p.x)>unit/a.height) continue;
    pts[i/3]=a.world(p.clone());
  }
  for(let i=0;i<part.indices.length;i+=3) {
    const x=pts[part.indices[i]],y=pts[part.indices[i+1]],z=pts[part.indices[i+2]];
    if(!x || !y || !z)continue;
    const triangle=new Triangle(x,y,z),centre=triangle.getMidpoint(new Vector3());
    const radius=Math.max(centre.distanceTo(x),centre.distanceTo(y),centre.distanceTo(z));
    const id=key(cell(centre.x),cell(centre.y),cell(centre.z));
    if(!bins.has(id))bins.set(id,[]);
    bins.get(id)!.push({triangle,centre,radius,normal:triangle.getNormal(new Vector3())});
  }
  const near=new Vector3(),hit=new Vector3();
  return (point:Vector3,normal:Vector3,range:number,out:Vector3)=>{
    const x=cell(point.x),y=cell(point.y),z=cell(point.z);
    let best=range*range;
    out.setScalar(0);
    for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++) {
      const bucket=bins.get(key(i,j,k));
      if(!bucket) continue;
      for(const f of bucket) {
        const cos=normal.dot(f.normal);
        if(cos<.24 || point.distanceToSquared(f.centre)>(range+f.radius)**2)continue;
        f.triangle.closestPointToPoint(point,near);
        const dist=near.distanceToSquared(point);
        const score=dist+(1-cos)*(.007*unit)**2;
        if(score>=best)continue;
        best=score;hit.subVectors(near,point);
        // Prefer normal displacement. Do not drag a vertex across a crease.
        out.copy(normal).multiplyScalar(hit.dot(normal)).lerp(hit,.18);
      }
    }
  };
}

//#GPT: match the two neutral surfaces by semantic IDs and barycentric
// addresses. Never replace the source triangles, skin, UVs or bone order.
export function faceTransfer(source:ArrayBuffer,target:ArrayBuffer,parts:Part[],other:Part[],a:Anatomy,b:Anatomy,g:Glb,ref:Glb) {
  const from=faceMap(source),to=faceMap(target);
  const rig=from.head.sockets.length || to.head.sockets.length?riggedFace(from,to,a,b):undefined;
  const ivory=rig?tuskFit(g,ref,parts,other,{shape:a,map:from},{shape:b,map:to}):undefined;
  const surface=(list:Part[],anchor:Anchor)=>list.find(p=>p.mesh===anchor.mesh && p.part===anchor.part)!;
  const input=surface(parts,from.dense[0]),goal=surface(other,to.dense[0]);
  const expressive=rig?expressionFit(g,input,from,to,a,b):undefined;
  const softenVolume=rig&&!expressive?softTissue(from,to,a,b):undefined;
  const h=2*to.cy*to.head.unit;
  const collar=softenVolume?neckEars(goal,a,b,h,to.head):undefined;
  const throat=softenVolume?submental(goal,a,b,h,2*from.cy*from.head.unit):undefined;
  let shell:EarData|undefined;
  const insert=softenVolume?earFit(g,input,goal,a,b,from,to,parts.reduce((s,p)=>s+p.points.length/3,0)):undefined;
  const ears=softenVolume?auricle(to.head,a,b,h):undefined;
  const finish=softenVolume?refineFolds(to.head,a,b,h,socketHeight(to)-socketHeight(from)):undefined;
  const unit=to.head.scale/b.height*a.height;
  const controls:Control[]=[];
  const match=(src:Anchor,dst:Anchor,weight:number)=>{
    if(surface(parts,src)!==input || surface(other,dst)!==goal) return;
    controls.push({src,goal:a.world(b.local(new Vector3(...dst.xyz))),weight});
  };
  const names=new Map(to.marks.map(m=>[m.name,m]));
  for(const m of from.marks) {
    const end=names.get(m.name);
    if(!end)continue;
    match(m,end,m.region==='ear'?10:m.region==='jaw'?5:m.estimated || end.estimated?1.4:4);
  }
  const landmarks=controls.length;
  for(let i=0;i<from.dense.length;i++)match(from.dense[i],to.dense[i],.105);
  if(!rig && (landmarks<50 || controls.length<2000))throw Error('features');
  const samples=controls.length-landmarks;
  for(const [name,point] of from.rimPoints) {
    const end=to.rimPoints.get(name);
    if(end)match(point,end,1.9);
  }
  const project=headIndex(goal,a,b,unit);
  const support=rig?undefined:shellSupport(from.head,input);
  //#GPT: keep the original surface solver unchanged until the first repair pass.
  function apply(part:Part,rest:Vector3[],d:Vector3[],adj:Set<number>[],tri:Uint32Array) {
    if(ivory?.retract(part,rest,d))return;
    rig?.apply(part,rest,d);
    if(part!==input)return;
    const active:number[]=[],n=d.length;
    const mask=new Float32Array(n),weight=new Float32Array(n),jaw=new Float32Array(n);
    const origin:Vector3[]=[],aim:Vector3[]=[],delta:Vector3[]=[],next:Vector3[]=[];
    const p=new Vector3(),v=new Vector3(),normal=new Vector3();
    const length=from.head.unit;
    for(let i=0;i<n;i++) {
      a.local(p.copy(rest[i]));
      const y=(1-p.y)/length,x=Math.abs(p.x-a.frame.head.x)/length,z=(p.z-a.frame.head.z)/length;
      // Preserve the neck and shoulders. The face extends below the skull
      // joint in some rigs, whereas the back of the head merges earlier.
      const bottom=.92+.29*smooth(z,.05,.43);
      mask[i]=(1-smooth(y,bottom-.18,bottom))*(1-smooth(x,.73,.96))*smooth(y,0,.09);
      if(rig) {
        const eye=from.head.sockets.reduce((r,eye)=>Math.min(r,p.distanceTo(eye)/length),1);
        mask[i]*=smooth(eye,.094,.19);
        if(parts.length>2)mask[i]*=1-.86*(1-smooth(Math.abs(y-.82),.04,.15))*(1-smooth(x,.13,.26));
      }
      if(mask[i]<.001 || !adj[i].size)continue;
      jaw[i]=smooth(y,.67,.84)*smooth(z,.05,.22)*(1-smooth(z,.4,.52))+
        smooth(y,.916,1.04)*smooth(z,.47,.56);
      active.push(i);
      origin[i]=rest[i].clone().add(d[i]);
      aim[i]=new Vector3();delta[i]=new Vector3();next[i]=new Vector3();
    }
    for(const c of controls) {
      const {triangle,weights}=c.src;
      p.copy(c.goal);
      for(let j=0;j<3;j++) {
        const i=tri[triangle*3+j];
        p.addScaledVector(v.addVectors(rest[i],d[i]),-weights[j]);
      }
      const trust=c.weight*(1-smooth(p.length()/unit,.14,.29));
      for(let j=0;j<3;j++) {
        const i=tri[triangle*3+j];
        if(!aim[i])continue;
        const w=weights[j]*trust;
        weight[i]+=w;aim[i].addScaledVector(p,w);
      }
    }
    // Diffuse residuals across welded edges. A lip seam or an ear never
    // receives values directly from the other side of a narrow air gap.
    function filter(prior:number,gain:number) {
      for(const i of active) {
        p.setScalar(0);
        for(const j of adj[i])if(delta[j])p.add(delta[j]);
        const w=prior*weight[i];
        p.multiplyScalar(1/adj[i].size).addScaledVector(aim[i],prior).multiplyScalar(mask[i]/(1+w));
        next[i].copy(delta[i]).lerp(p,gain);
      }
      for(const i of active)delta[i].copy(next[i]);
    }
    for(let pass=0;pass<72;pass++)filter(1,.82);
    const faces:number[]=[];
    for(let k=0;k<tri.length;k+=3)if(origin[tri[k]] && origin[tri[k+1]] && origin[tri[k+2]])faces.push(k);
    const moved:Vector3[]=[];
    for(const i of active)moved[i]=new Vector3();
    function soften(i:number,strength:number) {
      v.setScalar(0);
      let mass=0;
      for(const j of adj[i])if(moved[j]) {
        const w=1/Math.max(.002*unit,rest[i].distanceTo(rest[j]));
        v.addScaledVector(moved[j],w);mass+=w;
      }
      if(mass)delta[i].addScaledVector(v.multiplyScalar(1/mass).sub(moved[i]),strength*mask[i]);
    }
    for(let pass=0;pass<12;pass++) {
      for(const i of active) {
        moved[i].addVectors(origin[i],delta[i]);
        next[i].setScalar(0);
      }
      for(const k of faces) {
        const l=tri[k],m=tri[k+1],r=tri[k+2];
        normal.crossVectors(p.subVectors(moved[m],moved[l]),v.subVectors(moved[r],moved[l]));
        next[l].add(normal);next[m].add(normal);next[r].add(normal);
      }
      for(const i of active) {
        project(moved[i],next[i].normalize(),unit*(pass<4?.069:.037),p);
        delta[i].addScaledVector(p,.76*mask[i]);
        if(pass>=2)soften(i,.19);
      }
      filter(.13,pass<5?.6:.24);
    }
    // Feather the residual into the existing neck, especially below
    // the ears. Smoothing positions here would flatten the jaw ridge.
    for(let pass=0;pass<3;pass++) {
      for(const i of active) {
        p.setScalar(0);
        for(const j of adj[i])if(delta[j])p.add(delta[j]);
        next[i].copy(delta[i]).lerp(p.multiplyScalar(1/adj[i].size),.72*(1-mask[i]**5));
      }
      for(const i of active)delta[i].copy(next[i]);
    }
    // The cranium and the neck nearly touch behind the jaw. Dampen
    // isolated contact changes there, away from the mouth and eyelids.
    for(let pass=0;pass<6;pass++) {
      for(const i of active)moved[i].addVectors(origin[i],delta[i]);
      for(const i of active)if(jaw[i]>0)soften(i,.38*jaw[i]);
    }
    for(const i of active)d[i].add(delta[i]);
  }
  const layers=support?(part:Part,ids:Uint32Array,rest:Vector3[],d:Vector3[])=>{
    if(part!==input)return;
    return followSurface(support,ids,rest,d,a);
  }:undefined;
  //#GPT: only refine the main skin and movable lid inserts, not eyeballs or teeth.
  const volume=softenVolume?(part:Part,rest:Vector3[],d:Vector3[],adj:Set<number>[],tri:Uint32Array)=>{
    const material=g.doc.materials?.[g.doc.meshes[part.mesh].primitives[part.part].material]?.name;
    softenVolume(rest,d,adj,part===input,tri,material);
    if(part===input)collar?.(rest,d,adj,tri);
    if(part===input || material==='eyelid_skin' || material==='eyelid_rim')
      finish?.(rest,d,adj,tri,part===input);
    if(part===input){
      throat?.(rest,d,adj,tri);
      ears?.(rest,d,adj,tri);
      shell=insert?.(rest,d,adj,tri);
    }
  }:undefined;
  const shift=rig&&expressive?(point:Vector3,body:Vector3,id:number)=>
    expressive.move(point,rig.shift(point,body),/^(Jaw|Eye_[LR])$/i.test(g.doc.nodes[id].name)):rig?.shift;
  return {apply,layers,volume,expressive,get shell(){return shell;},landmarks:rig?.landmarks??landmarks,samples:rig?.samples??samples,
    layered:!!support,shift,tusks:ivory?.added};
}
