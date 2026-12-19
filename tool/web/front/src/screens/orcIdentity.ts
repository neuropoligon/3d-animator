import { MathUtils, Vector3 } from 'three';
import type { Face } from './faceShape';
import { nasal, pinna } from './faceTraits';
import type { Arch } from './liveTeeth';
import type { Kit } from './insertKit';

const ramp=MathUtils.smoothstep;
const side=(x:number)=>x>=0 ? 1 : -1;
const eye=(s:number)=>s>0 ? [.02403,.93357,.0692] : [-.02356,.9345,.0682];

//#GPT: the fitted orc has a different nose bridge, ear axis, orbital centres and jaw.
// Work in the orc's bind space, including its lid surfaces and external tusk roots.
export function orcIdentity(v:Vector3,f:Face,tooth=false) {
  const {x,y,z}=v,a=Math.abs(x),s=side(x);
  if(y<.80 || y>1 || a>.106) return v;
  if(!tooth) {
    if((f.earStyle || f.ears || f.earSize || f.earAngle) && a>.048 && y>.90 && z<.043) {
      const pin=ramp(a,.048,.065)*ramp(y,.90,.925)*(1-ramp(z,.026,.043));
      const local=new Vector3(s*(.055+(a-.055)*1.48),.921+(y-.932)*1.04,-.011+(z-.025)*1.97);
      const old=local.clone();
      pinna(local,f);
      local.sub(old);
      v.x+=local.x*pin*.65; v.y+=local.y*pin*.78; v.z+=local.z*pin*.53;
    }
    if(a<.024 && y>.898 && z>.075 && (f.nose || f.noseTip || f.noseWidth)) {
      const local=new Vector3(x,.904+(y-.914)*1.32,.077+(z-.093)*1.22);
      const d=nasalDelta(local,f);
      const gain=.74*ramp(y,.898,.912)*(1-ramp(y,.93,.946))*ramp(z,.075,.088)*(1-ramp(a,.015,.024));
      v.x+=d.x*gain; v.y+=d.y*gain; v.z+=d.z*gain;
    }
    const [ex,ey,ez]=eye(s);
    const dx=x-ex,dy=y-ey;
    const orbit=(1-ramp(Math.abs(dx),.010,.023))*(1-ramp(Math.abs(dy),.010,.026))*ramp(z,.042,.058);
    const angle=s*f.tilt*.0014,k=1+f.eyeSize*.0015;
    const u=k*Math.cos(angle)-1,w=k*Math.sin(angle);
    v.x+=orbit*(dx*u-dy*w+s*f.spacing*.000024);
    v.y+=orbit*(dy*u+dx*w);
    v.z+=orbit*(z-ez)*(k-1);
    const cheek=ramp(a,.018,.036)*(1-ramp(a,.052,.069))*ramp(z,.03,.065);
    const bag=Math.exp(-(((y-.918)/.006)**2+((a-.029)/.015)**2));
    v.y-=f.age*.000008*(4*cheek*Math.exp(-(((y-.893)/.024)**2))+1.4*bag);
    v.z+=f.age*.000008*(2*bag-2.8*cheek*Math.exp(-(((y-.902)/.014)**2)));
  }
  const lower=ramp(y,.80,.85)*(1-ramp(y,.90,.923))*(1-ramp(a,.047,.085))*ramp(z,-.014,.021);
  const lip=ramp(y,.851,.87)*(1-ramp(y,.90,.915))*(1-ramp(a,.036,.058))*ramp(z,.034,.064);
  v.x+=x*(lower*f.jaw*.0011+lip*f.mouth*.00072);
  return v;
}

function nasalDelta(p:Vector3,f:Face) {
  const original=p.clone();
  nasal(p,f);
  return p.sub(original);
}

//#GPT: move the actual eye pivots from their pilot coordinates into the fitted sockets.
export function orcPivot(v:Vector3,f:Face,name:string) {
  if(name.endsWith('Eye')) {
    const [x,y,z]=eye(side(v.x));
    v.set(x,y,z);
  } else {
    v.set(v.x*1.48,v.y+.007,v.z+.026);
  }
  return orcIdentity(v,f);
}

//#GPT: retain the generated crowns, gaps, enamel and vertex order. The first target
// on the evolved dental insert is the lean-cheek correction, not the goblin jaw arc.
function fitArch(arch:Arch,upper:boolean):Arch {
  const pos=arch.pos.slice(),normals=arch.normals.slice();
  const dn=new Float32Array(pos.length),delta=new Float32Array(pos.length);
  const n=new Vector3(), scale=new Vector3(1.45,1.45,1.03);
  for(let i=0;i<pos.length;i+=3) {
    const x=pos[i],y=pos[i+1],z=pos[i+2];
    const external=i/3>=arch.crowns;
    const base=upper ? .883895 : .884687;
    const anchor=upper ? .891 : .889;
    const back=.057-z;
    pos[i]=x*1.45+.00065;
    pos[i+1]=anchor+(y-base)*(external?1.12:1.45)+back*.15;
    pos[i+2]=.084-back*1.03;
    if(external && !upper) {
      // The mature outer tusks have their own fitted sockets. Keep the pilot pair
      // as the shorter inner canines, avoiding two coincident outer pairs.
      pos[i]=side(x)*(.014+.28*(Math.abs(x)-.014));
      pos[i+1]=.879+(y-base)*.64;
      pos[i+2]=.082+(z-.057)*.64;
    }
    n.fromArray(normals,i).divide(scale).normalize().toArray(normals,i);
    delta[i]=-.0056*side(x)*ramp(Math.abs(pos[i]),.010,.023)*(1-ramp(pos[i+2],.054,.080));
  }
  return {...arch,pos,normals,delta,dn};
}

export function orcKit(kit:Kit):Kit {
  const teeth=kit.teeth;
  if(!teeth) return kit;
  return {eyes:kit.eyes,teeth:Object.fromEntries(Object.entries(teeth)
    .map(([name,arch])=>[name,arch && fitArch(arch,name==='Teeth_Upper')]))};
}
