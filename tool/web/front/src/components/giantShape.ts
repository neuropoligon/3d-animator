import { MathUtils, type Vector3 } from 'three';

const smooth=MathUtils.smoothstep;
const bell=(v:number,mid:number,width:number)=>Math.exp(-(((v-mid)/width)**2));

//#GPT: fit deltoids and wrists to the overpower sections in bind space. Growth
// follows the limb axes so the same map can move joints, skin and inserts.
// The orc already has most of the target volume. Keep a smaller residual there.
export function giantOffset(v:Vector3, weight:number, orc:boolean) {
  const {x,y,z}=v, a=Math.abs(x);
  const gain=weight*(orc ? .22 : 1);
  let dx=0,dy=0,dz=0;
  if(y<.64) {
    // Bias thigh mass outwards, leaving the crotch and inside seam clear.
    const thigh=smooth(y,.31,.46)*(1-smooth(y,.52,.63));
    const leg=smooth(y,.058,.14)*(1-smooth(y,.29,.46));
    const axis=.077+.009*smooth(.54-y,0,.21)+.042*smooth(.335-y,0,.245);
    const outer=smooth(a,axis-.045,axis+.05);
    dx+=thigh*(.030*outer+.005*smooth(a,0,.065));
    dx+=leg*((a-axis)*(.37+.19*bell(y,.167,.064))+.012)*smooth(a,0,.055);
    const center=-.01-.031*smooth(.335-y,0,.245);
    dz+=(z-center)*(.21*thigh+leg*(.27+.28*bell(y,.17,.07)));
  }
  if(y>.52) {
    const arm=smooth(a,orc ? .115 : .074,orc ? .188 : .143)*smooth(y,.63,.735);
    const trunk=smooth(y,.52,.62)*(1-smooth(y,.81,.88))*(1-arm);
    dx+=a*trunk*(.095+.16*bell(y,.707,.054));
    dz+=(z+.017)*trunk*(.19+.13*smooth(-z,0,.067));
    // Blend the upper back into the neck below the jaw.
    // The chin lies at the same height as the nape, but ahead of the neck.
    const nape=1-smooth(z,-.048,.002);
    const neck=bell(y,.84,.053)*(1-smooth(y,.85,.888))*(1-smooth(a,.051,.098))
      *(1-smooth(z,-.009,.022));
    const trap=bell(a,.043,.052)*bell(y,.837,.058)*(1-smooth(y,.85,.923))*nape;
    // Rise towards the neck, leaving the rear outline sloped in profile.
    dy+=trap*(.032-.019*smooth(-z,.048,.087));
    dz+=.018*smooth(y,.755,.855)*(1-smooth(a,.091,.149));
    dx+=smooth(a,0,.041)*(.010*neck+.008*trap);
    dz+=neck*((z+.024)*.17-.006*nape);
    // Give the upper abdomen three shallow paired ridges below the chest.
    // Fade down to zero before the waistband and outside the rectus.
    const front=smooth(z,.006,.043)*(1-smooth(a,.036,.069));
    if(front && y<.76) {
      const row=bell(y,.621,.018)+bell(y,.658,.017)+bell(y,.695,.016);
      dz+=front*(.009*row*bell(a,.023,.022)-.003*bell(a,0,.006)*bell(y,.68,.06));
    }
    dz-=.005*trap*nape;
    // Keep the rib cage behind the pecs in side view.
    dz+=front*(.009*bell(y,.764,.036)-.013*bell(y,.699,.041));
    dz-=.007*trunk*nape*bell(y,.683,.056);
    if(arm) {
      const t=orc ? a*.81 : a;
      const upper=smooth(t,.097,.233), fore=smooth(t,.233,.352);
      const cy=.785-.005*upper+.001*fore;
      const cz=orc ? -.018 : -.033-.013*upper+.015*fore;
      const volume=arm*(.54+.12*bell(t,.17,.05)-.16*bell(t,.26,.038)
        +.18*bell(t,.32,.034))*(1-smooth(t,.335,.425));
      // Keep the bottom of the triceps level with the armpit.
      dy+=volume*(y-cy)-arm*.012*smooth(t,.30,.405);
      dy+=arm*(.010*bell(t,.134,.063)*(1-smooth(y,.748,.78))
        +.004*bell(t,.148,.055)*smooth(y,.777,.82)
        -.006*bell(t,.335,.017)+.004*bell(t,.313,.018)
        +.003*bell(t,.17,.052));
      // Round the cap across the upper arm, including the outer edge where
      // the deltoid joins the biceps. Leave the underside of the armpit free.
      const cap=bell(t,.122,.043)*smooth(y,.763,.81);
      dx+=.009*cap;
      dy+=.005*cap+.009*bell(t,.16,.030)*smooth(y,.779,.808);
      dz+=.15*cap*(z-cz);
      // Fill the concave break just before the hand. Carry the taper into
      // the palm but keep the finger joints clear of the radial expansion.
      const wrist=bell(t,.353,.028);
      const taper=1-smooth(t,.378,.425);
      const cuff=(.25*bell(t,.357,.05)+.10*bell(t,.292,.04))*taper;
      dy+=cuff*(y-.783)-.007*wrist
        +.007*bell(t,.330,.021)*(1-smooth(y,.755,.78))
        -.006*bell(t,.346,.015)*(1-smooth(y,.763,.78))
        +.008*bell(t,.319,.018)*smooth(y,.779,.8);
      dz+=(volume+cuff)*(z-cz)+.004*bell(t,.341,.015)*smooth(z,-.024,.001);
    }
  }
  // Protect the jaw, lips, mouth inserts and eyes from every torso term.
  // All receive the same rigid forward translation, even under the chin.
  const face=smooth(y,.803,.845)*smooth(z,-.024,.018)*(1-smooth(a,.055,.092));
  dx*=1-face;
  dy*=1-face;
  dz=MathUtils.lerp(dz,.018,face);
  v.x+=Math.sign(x)*dx*gain;
  v.y+=dy*gain;
  v.z+=dz*gain;
  return v;
}
