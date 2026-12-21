import type {Depth} from './faceSurface';

//#GPT: render the measured surface in neutral clay with the same lighting
// on every model. A short depth stencil keeps the creases visible.
export function shade({size:n,z,scale}:Depth) {
  const rgba=new Uint8ClampedArray(n*n*4);
  for(let i=0;i<z.length;i++) {
    const h=z[i];
    rgba[4*i+3]=255;
    if(!Number.isFinite(h)) {rgba.set([17,27,40],4*i);continue;}
    const r=Math.max(1,Math.round(scale*.007));
    const d=(j:number)=>Math.max(-3,Math.min(3,((z[j]??h)-h)*scale/r));
    const x=(d(-r+i)-d(i+r))*.5,y=(d(i-n*r)-d(i+n*r))*.5;
    const diffuse=Math.max(0,(.64-.42*x-.63*y)/Math.hypot(x,y,1));
    let cavity=0;
    for(const k of [3*r,3*n*r,8*r,8*n*r]) cavity+=Math.max(0,d(i+k)+d(i-k));
    const light=Math.max(.12,.37+.64*diffuse-.032*cavity);
    rgba[4*i]=210*light;rgba[4*i+1]=218*light;rgba[4*i+2]=230*light;
  }
  return rgba;
}
