import { giantOffset } from './giantShape';
import { MathUtils, Vector3 } from 'three';
import { defaults, fields, limits, type FieldMap, type Proportions, type Species } from './humanProportions';

// //#GPT: append the evolution field only to the fantasy rigs. The human profile
// keeps its original eleven channels and the same indices for animation export.
export const fantasyFields=[...fields,'longArms' as const,'giant' as const,'chitin' as const];
export const fantasyLimits={...limits,longArms:100,giant:100,chitin:100};
export const bases:Record<Species,Proportions>={
  goblin:{...defaults,species:'goblin',height:100,longArms:0,giant:0,chitin:0},
  orc:{...defaults,species:'orc',height:100,longArms:0,giant:0,chitin:0},
};

// Pilot measurements in metres, taken from each inverse bind, not the posed mesh.
const profiles={
  goblin:{
    hip:.54598, knee:.33570, ankle:.09, footX:.128, footZ:-.04117,
    thighX:.00853, shinX:.04297, thighZ:.00203, shinZ:-.03283,
    arm:.097, elbow:.233, wrist:.352, wristY:.782, wristZ:-.03093,
    upperY:-.029, lowerY:.001, upperZ:-.01270, lowerZ:.01502,
    crown:.999512, sole:0, growth:.19,
  },
  orc:{
    hip:.536, knee:.296, ankle:.081, footX:.121, footZ:-.036,
    thighX:.022, shinX:.022, thighZ:-.005, shinZ:-.024,
    arm:.156, elbow:.291, wrist:.43398, wristY:.77399, wristZ:-.00691,
    upperY:-.018, lowerY:-.00801, upperZ:-.005, lowerZ:.03309,
    crown:.999403, sole:.003915, growth:.105,
  },
};
const smooth=MathUtils.smoothstep;
const clamp=(x:number)=>Math.max(0,Math.min(x,1));

//#GPT: chitin moves skin only. Keep the shared field index in both palettes.
// The same displacement applies to all inserts, morph endpoints and skeleton pivots.
export function fantasyField(p:Proportions):FieldMap {
  const species=p.species!;
  const orc=species==='orc', r=profiles[species];
  const reach=clamp((p.longArms??0)/100);
  const giant=clamp((p.giant??0)/100);
  const chitin=clamp((p.chitin??0)/100);
  const neutral=!chitin && !giant && !reach && fields.every(k=>p[k]===bases[species][k]);
  const height=p.height/100;
  const grow=r.growth*Math.log(height)/Math.log(3);
  const legs=(1+grow)*(1+p.legs/100)-1;
  const arms=(1+grow*1.12)*(1+p.arms/100)-1;
  const feet=(1+grow*.22)*(1+p.feet/100)-1;
  const hands=(1+grow*.32)*(1+p.hands/100)-1;
  const head=(1-grow*.88)*(1+p.head/100)-1;
  const spine=.24*grow*.68;
  const neckRise=.050*p.neckLength/100;
  const lift=(r.hip-r.ankle)*legs+(r.ankle-r.sole)*feet;
  const shoulder=r.arm*(p.shoulders/100+grow*(orc ? .60 : .25));
  const size=r.crown-r.sole+lift+spine+neckRise+head*(r.crown-.877);
  // Preserve the imported 100 cm mesh exactly, including its millimetre rounding.
  const scale=(height+(r.crown-r.sole-1)*(1-smooth(Math.abs(height-1),0,.1)))/size;
  function move(v:Vector3) {
    const {x,y,z}=v;
    const a=Math.abs(x), sign=Math.sign(x);
    let dx=0,dy=lift,dz=0;
    if(y<.71) {
      const pelvis=(1-smooth(y,.56,.71))*p.pelvis/100;
      dx+=pelvis*MathUtils.lerp(.077*smooth(a,0,.068),a,smooth(y,.35,.55));
      if(y<r.hip) {
        const thigh=clamp((r.hip-y)/(r.hip-r.knee));
        const shin=clamp((r.knee-y)/(r.knee-r.ankle));
        dx+=legs*(r.thighX*thigh+r.shinX*shin)*smooth(a,0,.068);
        dz+=legs*(r.thighZ*thigh+r.shinZ*shin);
        dy-=legs*Math.min(r.hip-r.ankle,r.hip-y);
        const foot=feet*(1-smooth(y,r.ankle,.17));
        dx+=foot*(a-r.footX);
        dy+=foot*(y-r.ankle);
        dz+=foot*(z-r.footZ);
      }
    }
    const limb=smooth(a,r.arm*.74,r.arm+.042)*smooth(y,.633,.745);
    const trunk=clamp((y-.56)/.24);
    dy+=spine*(trunk+(1-trunk)*limb);
    if(y>.56) {
      const collar=smooth(y,.675,.79)*(1-smooth(y,.805,.855));
      dx+=shoulder*(limb+(1-limb)*collar*smooth(a,.036,r.arm));
      const chest=smooth(y,.56,.70)*(1-smooth(y,.762,.82))*(1-limb)*p.chest/100;
      dx+=a*chest;
      dz+=(z+.015)*.68*chest;
      const upper=clamp((a-r.arm)/(r.elbow-r.arm));
      const lower=clamp((a-r.elbow)/(r.wrist-r.elbow));
      dx+=limb*arms*((r.elbow-r.arm)*upper+(r.wrist-r.elbow)*lower);
      dy+=limb*arms*(upper*r.upperY+lower*r.lowerY);
      dz+=limb*arms*(upper*r.upperZ+lower*r.lowerZ);
      // The long-arm references gain most of their span between elbow and wrist.
      // Keep joint centres and the palm rigid instead of stretching the fingers.
      if(reach && limb) {
        const humerus=clamp((a-r.arm-.014)/(r.elbow-r.arm-.025));
        const forearm=clamp((a-r.elbow-.011)/(r.wrist-r.elbow-.023));
        dx+=limb*reach*(orc ? .052*humerus+.091*forearm : .067*humerus+.1295*forearm);
      }
      const hand=hands*limb*smooth(a,r.wrist-.047,r.wrist);
      dx+=hand*(a-r.wrist);
      dy+=hand*(y-r.wristY);
      dz+=hand*(z-r.wristZ);
    }
    if(y>.79) {
      const centre=1-smooth(a,.066,.132);
      const skull=smooth(y,.827,.868);
      const neck=smooth(y,.79,.832)*(1-skull)*centre*p.neckWidth/100;
      const gain=head*skull*(1-smooth(a,.094,.145));
      dx+=a*(gain+neck);
      dy+=neckRise*smooth(y,.806,.866)*centre+gain*(y-.877);
      dz+=gain*(z-.004)+neck*(z+.028);
    }
    if(giant) giantOffset(v,giant,orc);
    return v.set(v.x+sign*dx,v.y+dy,v.z+dz);
  }
  const rootDepth=(z:number,rest:number,clip:string)=>clip==='Squat'?z+(z-rest)*legs:z;
  // //#GPT: coefficients follow the same field order as the HM08 exporter.
  const factors=[spine,head,p.neckLength/100,p.neckWidth/100,shoulder/r.arm,
    p.chest/100,p.pelvis/100,arms,legs,hands,feet,reach,giant,chitin];
  return {move,scale,neutral,rootDepth,factors,supportChanged:!!(legs || feet || p.pelvis)};
}
