import { BufferGeometry, Float32BufferAttribute, Vector3 } from 'three';
import { addTusks } from './liveTusks';
import type { Parts } from './PartFields';

export interface Arch {
  crowns: number; pos: Float32Array; normals: Float32Array; uv: Float32Array; indices: Uint16Array;
  delta: Float32Array; dn: Float32Array; map: HTMLCanvasElement;
}

//#GPT: generate the arch in the pilot's bind space for both interactive rendering and GLB.
// Matches the crown profiles and arch proportions in blender_face_parts.py.
export function makeArch(q: Parts, upper: boolean, ogre=0): Arch | null {
  const pos:number[]=[], indices:number[]=[], uv:number[]=[];
  const widths=[4.6,4.6,4.4,4,4,5.5,5.5,5.5].slice(0,q.per_side);
  const sum=widths.reduce((a,b)=>a+b,0);
  const missing=new Set(q.missing.toUpperCase().replace(/ /g,'').split(','));
  let seed=(q.seed + (upper?11:97))>>>0;
  const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
  const sideX=(u:number)=>25*Math.sin(u*Math.PI/2)**.9;
  const depth=(u:number)=>42.5*u**1.8;
  const dir=upper?-1:1, scale=.000788879;
  const add=(x:number,y:number,z:number,shade:number)=>{
    pos.push(x*scale+(upper?-.000005204:-.000055921),y*scale+(upper?.883895338:.884687314),
      (upper?.056672506:.057409656)-z*scale);
    uv.push(shade,.5);
  };
  const skipped = widths.map((_,i)=>missing.has(String(i+1)) || missing.has((upper?'U':'L')+(i+1)));
  const volume=q.t_volume;
  // Rounded arch behind the crowns. At zero relief this is the only visible surface.
  if(volume<1) {
    const thick=1.1*(2-volume), height=5.2*q.t_height;
    const profile=[[-thick,-4],[-thick,height*.72],[-thick*.6,height*.92],[0,height],
      [thick*.6,height*.92],[thick,height*.72],[thick,-4]];
    for(let i=-24;i<=24;i++) {
      const t=Math.abs(i)*.7/24, sign=i<0?-1:1;
      const a=sign*Math.atan2(depth(t+.001)-depth(t),sideX(t+.001)-sideX(t));
      for(const [d,h] of profile)
        add(sign*sideX(t)-Math.sin(a)*d,dir*h,depth(t)+Math.cos(a)*d,Math.min(.99,h/12+.5));
      if(i===-24) continue;
      for(let k=0;k<6;k++) {
        const j=(i+23)*7+k;
        if(!upper) indices.push(j,j+7,j+1,j+1,j+7,j+8);
        else indices.push(j,j+1,j+7,j+1,j+8,j+7);
      }
    }
  }
  for(const side of [1,-1]) {
    if(volume<=.02) break;
    let arc=0;
    for(const [i,width] of widths.entries()) {
      const t=(arc+width/2)/sum; arc+=width;
      const gap=rand(), wobble=q.crooked*volume;
      const shift=(rand()-.5)*1.6*wobble, offset=(rand()-.5)*2.4*wobble;
      const tilt=(rand()-.5)*.7*wobble, lift=rand()*1.2*wobble;
      if(skipped[i] || gap<q.missing_rand) continue;
      const canine=i===2 && q.canines, incisor=i<2 || (i===2 && !canine);
      const h=(canine?6.2*(1+1.4*q.fangs):incisor?5.8:i<5?4.5:4)*q.t_height;
      const half=canine?4:incisor?4.6:i<5?3.6:5;
      const thick=(canine?3.6:incisor?2:i<5?4.2:5.2)*(.35+.65*volume);
      const angle=side*Math.atan2(depth(t+.001)-depth(t),sideX(t+.001)-sideX(t))+tilt;
      const ca=Math.cos(angle),sa=Math.sin(angle),size=upper?1:.92;
      const first=pos.length/3, steps=12;
      for(let j=0;j<=8;j++) {
        const z=-Math.cos(Math.PI*j/8),r=Math.sin(Math.PI*j/8),s=(z+1)/2;
        for(let k=0;k<(j===0||j===8?1:steps);k++) {
          const a=k*2*Math.PI/steps, x=r*Math.cos(a),y=r*Math.sin(a);
          const taper=canine?1-.75*s**1.5:1-.15*s;
          const dx=half*size*(incisor?Math.max(-1,Math.min(1,x*1.25))*(1-.1*s):x*taper);
          const dz=thick*size*y*(incisor?1-.55*s:taper);
          const cusp=i>=3 && z>.6 ? .15*(1-Math.abs(Math.sin(x*2.2)*Math.sin(y*2.2))) : 0;
          const edge=(z-cusp)*h*size;
          // Fill the small spaces between adjacent crowns as relief decreases.
          const span=1+.28*(1-volume);
          add(side*sideX(t)+shift+dx*ca*span-dz*sa,dir*(edge+lift),
            depth(t)+offset+dx*sa*span+dz*ca,Math.max(.01,Math.min(.99,edge/12+.5)));
        }
      }
      const at=(j:number,k:number)=>first+(j===0?0:j===8?85:1+(j-1)*steps+k%steps);
      const tri=(a:number,b:number,c:number)=>upper?indices.push(a,c,b):indices.push(a,b,c);
      for(let j=0;j<8;j++) for(let k=0;k<steps;k++) {
        if(j>0) tri(at(j,k),at(j,k+1),at(j+1,k));
        if(j<7) tri(at(j,k+1),at(j+1,k+1),at(j+1,k));
      }
    }
  }
  const crowns=pos.length/3;
  if(q.canines && !skipped[2]) addTusks(upper,upper?q.upperTusks:q.lowerTusks,pos.length/3,indices,add,ogre);
  if(!pos.length) return null;
  const geo=new BufferGeometry();
  geo.setAttribute('position',new Float32BufferAttribute(pos,3));
  geo.setIndex(indices); geo.computeVertexNormals();
  const normals=geo.attributes.normal.array as Float32Array;
  const delta=new Float32Array(pos.length),dn=new Float32Array(pos.length);
  if(!upper) for(let j=0;j<pos.length;j+=3) {
    delta[j+1]=-.0786175*pos[j+1]-.38866056*pos[j+2]+.078760632;
    delta[j+2]=.38866155*pos[j+1]-.07862027*pos[j+2]-.349652048;
    dn[j+1]=-.0786175*normals[j+1]-.38866056*normals[j+2];
    dn[j+2]=.38866155*normals[j+1]-.07862027*normals[j+2];
  }
  const map=document.createElement('canvas'); map.width=8; map.height=1;
  const ctx=map.getContext('2d')!;
  const color=new Vector3(.94,.92,.86).lerp(new Vector3(.86,.74,.45),Math.min(1,q.yellow*1.6))
    .lerp(new Vector3(.55,.42,.25),Math.max(0,(q.yellow-.6)/.4));
  for(let i=0;i<8;i++) {
    ctx.fillStyle='rgb('+color.toArray().map(c=>Math.round(c*(.58+.42*(i/7)**.7)*255)).join(',')+')';
    ctx.fillRect(i,0,1,1);
  }
  return {crowns,pos:new Float32Array(pos),normals,uv:new Float32Array(uv),indices:new Uint16Array(indices),delta,dn,map};
}
