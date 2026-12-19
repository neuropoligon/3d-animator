import giant from './giantRelief.json';

import chitin from './chitin.json';

const cache=new Map<typeof giant,{positions:Float32Array; normals:Float32Array; weights:Float32Array}>();

//#GPT: both fits share the quantized record layout but have independent weights.
export const chitinRelief=(length:number)=>giantRelief(length,chitin);

//#GPT: the #8 fit is specific to the archer_wiry_1 skin before subdivision.
// Each record from fit_giant_relief.py holds a vertex and two quantized deltas.
export function giantRelief(length:number,baked=giant) {
  if(length!==3*baked.count) return;
  let cached=cache.get(baked);
  if(!cached) {
    const bytes=Uint8Array.from(atob(baked.samples),c=>c.charCodeAt(0));
    const data=new DataView(bytes.buffer);
    const positions=new Float32Array(length), normals=new Float32Array(length);
    const weights=new Float32Array(length);
    for(let i=0;i<bytes.length;i+=14) {
      const offset=data.getUint16(i,true)*3;
      for(let k=0;k<3;k++) {
        positions[offset+k]=data.getInt16(i+2+2*k,true)/500000;
        normals[offset+k]=data.getInt16(i+8+2*k,true)/16000;
      }
      weights.fill(Math.hypot(normals[offset],normals[offset+1],normals[offset+2]),offset,offset+3);
    }
    cached={positions,normals,weights};
    cache.set(baked,cached);
  }
  return cached;
}
