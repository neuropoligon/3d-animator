import {Vector3} from 'three';
import {smooth,type Anatomy} from './anatomy';
import {signedArea} from './signedArea';
import {creaseGuard} from './joins';
import {projectHead,type Head} from './faceSurface';
import type {Part} from './glb';

//#GPT: the outer ear is a folded surface. Keep its front, rim and back
// from the reference, with a skirt that ends below the temporal skin.
export function earShell(goal:Part,a:Anatomy,b:Anatomy,h:number){
  const radius=(y:number,z:number)=>Math.hypot((y-.55)/.246,(z-.051)/.177);
  const pts:Vector3[]=[],start:number[]=[],end:number[]=[],faces:number[]=[];
  for(let i=0;i<goal.points.length;i+=3){
    const p=b.local(new Vector3().fromArray(goal.points,i));
    p.setY(1-p.y).divideScalar(h);
    if(Math.abs(p.x)<.156||radius(p.y,p.z)>1.35)continue;
    pts[i/3]=p;
  }
  const slots=new Map<number,number>();
  function add(i:number){
    if(!slots.has(i)){
      slots.set(i,start.length/3);
      start.push(0,0,0);end.push(0,0,0);
    }
    faces.push(slots.get(i)!);
  }
  for(let k=0;k<goal.indices.length;k+=3){
    const i=goal.indices[k],j=goal.indices[k+1],l=goal.indices[k+2];
    if(pts[i]&&pts[j]&&pts[l]){add(i);add(j);add(l);}
  }
  if(![-1,1].every(s=>[...slots.keys()].filter(i=>s*pts[i].x>.30&&radius(pts[i].y,pts[i].z)<.7).length>=30))return;
  //#GPT: pull the long helix into the footprint of the incoming helix.
  // Depth alone leaves a second rim above and behind the smaller ear.
  function seat(p:Vector3,r:number) {
    const sign=Math.sign(p.x),x=Math.abs(p.x)/h,y=(1-p.y)/h,z=p.z/h;
    const side=smooth(x,.16,.26);
    const w=side*(1-smooth(r,.5,.95));
    // Keep the skin over the old root level with the temple as it closes.
    const v=y-.27*w*(y-.57),u=z-.37*w*(z-.082);
    const top=side*smooth(v,.29,.36)*(1-smooth(v,.415,.465))*(1-smooth(Math.abs(u-.07),.036,.13));
    const depth=x+.64*top*(.318-x)+w*.007*smooth(y,.53,.69);
    p.set(sign*h*depth,1-h*v,h*u);
  }
  const build=(rest:Vector3[],d:Vector3[],adj:Set<number>[],tri:Uint32Array)=>{
    const base=d.map(v=>v.clone()),active=new Set<number>(),p=new Vector3();
    for(let i=0;i<rest.length;i++){
      a.local(p.addVectors(rest[i],d[i]));
      const r=radius((1-p.y)/h,p.z/h);
      const x=Math.abs(p.x)/h;
      const w=(1-smooth(r,.56,1.04))*smooth(x,.11,.286);
      if(w<.001)continue;
      active.add(i);
      p.x-=Math.sign(p.x)*w*h*(.022+.83*Math.max(0,x-.302));
      d[i].copy(a.world(p)).sub(rest[i]);
    }
    const zone=new Set(active);
    for(let k=0;k<3;k++)for(const i of [...zone])for(const j of adj[i])zone.add(j);
    const local:number[]=[];
    for(let k=0;k<tri.length;k+=3)
      if(zone.has(tri[k])||zone.has(tri[k+1])||zone.has(tri[k+2]))local.push(tri[k],tri[k+1],tri[k+2]);
    const sub=new Uint32Array(local),mask=new Float32Array(d.length);
    const area=signedArea(rest,d,sub,a.height,mask);
    const guard=creaseGuard(rest,sub,adj,d,[]);
    const locked=Array.from(new Set(sub)).filter(i=>!active.has(i));
    // Diffuse just the correction across the welded mesh. The perimeter stays fixed.
    const offset=new Map<number,Vector3>();
    for(const i of active){
      a.local(p.addVectors(rest[i],d[i]));
      seat(p,radius((1-p.y)/h,p.z/h));
      offset.set(i,a.world(p).clone().sub(rest[i]).sub(d[i]));
    }
    const change=new Map(Array.from(active,i=>[i,new Vector3()]));
    for(let pass=0;pass<6;pass++){
      for(const [i,v] of offset){
        p.setScalar(0);
        for(const j of adj[i])if(offset.has(j))p.add(offset.get(j)!);
        change.get(i)!.copy(v).lerp(p.divideScalar(adj[i].size||1),.6);
      }
      for(const [i,v] of change)offset.get(i)!.copy(v);
    }
    for(const [i,v] of offset)d[i].add(v);
    // Ease the upper root toward the temple between two unconstrained repair phases.
    for(let k=0;k<150;k++){
      if(k>=25&&k<85)for(const i of active){
        a.local(p.addVectors(rest[i],d[i]));
        const y=(1-p.y)/h,z=p.z/h;
        const w=smooth(y,.29,.35)*(1-smooth(y,.43,.54))*(1-smooth(Math.abs(z-.061),.039,.098));
        // The goblin's upper spur extends in front of the helix. Recess
        // its root under the incoming cartilage without sinking the temple.
        const root=Math.exp(-(((y-.454)/.063)**2+((z-.092)/.07)**2));
        p.x+=.069*w*(Math.sign(p.x)*(.311-.050*root)*h-p.x);
        d[i].copy(a.world(p)).sub(rest[i]);
      }
      area(.024,true);guard.project(1);guard.project(.95);guard.project(.75);
      for(const i of locked)d[i].copy(base[i]);
    }
    for(let k=0;k<18;k++){
      for(let j=1;j<=20;j++){
        const t=j/20;
        if(guard.scan(t))guard.project(t);
      }
      area(.018,true);
      for(const i of locked)d[i].copy(base[i]);
    }
    for(let k=0;k<400 && area(.015,true);k++)for(const i of locked)d[i].copy(base[i]);
    if(area(.0005)){
      for(const i of active)d[i].copy(base[i]);
      return;
    }
    const surface:Head['faces']=[],pos:Vector3[]=[];
    for(const i of zone){
      a.local(p.addVectors(rest[i],d[i]));
      pos[i]=p.clone().setY(1-p.y).divideScalar(h);
    }
    for(let i=0;i<sub.length;i+=3){
      const u=pos[sub[i]],v=pos[sub[i+1]],c=pos[sub[i+2]];
      if(u&&v&&c)surface.push({a:u,b:v,c,mesh:0,part:0,triangle:i/3});
    }
    const views=[-1,1].map(s=>projectHead({faces:surface,world:v=>v},400,s*Math.PI/2,0,.55,.72,.051));
    for(const [id,k] of slots){
      const v=pts[id],sign=Math.sign(v.x);
      const view=views[sign>0?1:0],r=radius(v.y,v.z);
      const x=Math.round(200-sign*(v.z-.051)*view.scale),y=Math.round(200+(v.y-.55)*view.scale);
      const z=view.z[y*400+x];
      const blend=smooth(r,.85,1.12);
      const skin=Number.isFinite(z)&&z>.12?Math.min(Math.abs(v.x)+.028,Math.max(Math.abs(v.x)-.028,z)):Math.abs(v.x);
      const to=(1-blend)*Math.abs(v.x)+blend*skin-.04*smooth(r,1.01,1.26);
      a.world(p.set(sign*h*to,1-v.y*h,v.z*h)).toArray(end,k*3);
      // Match the trajectory of the old rim before the shell clears the skin.
      const tilt=.157+.225*(to-.325)+.34*(.69-v.y)-.015*smooth(r,.64,1.18);
      const tucked=p.set(sign*tilt,-(.373+(v.y-.55)*.44),-.009+(v.z-.051)*.44);
      tucked.multiplyScalar(h);tucked.y+=1;
      a.world(tucked).toArray(start,k*3);
    }
    return {start:new Float32Array(start),end:new Float32Array(end),indices:new Uint32Array(faces)};
  };
  return Object.assign(build,{count:slots.size});
}
