import {MathUtils,Vector3} from 'three';
import type {checkRig} from './rig';
import type {Part} from './glb';

const {lerp}=MathUtils;
export const clamp=(n:number,a=0,b=1)=>Math.max(a,Math.min(b,n));
export const smooth=(x:number,a:number,b:number)=>MathUtils.smoothstep(x,a,b);
const bins=160, rays=40;
const percentile=(v:number[],f:number)=>v[Math.floor((v.length-1)*f)];
type Row={a:number;b:number;w:number;d:number;r:number[]};
type Sample=[number,number];

function section(points:Sample[],centred:boolean):Row|undefined {
  if(points.length<5) return;
  const u=points.map(v=>v[0]).sort((a,b)=>a-b),v=points.map(v=>v[1]).sort((a,b)=>a-b);
  const a=centred?0:(percentile(u,.01)+percentile(u,.99))*.5;
  const b=(percentile(v,.01)+percentile(v,.99))*.5;
  const w=Math.max(.004,percentile(u,.99)-a),d=Math.max(.004,percentile(v,.99)-b);
  const r=Array<number>(rays).fill(0);
  for(const [x,z] of points) {
    const k=angle(x-a,z-b);
    const dist=Math.hypot(x-a,z-b);
    r[Math.round(k)%rays]=Math.max(r[Math.round(k)%rays],dist);
  }
  for(let i=0;i<rays;i++) if(!r[i]) {
    const t=i*Math.PI*2/rays;
    r[i]=1/Math.hypot(Math.cos(t)/w,Math.sin(t)/d);
  }
  return {a,b,w,d,r};
}

const angle=(x:number,z:number)=>(Math.atan2(z,x)/(2*Math.PI)+1)*rays%rays;
const groups=()=>Array.from({length:bins+1},()=>[] as Sample[]);
const bin=(v:number)=>clamp(Math.round(v*bins),0,bins);

//#GPT: interpolate sparse sections and filter the centreline separately from
// surface detail. A radial sample preserves non-elliptical changes in profile.
function profile(data:Sample[][],centred=false) {
  const valid=data.map(p=>section(p,centred));
  if(!valid.some(Boolean)) throw Error('pose');
  function nearest(i:number) {
    for(let d=0;d<=bins;d++) {
      const row=valid[i-d]??valid[i+d];
      if(row) return row;
    }
    throw Error('pose');
  }
  const rows=valid.map((_,i)=>nearest(i));
  const means=rows.map((row,i)=>{
    const sum={a:0,b:0,w:0,d:0,r:row.r};
    for(let j=-3;j<=3;j++) {
      const v=rows[clamp(i+j,0,bins)], weight=(4-Math.abs(j))/16;
      for(const k of ['a','b','w','d'] as const) sum[k]+=weight*v[k];
    }
    return sum;
  });
  return (amount:number)=>{
    const t=clamp(amount)*bins,i=Math.min(bins-1,Math.floor(t)),f=t-i;
    const r=means[i],s=means[i+1];
    const a=lerp(r.a,s.a,f),b=lerp(r.b,s.b,f),w=lerp(r.w,s.w,f),d=lerp(r.d,s.d,f);
    function radius(x:number,z:number) {
      const theta=angle(x,z),j=Math.floor(theta),k=(j+1)%rays;
      const sample=(row:Row)=>lerp(row.r[j],row.r[k],theta-j);
      const ellipse=Math.hypot(x,z)/Math.max(1e-8,Math.hypot(x/w,z/d));
      return lerp(ellipse,lerp(sample(r),sample(s),f),.63);
    }
    return {a,b,w,d,radius};
  };
}

//#GPT: use rig joint heights to bound anatomical sections. Foot projection
// determines forward. Both sides contribute to the same symmetric profiles.
export function anatomy(parts:Part[],rig:ReturnType<typeof checkRig>) {
  const min=new Vector3(Infinity,Infinity,Infinity), max=min.clone().negate(),pt=new Vector3();
  for(const {points:p} of parts) for(let j=0;j<p.length;j+=3) {
    pt.fromArray(p,j);min.min(pt);max.max(pt);
  }
  const height=max.y-min.y,swap=max.z-min.z>max.x-min.x;
  const width=swap?max.z-min.z:max.x-min.x;
  if(!(height>0) || width/height<.46 || width/height>2.6) throw Error('pose');
  const centre=max.clone().add(min).multiplyScalar(.5);
  centre.y=min.y;
  let front=1;
  function local(p:Vector3) {
    p.sub(centre).divideScalar(height);
    return p.set(front*(swap?p.z:p.x),p.y,front*(swap?-p.x:p.z));
  }
  function world(p:Vector3) {
    return p.set(front*(swap?-p.z:p.x),p.y,front*(swap?p.x:p.z)).multiplyScalar(height).add(centre);
  }
  let toes=-Infinity, heel=Infinity, calf=0,n=0;
  for(const {points:p} of parts) for(let j=0;j<p.length;j+=3) {
    const {y,z}=local(pt.fromArray(p,j));
    if(y<.075){toes=Math.max(toes,z);heel=Math.min(heel,z);}
    if(y>.10&&y<.22){calf+=z;n++;}
  }
  if(n && (toes+heel)/2<calf/n-.005) front=-1;
  // Forward-reaching hands in an A pose can move the bounds centre by a
  // whole torso radius. Anchor depth to the waist before comparing sections.
  const waist:number[]=[];
  for(const {points:p} of parts) for(let j=0;j<p.length;j+=3) {
    const {x,y,z}=local(pt.fromArray(p,j));
    if(y>.56 && y<.64 && Math.abs(x)<.075) waist.push(z);
  }
  if(waist.length) {
    waist.sort((a,b)=>a-b);
    const depth=front*height*(percentile(waist,.05)+percentile(waist,.95))*.5;
    if(swap) centre.x-=depth;else centre.z+=depth;
  }
  const frame=rig(local);
  const half=width/(2*height);
  const horizontal=groups(),vertical=groups();
  // Subsample long edges too, so low density shins do not disappear between bands.
  function add(x:number,y:number,z:number) {
    x=Math.abs(x);
    horizontal[bin(y)].push([x,z]);
    if(y>.32 && y<.918) vertical[bin(x/half)].push([y,z]);
  }
  for(const {points:p,indices} of parts) {
    const a=new Vector3(),b=new Vector3();
    for(let j=0;j<p.length;j+=3) {local(pt.fromArray(p,j));add(pt.x,pt.y,pt.z);}
    for(let j=0;j<indices.length;j++) {
      const k=j%3===2?j-2:j+1;
      if(indices[j]>indices[k]) continue;
      local(a.fromArray(p,indices[j]*3));local(b.fromArray(p,indices[k]*3));
      const steps=Math.min(12,Math.ceil(a.distanceTo(b)*bins));
      for(let t=1;t<steps;t++) {
        pt.lerpVectors(a,b,t/steps);add(pt.x,pt.y,pt.z);
      }
    }
  }
  const {hip,knee,arm:root,hand:wrist,elbow}=frame;
  let join=hip.y-.087;
  for(let i=bin(Math.max(knee.y+.05,hip.y-.14));i<bin(hip.y-.03);i++) {
    if(horizontal[i].some(([x])=>x<.008) && horizontal[i+1].some(([x])=>x<.01)) {join=i/bins;break;}
  }
  let pit=root.y-.12,edge=root.x;
  for(let i=bin(root.x*.78/half);i<=bin((root.x+.72*(elbow.x-root.x))/half);i++) {
    if(vertical[i].length<4) continue;
    const y=vertical[i].reduce((m,p)=>Math.min(m,p[0]),1);
    if(y>pit+.004) {pit=y;edge=half*i/bins;}
    if(pit>root.y-.083 && half*i/bins>edge+.021) break;
  }
  const shoulder=clamp(edge,root.x*.87,root.x+.063);
  const arm=profile(vertical.map((row,i)=>i/bins*half<shoulder-.003?[]:row.filter(([y])=>y>join-.16)));
  // A separate upper contour spans the trapezius, deltoid and upper arm.
  // Exclude the head and ears when measuring above the clavicle.
  const contour=vertical.map(row=>row.reduce((peak,[y])=>
    y<Math.min(root.y+.098,frame.head.y+.032)?Math.max(y,peak):peak,0));
  const crown=(x:number)=>{
    const at=x/half*bins;
    let sum=0,n=0;
    for(let i=Math.floor(at)-3;i<=Math.ceil(at)+3;i++) {
      if(!contour[i]) continue;
      const w=Math.max(0,4-Math.abs(i-at));
      sum+=w*contour[i];n+=w;
    }
    return n?sum/n:root.y;
  };
  const top=root.y;
  const armAngle=Math.atan2(root.y-wrist.y,wrist.x-root.x);
  if(wrist.x>half+.06 || armAngle>1.25 || armAngle<-.36 || pit<join+.054) throw Error('pose');
  const torso=profile(horizontal.map((row,i)=>row.filter(([x])=>{
    const limit=shoulder+.009+Math.max(0,pit-i/bins)*.73;
    return x<limit || i/bins<join+.02 || i/bins>top+.09;
  })),true);
  const leg=profile(horizontal.map((row,i)=>i/bins>join+.022?[]:row.filter(([x])=>x<.255)));
  return {height,half,crown,local,world,join,pit,shoulder,arm,leg,torso,armAngle,top,front,swap,frame};
}
export type Anatomy=ReturnType<typeof anatomy>;
