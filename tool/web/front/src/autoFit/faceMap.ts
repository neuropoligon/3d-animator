import {headSurface,projectHead,type Anchor} from './faceSurface';

export const colors={brow:'#ffc467',eye:'#49e3ff',nose:'#68ebae',lip:'#ff8099',jaw:'#ffda96',ear:'#c2a0ff',cheek:'#99b9ff'};
type Region=keyof typeof colors;
export type Mark=Anchor & {name:string;region:Region;estimated:boolean};
const round=Math.round;
const mix=(a:number,b:number,t:number)=>a+(b-a)*t;
const limit=(v:number,a:number,b:number)=>Math.max(a,Math.min(v,b));
function peak(a:number,b:number,score:(i:number)=>number) {
  let best=-Infinity,at=round((a+b)*.5);
  for(let i=round(a);i<=round(b);i++) {
    const s=score(i);
    if(s>best) {best=s;at=i;}
  }
  return at;
}

//#GPT: also sample the two ear contours for optional surface transfer.
//#GPT: use the chin break and forehead width as scale references. Find
// features independently on each side so asymmetry survives registration.
export function faceMap(bytes:ArrayBuffer) {
  const head=headSurface(bytes),d=projectHead(head,600,0,0,.5,1.66);
  const mid=d.size/2,top=mid-.5*d.scale,index=(x:number,y:number)=>round(y)*d.size+round(x);
  const depth=(x:number,y:number)=>d.z[index(x,y)]*d.scale;
  const riggedEyes=head.eyeY<1;
  const chin=peak(top+(riggedEyes?.94:.7)*d.scale,top+(riggedEyes?1.214:1.29)*d.scale,y=>{
    let s=0;
    for(const x of [-10,0,10]) s+=limit(depth(mid+x,y-3)-depth(mid+x,y+3),0,100);
    return s-100*Math.abs((y-top)/d.scale-1.05);
  });
  const h=chin-top,Y=(t:number)=>top+t*h;
  const edge=(side:number,y:number)=>{
    for(let i=mid-2;i>0;i--) if(Number.isFinite(depth(mid+side*i,y)))return i;
    return 0;
  };
  const widths=[.2,.23,.26,.29,.32].map(t=>edge(-1,Y(t))+edge(1,Y(t))).sort((a,b)=>a-b);
  // High pointed ears can extend above the forehead on the fantasy rigs.
  const width=widths[riggedEyes?0:2]*.5;
  if(width<.17*h || width>.48*h || !Number.isFinite(depth(mid,Y(.55))))throw Error('head');
  // The symmetry axis may be displaced relative to the head joint.
  const axisY=Y(riggedEyes?.19:.26);
  const centre=mid+(edge(1,axisY)-edge(-1,axisY))*.5;
  const marks:Mark[]=[],dense:Anchor[]=[],rimPoints=new Map<string,Anchor>();
  function pick(x:number,y:number) {
    for(let r=0;r<=4;r++) for(let i=-r;i<=r;i++) for(let j=-r;j<=r;j++) {
      const k=index(x+i,y+j);
      if(d.face[k]>=0) return d.anchor(k);
    }
    throw Error('surface');
  }
  const add=(name:string,region:Region,x:number,y:number,estimated=false)=>
    marks.push({...pick(x,y),name,region,estimated});
  const z=(y:number)=>(depth(centre-3,y)+depth(centre+3,y))*.5;
  const nose=peak(Y(riggedEyes?.52:.535),Y(riggedEyes?.696:.78),y=>z(y)-.001*(y-Y(.7))**2);
  const base=peak(nose+3,Y(riggedEyes?.74:.824),y=>z(y-5)-z(y+3));
  const seam=riggedEyes?peak(Math.max(base+6,Y(.681)),Y(.825),y=>
    limit(z(y-6)+z(y+6)-2*z(y),-10,12)-.02*(y-Y(.765))**2):Y(.819);
  const tip=peak(centre-.09*width,centre+.09*width,x=>depth(x,nose)-.04*Math.abs(x-centre));
  add('nose.tip','nose',tip,nose);
  add('nose.base','nose',tip,base-3,true);
  const under=peak(Math.max(base+15,Y(.861)),Y(.923),y=>z(y-9)+z(y+9)-2*z(y)-.005*(y-Y(.88))**2);
  const pad=peak(Math.max(under+6,Y(.91)),chin-7,y=>z(y)-.009*(y-Y(.934))**2);
  add('chin.front','jaw',centre,pad);
  add('chin.lower','jaw',centre,chin-4);
  const sides=[-1,1].map(side=>{
    const prefix=side>0?'L.':'R.';
    const x=(u:number)=>centre+side*u*width;
    const D=(u:number,y:number)=>depth(x(u),y);
    const mark=(name:string,r:Region,u:number,y:number,est=false)=>add(prefix+name,r,x(u),y,est);
    const socket=head.sockets.find(v=>v.x*side>0);
    const eyeX=socket?limit(Math.abs(socket.x)*d.scale/(head.unit*width),.27,.64):peak(40,64,k=>{
      const u=k/100;
      const t=peak(Y(.4),Y(.59),y=>D(u,y-10)-D(u,y+4));
      return D(u,t-10)-D(u,t+4)-.065*(k-51)**2;
    })/100;
    const ceiling=(u:number)=>peak(Y(.39),Math.min(Y(.59),nose-8),
      y=>D(u,y-9)-D(u,y+3)-.003*(y-Y(.49))**2);
    const roof=ceiling(eyeX);
    const eye=socket?top+(1-socket.y)*d.scale/head.unit:roof+.037*h;
    const prominence=D(eyeX,eye)-(D(eyeX,eye-8)+D(eyeX,eye+10))*.5;
    const faint=prominence<2;
    mark('eye.center','eye',eyeX,eye,faint);
    for(let k=-2;k<=2;k++) {
      // An overhanging brow can hide the medial canthus. Follow the
      // socket inwards only while the surface stays behind the ridge.
      let u=eyeX+.114*k;
      if(k<0) while(u<eyeX-.05 && D(u,eye+2)>D(eyeX,eye)+.043*h) u+=.012;
      const cut=ceiling(u);
      let upper=round(limit(cut+7,eye-.032*h,eye-.009*h));
      while(upper<eye+1 && D(u,upper)>D(eyeX,eye)+.032*h) upper++;
      const lower=peak(upper+.026*h,upper+.066*h,y=>D(u,y-7)+D(u,y+8)-2*D(u,y)-.035*(y-upper-h*.044)**2);
      if(Math.abs(k)===2) mark(k<0?'eye.inner':'eye.outer','eye',u,mix(upper,lower,.42),true);
      else {
        mark('lid.upper.'+(k+1),'eye',u,upper,faint);
        mark('lid.lower.'+(k+1),'eye',u,lower,true);
      }
    }
    for(let k=0;k<5;k++) {
      const u=.18+.154*k,cut=ceiling(u);
      const y=peak(cut-.103*h,cut-5,j=>D(u,j)-.005*(j-cut+.05*h)**2);
      mark('brow.'+k,'brow',u,y);
    }
    const cheek=peak(eye+.042*h,Math.min(eye+.169*h,base),y=>D(.65,y)-.003*(y-eye-.1*h)**2);
    mark('cheek','cheek',.65,cheek);
    const wing=peak(nose-.093*h,Math.min(base-4,nose+.04*h),y=>{
      const u=.29;
      return D(u,y)-D(u+.15,y)+.5*(D(u,y)-D(u,y+9))-.025*(y-nose+.038*h)**2;
    });
    const rim=peak(25,43,k=>D(k/100-.05,wing)-D(k/100+.045,wing)-.03*(k-34)**2)/100;
    mark('nose.wing','nose',rim-.035,wing);
    mark('nostril','nose',rim*.79,peak(wing+3,base,y=>D(rim*.79,y-4)-D(rim*.79,y+3)),true);
    const lipAt=(u:number)=>peak(Math.max(riggedEyes?seam-8:Y(.763),base+3),Math.min(under-7,riggedEyes?seam+9:Y(.859)),y=>
      D(u,y-6)+D(u,y+6)-2*D(u,y)-.023*(y-seam)**2);
    const mouth=riggedEyes?seam:lipAt(.225);
    const corner=peak(34,54,k=>{
      const u=k/100;
      return D(u,mouth-6)+D(u,mouth+7)-2*D(u,mouth)-.043*(k-45)**2;
    })/100;
    for(let k=1;k<=4;k++) {
      const u=corner*k/4,y=limit(lipAt(u),mouth-6,mouth+6);
      if(k===4) mark('lip.corner','lip',u,y,true);
      else {
        mark('lip.upper.'+k,'lip',u,Math.max(y-(4-k)*2,base+2),true);
        mark('lip.lower.'+k,'lip',u,y+(4-k)*2.5,true);
      }
    }
    const border=(y:number)=>{
      const centreDepth=D(.12,y);
      for(let j=round(.18*width);j<width;j++) {
        const u=j/width;
        if(D(u,y)<centreDepth-.71*width || D(u-.02,y)-D(u+.02,y)>.29*width) return u;
      }
      return 1;
    };
    // A frontal depth map can stop at the projecting nose instead of
    // the jaw. Trace the mandible in a separate lateral projection.
    const profile=projectHead(head,d.size,side*Math.PI/2,0,.5,1.66,.5);
    const front=z(pad),along=(back:number)=>mid-side*(front-back-d.scale*.5);
    const lateral=(back:number,y:number)=>profile.z[index(along(back),y)]*d.scale;
    // A thick neck can be wider than the jaw. Require a narrowing
    // below the ramus rather than following the widest silhouette.
    const rear=peak(h*.22,h*.43,j=>{
      const w=lateral(j,Y(.78)),drop=w-lateral(j,Y(.884));
      return Math.min(w,.87*width)+limit(drop,-20,.24*width)-.004*(j-h*.32)**2;
    });
    for(let k=0;k<6;k++) {
      const t=k/5,back=mix(rear,.038*h,t);
      const expected=Y(.805+.163*t);
      const y=peak(expected-.051*h,Math.min(expected+.046*h,chin-4),j=>{
        const w=lateral(back,j);
        if(!Number.isFinite(w) || w<.17*width) return -Infinity;
        const bend=limit(lateral(back,j-7)-lateral(back,j+8),0,.19*width);
        return bend-.034*(j-expected)**2-.35*Math.abs(w-width*(.78-.43*t));
      });
      const p=index(along(back),y);
      if(profile.face[p]>=0) marks.push({...profile.anchor(p),name:prefix+'jaw.'+k,region:'jaw',estimated:true});
    }
    const earY=peak(Y(.22),Y(riggedEyes?.607:.65),y=>edge(side,y));
    const radius=edge(side,earY)+side*(mid-centre);
    if(radius>1.16*width) {
      const at=(u:number)=>x(1+(radius/width-1)*u);
      const rimY=(u:number,bottom:boolean)=>{
        const start=peak(Y(.15),Y(.73),j=>Number.isFinite(depth(at(u),j))?-Math.abs(j-earY):-Infinity);
        let y=start;
        const step=bottom?1:-1;
        while(y>Y(.14) && y<Y(.744) && Number.isFinite(depth(at(u),y+step))) y+=step;
        return y;
      };
      add(prefix+'ear.tip','ear',at(.96),mix(rimY(.96,false),rimY(.96,true),.44));
      for(const [k,u] of [.23,.56].entries()) {
        const a=rimY(u,false),b=rimY(u,true);
        add(prefix+'ear.helix.'+k,'ear',at(u),mix(a,b,.12));
        add(prefix+'ear.lower.'+k,'ear',at(u),mix(a,b,.85));
      }
      for(let j=2;j<=20;j++) {
        const u=j/20.5,top=rimY(u,false),bottom=rimY(u,true);
        if(bottom-top<3)continue;
        for(const [k,y] of [top+1,bottom-1].entries()) {
          const i=index(at(u),y);
          if(d.face[i]>=0)rimPoints.set(prefix+j+'.'+k,d.anchor(i));
        }
      }
      add(prefix+'ear.bowl','ear',at(.32),mix(rimY(.32,false),rimY(.32,true),.52),true);
    }
    return {eye,eyeX,corner,mouth,rim,border,radius,radiusSide:(y:number)=>edge(side,y)+side*(mid-centre)};
  });
  const mean=(key:'eye'|'mouth')=>(sides[0][key]+sides[1][key])*.5;
  add('nose.root','nose',centre,mean('eye'));
  add('nose.bridge','nose',centre,mix(mean('eye'),nose,.46));
  add('lip.upper','lip',centre,Math.max(base+2,mean('mouth')-5),true);
  add('lip.lower','lip',centre,mean('mouth')+8,true);
  // Fixed semantic rows and columns form a shared lattice. They follow
  // brow, sockets, alae, mouth and jaw rather than a uniform face crop.
  const stations=[.14*h,(mean('eye')-top)*.83,mean('eye')-top,
    nose-top,mean('mouth')-top,.967*h];
  if(stations.some((y,i)=>i>0 && y-stations[i-1]<.022*h))throw Error('features');
  const knots=[0,10,19,30,39,48];
  for(let row=0;row<=48;row++) {
    const k=knots.findIndex(n=>row<=n && n>0);
    const t=(row-knots[k-1])/(knots[k]-knots[k-1]);
    const y=top+mix(stations[k-1],stations[k],t);
    const widths=sides.map(s=>{
      const end=(y-top)/h;
      const jaw=Math.max(s.border(y)-.085,.64-.38*limit((end-.84)/.12,0,1));
      const extent=(s.radiusSide(y)-4)/width;
      const outer=Math.min(extent,mix(.88,limit(jaw,.21,.88),limit((end-.67)/.13,0,1)));
      const key=mix([.46,.51,s.eyeX,s.rim,s.corner,.16][k-1],[.46,.51,s.eyeX,s.rim,s.corner,.16][k],t);
      return {key:limit(key,.11,outer-.11),outer};
    });
    for(let col=-24;col<=24;col++) {
      const {key,outer}=widths[col<0?0:1],r=Math.abs(col)/12;
      const u=r<=1?key*r:mix(key,outer,r-1);
      dense.push(pick(centre+Math.sign(col)*width*u,y));
    }
  }
  const midZ=depth(centre,mean('eye'))/d.scale-.36;
  return {head,marks,dense,rimPoints,cy:((chin+top)*.5-mid)/d.scale+.5,cz:midZ,span:Math.max(h*1.22,...sides.map(s=>s.radius*2.15))/d.scale};
}

//#GPT: addresses refer to the unmodified imported mesh, in index order.
// Grid rows go from forehead to chin and columns from -X to +X.
export function faceData(map:ReturnType<typeof faceMap>,source:string) {
  return {version:1,source,space:'glTF world rest',triangleIndexBase:0,
    landmarks:map.marks,grid:{rows:49,columns:49,points:map.dense}};
}
