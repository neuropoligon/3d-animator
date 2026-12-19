import { MathUtils, Matrix4, Vector3 } from 'three';

export const defaults = {
  height:175, head:0, neckLength:0, neckWidth:0, shoulders:0,
  chest:0, pelvis:0, arms:0, legs:0, hands:0, feet:0,
};
export type Species = 'goblin'|'orc';
export type Proportions = typeof defaults & {species?:Species;longArms?:number;giant?:number;chitin?:number};
export type Field = keyof typeof defaults;
export const fields = Object.keys(defaults) as Field[];
export const limits:Record<Field,number> = {
  height:35, head:15, neckLength:22, neckWidth:18, shoulders:16, chest:14,
  pelvis:14, arms:20, legs:18, hands:22, feet:18,
};
const smooth = MathUtils.smoothstep;
const clamp = (n:number)=>Math.max(0,Math.min(1,n));
const stature = 1.74688;
export const maxHeight = 272;
const ankle = .0723275, hip = .933315, wrist=.48825;

//#GPT: art-directed adult HM08 growth. Girth changes slowly. Split the remaining
// height between leg shafts and spine, keeping head, hands and feet independent.
function growth(settings:Proportions) {
  const delta=(settings.height-defaults.height)/100;
  // The unedited scan rounds to 175 cm. Ease its 3 mm offset away near the default.
  const target=stature+delta+(defaults.height/100-stature)*smooth(Math.abs(delta),0,.10);
  const ratio=delta/stature;
  const width=1+.40*ratio;
  const stretch=target/width-stature;
  const spine=.38*stretch;
  const length=(slope:number,adjust:number)=>(1+slope*ratio)*(1+adjust/100)/width-1;
  const foot=length(.62,0);
  const leg=(stretch-spine-ankle*foot)/(hip-ankle);
  const p={...settings};
  for(const k of fields) p[k]/=100;
  p.arms=length(1.30,settings.arms);
  p.hands=length(.68,settings.hands);
  p.feet=length(.62,settings.feet);
  p.legs=(1+leg)*(1+p.legs)-1;
  p.head=length(.14,settings.head);
  const lift=(hip-ankle)*p.legs+ankle*p.feet;
  const neckRise=.100*p.neckLength;
  // Manual changes to head, neck or leg ratios must still respect the selected height.
  const scale=target/(stature+lift+spine+neckRise+.146*p.head);
  return {p,lift,neckRise,spine,scale};
}

//#GPT: one rest-space displacement field for body, eyes and joint pivots on the HM08 male.
// Distances use the neutral A-pose in metres. Length changes stop at the wrist and ankle.
export function proportionField(settings:Proportions) {
  const {p,lift,neckRise,spine,scale}=growth(settings);
  const neutral=fields.every(k=>settings[k]===defaults[k]);

  function move(v:Vector3) {
    const {x,y,z}=v;
    const a=Math.abs(x), s=Math.sign(x);
    // Carry the entire arm with the clavicle. Stretching at wrist height would
    // pull the hands down and shear the forearms in the neutral A-pose.
    const arm=y>.84 && y<1.51 ? smooth(a,.135+.56*Math.max(0,1.30-y),.228+.56*Math.max(0,1.30-y)) : 0;
    const trunk=clamp((y-.95)/.445);
    let dx=0, dy=lift+spine*(trunk+(1-trunk)*arm), dz=0;
    if(y<1.23 && a<.30) {
      // The centre of the pelvis stays on the symmetry plane.
      const flank=1-smooth(y,.95,1.22);
      const width=.109765;
      const blend=smooth(y,.52,.89);
      dx+=p.pelvis*flank*((1-blend)*width*smooth(a,0,.088)+blend*a*smooth(a,0,.07));
      if(y<hip) {
        // Follow both slanted leg axes, including the forward offset of the kneecap.
        const thigh=clamp((hip-y)/(hip-.5072175));
        const shin=clamp((.5072175-y)/(.5072175-ankle));
        dx+=p.legs*(.0427625*thigh+.04383*shin)*smooth(a,0,.082);
        dz+=p.legs*(.03458*thigh-.011835*shin);
        dy-=p.legs*Math.min(hip-ankle,hip-y);
        const foot=1-smooth(y,ankle,.17);
        dx+=p.feet*(a-.19636)*foot;
        dy+=p.feet*(y-ankle)*foot;
        dz+=p.feet*(z-.01892)*foot;
      }
    }
    if(y>1.41) {
      const head=smooth(y,1.474,1.574);
      const neck=smooth(y,1.415,1.492)*(1-smooth(y,1.51,1.576))*(1-smooth(a,.051,.104));
      const narrow=1-smooth(a,.099,.156);
      dx+=a*(p.head*head+p.neckWidth*neck);
      dy+=neckRise*smooth(y,1.46,1.56)*narrow+p.head*(y-1.601)*head;
      dz+=p.head*(z-.047)*head+p.neckWidth*(z-.016)*neck;
    }
    if(y>.84 && y<1.51) {
      const shoulder=smooth(y,1.10,1.415)*(1-smooth(y,1.43,1.50));
      dx+=p.shoulders*.18817*(arm+(1-arm)*smooth(a,.035,.205)*shoulder);
      const chest=smooth(y,1.03,1.24)*(1-smooth(y,1.33,1.47))*(1-arm);
      dx+=a*p.chest*chest;
      dz+=(z-.012)*.72*p.chest*chest;
      // Project onto the two different limb axes instead of stretching across the elbow.
      const upper=clamp(((a-.18817)*.16711-(y-1.3996)*.19161-(z-.02142)*.00219)/.06464);
      const lower=clamp(((a-.35529)*.13296-(y-1.20799)*.12645+(z-.01923)*.18760)/.06886);
      const along=p.arms*arm;
      dx+=along*(.16711*upper+.13296*lower);
      dy-=along*(.19161*upper+.12645*lower);
      dz+=along*(-.00219*upper+.18760*lower);
      const hand=p.hands*arm*smooth(lower,.69,1);
      dx+=hand*(a-wrist);
      dy+=hand*(y-1.08154);
      dz+=hand*(z-.20683);
    }
    return v.set(x+s*dx,y+dy,z+dz);
  }

  // With both feet planted, horizontal hip travel must follow the leg length as well.
  function rootDepth(z:number,rest:number,clip:string) {
    return clip==='Squat' ? z+(z-rest)*p.legs : z;
  }
  const supportChanged=!!(p.legs || p.feet || p.pelvis);
  // //#GPT: expose the linear components for independent Godot morphs.
  const factors=fields.map(k=>k==='height'?spine:p[k]);
  return {move,scale,neutral,supportChanged,rootDepth,factors};
}
export type FieldMap = ReturnType<typeof proportionField>;

//#GPT: translate each bind pivot, retaining its original local axes, hierarchy and skin weights.
export function resizeSkeleton(inverses:Matrix4[],parents:number[],shape:FieldMap) {
  const pivots=inverses.map(m=>new Vector3().setFromMatrixPosition(m.clone().invert()));
  const moved=pivots.map(v=>shape.move(v.clone()));
  const inverse=inverses.map((m,i)=>m.clone().multiply(
    new Matrix4().makeTranslation(pivots[i].clone().sub(moved[i]))));
  const local=moved.map((p,i)=>parents[i]<0?p:p.clone().applyMatrix4(inverse[parents[i]]));
  return {inverse,local};
}

//#GPT: rotate the authored shading with the surface without accentuating UV cuts.
export function surfaceNormals(points:Float32Array,index:ArrayLike<number>) {
  const normals=new Float32Array(points.length);
  const first=new Vector3(),u=new Vector3(),v=new Vector3();
  for(let i=0;i<index.length;i+=3) {
    first.fromArray(points,3*index[i]);
    u.fromArray(points,3*index[i+1]).sub(first);
    v.fromArray(points,3*index[i+2]).sub(first);
    u.cross(v);
    for(let j=i;j<i+3;j++) {
      const k=3*index[j];
      normals[k]+=u.x;
      normals[k+1]+=u.y;
      normals[k+2]+=u.z;
    }
  }
  for(let i=0;i<points.length;i+=3) u.fromArray(normals,i).normalize().toArray(normals,i);
  return normals;
}

//#GPT: move the rest mesh and retain the independent relative physique targets.
export function reshapeSurface(map:FieldMap,positions:Float32Array,normals:Float32Array,index:ArrayLike<number>,
  originalNormals:Float32Array,out:Float32Array,shading:Float32Array) {
  const pt=new Vector3(),before=new Vector3();
  for(let i=0;i<positions.length;i+=3) map.move(pt.fromArray(positions,i)).toArray(out,i);
  const changed=surfaceNormals(out,index);
  for(let i=0;i<positions.length;i+=3) {
    pt.fromArray(normals,i).add(before.fromArray(changed,i)).sub(before.fromArray(originalNormals,i));
    pt.normalize().toArray(shading,i);
  }
}
