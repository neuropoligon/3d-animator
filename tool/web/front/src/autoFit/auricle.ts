import {Vector3} from 'three';
import {smooth,type Anatomy} from './anatomy';
import {projectHead,type Head} from './faceSurface';
import {patchFit} from './patchFit';

//#GPT: sample the front of the ear bowl from the lateral view.
// Apply the same monotone depth map to visible and recessed layers.
export function auricle(head:Head,a:Anatomy,b:Anatomy,h:number){
  const scale=h/head.unit,n=432;
  const sides=[-1,1].map(side=>projectHead(head,n,side*Math.PI/2,0,.54*scale,.72*scale));
  const step=sides[0].scale*scale;
  const depth=(p:Vector3)=>{
    const sign=Math.sign(p.x),view=sides[sign>0?1:0];
    const x=n/2-step*sign*(p.z-b.frame.head.z/h),y=n/2+step*(p.y-.54);
    if(x<12||x>n-13||y<12||y>n-13)return NaN;
    let sum=0,mass=0;
    for(let i=Math.floor(x)-10;i<=x+11;i+=2)for(let j=Math.floor(y)-10;j<=y+11;j+=2){
      const z=view.z[j*n+i]/scale+sign*b.frame.head.x/h;
      if(!Number.isFinite(z)||z<.14)continue;
      const w=Math.exp(-((i-x)**2+(j-y)**2)/48);
      sum+=z*w;mass+=w;
    }
    return mass?sum/mass:NaN;
  };
  return (rest:Vector3[],d:Vector3[],adj:Set<number>[],tri:Uint32Array)=>{
    const base=d.map(v=>v.clone());
    const p=new Vector3(),weight=new Float32Array(d.length);
    const count=[0,0],deep=[0,0],sidesOfVertex=new Uint8Array(d.length);
    for(let i=0;i<d.length;i++){
      a.local(p.addVectors(rest[i],d[i]));
      p.setY(1-p.y).divideScalar(h);
      const x=Math.abs(p.x),{y,z}=p;
      if(x<.11 || y<.275||y>.765 ||z<-.106||z>.252)continue;
      const goal=depth(p);
      if(!Number.isFinite(goal))continue;
      const w=smooth(x,.117,.20)*smooth(y,.275,.396)*(1-smooth(y,.64,.765))*
        smooth(z,-.106,-.012)*(1-smooth(z,.19,.252));
      const surface=goal-x;
      const side=p.x>0?1:0;
      sidesOfVertex[i]=side;
      if(x>.16 && z>.108 && z<.17 && y>.47 && y<.6){
        count[side]++;
        if(surface>.024)deep[side]++;
      }
      const forward=smooth(z,.018,.089)*(1-smooth(y,.574,.628))*(1-smooth(x,.314,.37));
      weight[i]=w*forward;
      if(weight[i]<.001)continue;
      p.x+=Math.sign(p.x)*weight[i]*.984*surface;
      p.multiplyScalar(h);
      d[i].copy(a.world(p.setY(1-p.y))).sub(rest[i]);
    }
    // A deep, narrow indentation between temple and tragus is different
    // from the normal ear canal. Require a cluster on that side.
    const needsFit=deep.map((n,k)=>n>=Math.max(3,.06*count[k]));
    for(let i=0;i<d.length;i++)if(weight[i] && !needsFit[sidesOfVertex[i]]){
      d[i].copy(base[i]);weight[i]=0;
    }
    if(!needsFit.some(Boolean))return;
    patchFit(rest,d,base,adj,tri,a.height,weight,(i,v)=>{
      a.local(p.addVectors(rest[i],v));p.setY(1-p.y).divideScalar(h);
      const goal=depth(p);
      if(!Number.isFinite(goal))return;
      p.x+=Math.sign(p.x)*weight[i]*(goal-Math.abs(p.x))*.85;
      p.multiplyScalar(h);
      v.copy(a.world(p.setY(1-p.y))).sub(rest[i]);
    });
  };
}
