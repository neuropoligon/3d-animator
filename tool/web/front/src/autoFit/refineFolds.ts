import {Vector3} from 'three';
import {smooth,clamp,type Anatomy} from './anatomy';
import {projectHead,type Head} from './faceSurface';
import {fitDetail} from './fitDetail';

//#GPT: sample a continuous depth profile with a small footprint. Do not
// interpolate across missing pixels or into the hollow behind the eyelid.
function profile(head:Head,b:Anatomy,h:number,side:number) {
  const scale=h/head.unit,n=432;
  const centre=side?.545:.435;
  const angle=side*Math.PI/2,sin=Math.sin(angle),cos=Math.cos(angle);
  const view=projectHead(head,n,angle,0,centre*scale,.72*scale);
  const step=view.scale*scale;
  return (p:Vector3)=>{
    const x=n/2+step*((p.x-b.frame.head.x/h)*cos-(p.z-b.frame.head.z/h)*sin);
    const y=n/2+step*(p.y-centre);
    if(x<10 || x>n-11 || y<10 || y>n-11)return NaN;
    let sum=0,mass=0;
    for(let i=Math.floor(x)-6;i<=x+7;i+=2)for(let j=Math.floor(y)-6;j<=y+7;j+=2){
      const z=view.z[j*n+i]/scale+(sin*b.frame.head.x+cos*b.frame.head.z)/h;
      if(!Number.isFinite(z)||z<.14)continue;
      const w=Math.exp(-((i-x)**2+(j-y)**2)/24);
      sum+=z*w;mass+=w;
    }
    return mass>1?sum/mass:NaN;
  };
}

//#GPT: align the arch and the overlapping upper lid to a common brow
// surface. Keep eye geometry and the mobile margin out of the ear pass.
export function refineFolds(head:Head,a:Anatomy,b:Anatomy,h:number,rise:number){
  const correction=smooth(rise,.008,.042);
  const front=profile(head,b,h,0),left=profile(head,b,h,-1),right=profile(head,b,h,1);
  const oblique=[profile(head,b,h,-.5),profile(head,b,h,.5)];
  return (rest:Vector3[],d:Vector3[],adj:Set<number>[],tri:Uint32Array,skin:boolean)=>{
    const active:number[]=[],weight=new Float32Array(d.length),ear=new Uint8Array(d.length);
    const points:Vector3[]=[],next:Vector3[]=[],base:Vector3[]=[];
    for(let i=0;i<d.length;i++){
      const p=a.local(new Vector3().addVectors(rest[i],d[i]));
      points[i]=p.setY(1-p.y).divideScalar(h);
      const x=Math.abs(p.x),{y,z}=p;
      const pin=skin?smooth(x,.155,.264)*smooth(y,.245,.391)*(1-smooth(y,.65,.748))*
        smooth(z,-.18,-.082)*(1-smooth(z,.154,.226)):0;
      const brow=correction*smooth(y,.245,.348)*(1-smooth(y,.444,.486))*
        (1-smooth(x,.205,.285))*smooth(z,.32,.446);
      ear[i]=pin>0?1:0;
      weight[i]=Math.max(pin,brow);
      if(weight[i]>.0001 && adj[i].size){active.push(i);next[i]=p.clone();}
    }
    if(!active.length)return;
    for(const v of d)base.push(v.clone());
    const avg=new Vector3();
    for(let pass=0;pass<14;pass++){
      for(const i of active){
        const p=points[i],w=weight[i],out=next[i];
        const pin=ear[i],sign=Math.sign(p.x);
        let sum=0;
        avg.setScalar(0);
        for(const j of adj[i]){
          const t=1/Math.max(.002,points[j].distanceTo(p));
          sum+=t;avg.addScaledVector(points[j],t);
        }
        out.copy(p);
        if(pin)out.lerp(avg.divideScalar(sum),w*.064);
        const goal=pin?(sign<0?left:right)(out):front(out);
        if(!Number.isFinite(goal))continue;
        if(pin){
          out.x+=sign*w*.43*clamp(goal-Math.abs(out.x),-.03,.03);
          const side=oblique[sign>0?1:0](out);
          const exposed=smooth(Math.abs(out.x),.277,.344)*smooth(out.z,.035,.092);
          if(Number.isFinite(side))out.z+=w*exposed*.11*clamp(Math.SQRT2*side-Math.abs(out.x)-out.z,-.04,.04);
        }
        else {
          const gain=skin?.19:.24;
          const diff=goal-out.z-(skin?0:.001);
          out.z+=w*gain*clamp(diff,-.008,.009);
        }
      }
      for(const i of active)points[i].copy(next[i]);
    }
    for(const i of active){
      const q=points[i],x=Math.abs(q.x);
      if(ear[i]){
        const original=a.local(avg.addVectors(rest[i],base[i])).divideScalar(h);
        const outer=smooth(Math.abs(original.x),.308,.359);
        q.x+=outer*(original.x-q.x);
        q.z+=outer*(original.z-q.z)*.62;
      }else if(skin){
        const arch=.49-.48*x;
        const pad=smooth(x,.035,.092)*(1-smooth(x,.139,.177))*(1-smooth(Math.abs(q.y-arch),.006,.051));
        q.z+=correction*.004*pad*smooth(q.z,.38,.48);
      }else if(!skin){
        const pad=smooth(x,.033,.08)*(1-smooth(x,.143,.177))*(1-smooth(Math.abs(q.y-(.49-.48*x)),.01,.04));
        q.z-=correction*.0062*pad*smooth(q.z,.42,.49);
      }
      const p=q.multiplyScalar(h);
      d[i].copy(a.world(p.setY(1-p.y))).sub(rest[i]);
    }
    fitDetail(rest,d,base,tri,active,a.height);
  };
}
