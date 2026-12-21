import {Vector3} from 'three';
import {clamp,smooth,type Anatomy} from './anatomy';
import {settleSkin} from './settleSkin';
import {projectHead} from './faceSurface';
import type {faceMap} from './faceMap';

type MapData=ReturnType<typeof faceMap>;

//#GPT: sample a continuous depth envelope in target head lengths. A narrow
// opening at the mouth should not project the upper lip onto the throat.
function envelope(map:MapData,b:Anatomy,back=false) {
  const size=640,h=2*map.cy*map.head.unit;
  const {z,scale}=projectHead(map.head,size,back?Math.PI:0,0,.64,1.58);
  const sign=back?-1:1,step=scale*h/map.head.unit;
  const cx=size/2-sign*b.frame.head.x*scale/map.head.unit,cy=size/2-.64*scale;
  const raw=(x:number,y:number)=>{
    const u=cx+sign*x*step,v=cy+y*step;
    const i=Math.floor(u),j=Math.floor(v),t=u-i,s=v-j;
    if(i<0||j<0||i>=size-1||j>=size-1)return NaN;
    const k=j*size+i;
    const a=z[k]*(1-t)+z[k+1]*t,c=z[k+size]*(1-t)+z[k+size+1]*t;
    return (b.frame.head.z+sign*map.head.unit*(a*(1-s)+c*s))/h;
  };
  return (x:number,y:number)=>{
    let depth=raw(x,y);
    if(!Number.isFinite(depth))return NaN;
    if(!back && y>.68 && y<.88) {
      const up=raw(x,y-.014),down=raw(x,y+.014);
      if(Number.isFinite(up+down))depth=Math.max(depth,Math.min(up,down)-.012);
    }
    const r=back?.022:.006;
    let sum=depth*4;
    for(const v of [raw(x+r,y),raw(x-r,y),raw(x,y+r),raw(x,y-r)])
      sum+=Number.isFinite(v)?depth+clamp(v-depth,-.025,.025):depth;
    return sum/8;
  };
}

//#GPT: compare the brow overhang relative to the socket, not asset names
// or absolute size. A prominent supraorbital ridge needs volume reduction
// when the destination has a shallow brow and a shorter muzzle.
function ridge(map:MapData,s:Anatomy) {
  const z=(name:string)=>s.local(new Vector3(...map.marks.find(m=>m.name===name)!.xyz)).z;
  return (z('L.brow.2')+z('R.brow.2')-z('L.eye.center')-z('R.eye.center'))/(4*map.cy*map.head.unit);
}

//#GPT: both the volume pass and the surface refinement use the same measured eye line.
export function socketHeight(map:MapData){
  const {sockets,unit,eyeY}=map.head;
  const y=sockets.length?sockets.reduce((sum,p)=>sum+p.y,0)/sockets.length:eyeY;
  return (1-y)/(2*map.cy*unit);
}

//#GPT: use one depth transform for skin, lids, lips and interior pieces.
// Points deep in the mouth retain their clearance. Preserve a positive
// slope across the outer layer so the surface does not collapse to a sheet.
export function softTissue(from:MapData,to:MapData,a:Anatomy,b:Anatomy) {
  const gain=smooth(ridge(from,a)-ridge(to,b),.012,.042);
  if(!gain)return;
  const h=2*to.cy*to.head.unit,front=envelope(to,b),rear=envelope(to,b,true);
  const q=new Vector3(),v=new Vector3();
  const recede=smooth(socketHeight(to)-socketHeight(from),.005,.041);
  return (rest:Vector3[],d:Vector3[],adj:Set<number>[],skin:boolean,tri:Uint32Array,material?:string)=>{
    // Keep the entire dental arch behind the new lip plane.
    if(material && /^teeth_[lu]$/i.test(material)) {
      const shift=a.world(q.set(0,0,-.029*h*gain)).sub(a.world(v.setScalar(0)));
      for(const offset of d)offset.add(shift);
      return;
    }
    const base=d.map(v=>v.clone());
    const nape:number[]=[],weight=new Float32Array(d.length),pos:Vector3[]=[],next:Vector3[]=[];
    for(let i=0;i<rest.length;i++) {
      a.local(q.addVectors(rest[i],d[i]));
      // The medial end of a separate lid can slide below the skin of
      // the glabella as the heavy ridge recedes. Follow the eye's
      // descent with the brow skin, leaving the movable lid free.
      if(recede && skin) {
        const u=Math.abs(q.x)/h,t=(1-q.y)/h;
        const inner=smooth(u,.008,.058)*(1-smooth(u,.128,.21));
        const arch=smooth(t,.23,.409)*(1-smooth(t,.447,.567));
        const cheek=smooth(t,.47,.548)*(1-smooth(t,.55,.665))*
          smooth(u,.012,.042)*(1-smooth(u,.075,.135));
        q.y+=gain*h*recede*smooth(q.z/h,.26,.44)*(.029*cheek-.057*inner*arch);
      } else if(material==='eyelid_skin') {
        // Extend only the lower skirt. Keep the rim in contact with the eye.
        const inner=1-smooth(Math.abs(q.x)/h,.069,.14);
        q.y-=gain*h*inner*.011*smooth((1-q.y)/h,.52,.561);
      }
      const x=q.x/h,y=(1-q.y)/h,z=q.z/h;
      if(y<.15 || y>1.47 || Math.abs(x)>.86)continue;
      if(skin && y>.38 && z<.04) {
        weight[i]=gain*smooth(y,.38,.65)*(1-smooth(y,.95,1.46))*
          (1-smooth(Math.abs(x),.30,.84))*(1-smooth(z,-.235,-.045));
        if(weight[i]>.0001 && adj[i].size) {
          nape.push(i);
          pos[i]=q.clone();next[i]=new Vector3();
        }
      }
      const w=gain*smooth(y,.15,.32)*(1-smooth(y,.86,.98))*
        (1-smooth(Math.abs(x),.18,.325))*smooth(z,.16,.39);
      if(!w)continue;
      const goal=front(x,y);
      if(!Number.isFinite(goal)||goal<.22)continue;
      const gap=z-goal;
      const inset=gap<0?gap*smooth(-gap,.026,.128):0;
      const lip=smooth(y,.65,.76)*(1-smooth(y,.84,.93));
      const corner=lip*smooth(Math.abs(x),.06,.144);
      const nose=(1-smooth(Math.abs(x),.025,.108))*smooth(y,.5,.61)*(1-smooth(y,.676,.736));
      const depthWeight=.945-.43*nose-.37*corner;
      q.z+=h*w*depthWeight*(inset-gap);
      d[i].copy(a.world(q)).sub(rest[i]);
    }
    // A slim neck can already follow the reference. Require a sustained
    // excess along the midline before relaxing its posterior surface.
    let samples=0,protruding=0;
    for(const i of nape) {
      const t=(1-pos[i].y)/h;
      if(t<.67 || t>1.04 || Math.abs(pos[i].x)>.22*h)continue;
      samples++;
      if(pos[i].z/h<rear(0,t)-.055)protruding++;
    }
    if(protruding<Math.max(3,.18*samples))nape.length=0;
    // Fit the back of the neck to the posterior envelope. Diffuse the
    // vertex positions here to ease the bend below the occipital bone.
    for(const i of nape)for(const j of adj[i])
      pos[j]??=a.local(new Vector3().addVectors(rest[j],d[j]));
    for(let k=0;k<24;k++) {
      for(const i of nape) {
        const p=pos[i],w=weight[i];
        v.setScalar(0);
        for(const j of adj[i])v.add(pos[j]);
        const out=next[i].copy(p).lerp(v.multiplyScalar(1/adj[i].size),.28*w);
        const width=Math.abs(out.x)/h;
        const dst=rear(Math.min(width,.115),Math.min(1.16,(1-out.y)/h))+.22*Math.max(0,width-.115);
        if(Number.isFinite(dst) && dst<0) {
          const gap=h*dst-out.z;
          if(gap>0)out.z+=.087*w*gap;
        }
      }
      for(const i of nape)pos[i].copy(next[i]);
    }
    for(const i of nape)d[i].copy(a.world(pos[i])).sub(rest[i]);
    settleSkin(rest,d,base,adj,tri,a.height);
    // A repaired ear corner can pull the adjacent rear contour back out.
    // Refit only the remaining excess, with a broad, smooth depth limit.
    const upperLid=material==='eyelid_skin' && recede>0;
    if(!nape.length && !upperLid)return;
    for(let i=0;i<d.length;i++)base[i].copy(d[i]);
    let excess=false;
    // Ease any remaining brow ridge on the lid insert in small steps.
    if(upperLid)for(let i=0;i<rest.length;i++) {
      a.local(q.addVectors(rest[i],d[i]));
      const x=q.x/h,y=(1-q.y)/h;
      const weight=gain*recede*(1-smooth(y,.443,.49))*(1-smooth(Math.abs(x),.15,.22));
      if(!weight)continue;
      const depth=front(x,y);
      if(!Number.isFinite(depth) || depth<.28)continue;
      q.z+=.77*weight*(depth*h-q.z);
      d[i].copy(a.world(q)).sub(rest[i]);
      excess=true;
    }
    for(const i of nape) {
      a.local(q.addVectors(rest[i],d[i]));
      const dst=rear(0,Math.min(1.16,(1-q.y)/h));
      const gap=h*(dst-.018)-q.z;
      if(!(gap>0) || dst>=0)continue;
      q.z+=.78*weight[i]*gap*smooth(gap/h,0,.048);
      d[i].copy(a.world(q)).sub(rest[i]);
      excess=true;
    }
    if(excess)settleSkin(rest,d,base,adj,tri,a.height);
  };
}
