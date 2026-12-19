import type { Vector3 } from 'three';

function ease(v:number) {
  const x = Math.max(0,Math.min(1,v));
  return x*x*(3-2*x);
}

//#GPT: head-orc.glb aligned at the eyes (scale .218, origin 0/.777/.018).
// Samples are in mm: pilot height, target forward depth, pilot depth, vertical correction.
// Ignore the reference shoulder caps and keep the avatar's lip seam continuous.
const profile = [
  [828,105,82,-25],[836,106,81,-24],[844,106,85,-21],[852,104,86,-16],
  [860,100,83,-10],[868,96,83,-3],[876,91,87,1],[884,90,87,2],
  [892,87,85,1],[900,84,84,0],[908,86,89,0],[916,86,89,0],
  [924,83,86,0],[932,75,75,0],[940,71,75,0],[948,70,73,0],
  [956,63,68,0],[964,56,63,0],[972,49,56,0],[980,44,51,0],[996,22,20,0],
];

//#GPT: sample the smoothed profile once, outside the per-vertex and per-frame paths.
const offsets = Array.from({length:2201}, (_,i) => {
  const y=790+i/10;
  let dy=0, dz=0, sum=0;
  for (const [h,target,old,rise] of profile) {
    const w=Math.exp(-(((y-h)/11)**2)); sum+=w;
    dz+=w*(target-old); dy+=w*rise;
  }
  return {dy:dy/sum,dz:dz/sum};
});

//#GPT: apply a smooth sagittal offset to the chin and cranial vault; fade into the neck and temples.
export function matchHead(p:Vector3, gain:number) {
  const y=p.y*1000, z=p.z*1000, x=Math.abs(p.x)*1000;
  if (y<790 || x>157 || !gain) return p;
  gain*=ease((y-805)/31)*ease((150-x)/44);
  const front=ease((z+8)/66);
  const mid=ease((76-x)/43);
  const jaw=ease((878-y)/32);
  const neck=ease((y-797)/42)*ease((902-y)/38)*ease((44-z)/44);
  const ear=ease((x-47)/25)*ease((y-883)/37)*ease((977-y)/24);
  const dome=ease((y-935)/39);
  const t=Math.min(offsets.length-1,(y-790)*10);
  const i=Math.min(Math.floor(t),offsets.length-2), k=t-i;
  let dy=offsets[i].dy*(1-k)+offsets[i+1].dy*k;
  let dz=offsets[i].dz*(1-k)+offsets[i+1].dz*k;
  const seam = ease((y-855)/12)*ease((905-y)/14);
  dz=dz*(1-seam)+5*seam;
  dy=dy*(1-seam);
  const nose = ease((y-895)/9)*ease((935-y)/14);
  dz*=1-.8*nose;
  const cheek=ease((x-30)/22)*ease((900-y)/28)*ease((y-829)/27);
  const taper=ease((854-y)/23);
  dy*=.94;
  const weight=front*(.55+.45*mid);
  const seal=1-ease((y-853)/14)*ease((898-y)/10)*ease((47-x)/13)*ease((z-31)/14);
  p.y+=seal*gain*.001*(weight*(dy+6*taper*ease((x-20)/24))-6*ear-4*dome);
  p.z+=gain*.001*(6*(1-seal)+seal*(weight*(dz+4*jaw-10*taper)+4*jaw*front+11*ear+9*dome*ease((25-z)/65)-10*neck));
  p.x+=seal*gain*.001*Math.sign(p.x)*((8*jaw-7*taper)*front*Math.tanh(x/22)+10*neck*ease(x/45)-6*cheek*front
    -7*dome*ease(x/42)-4*ear+7*ear*ease((952-y)/23));
  // Match the broad central dome of the chin without dragging the two mouth corners.
  const forward=ease((z-23)/36);
  const bulge=Math.exp(-(((y-851)/12)**2));
  const edge=ease((x-17)/31);
  p.z+=gain*.001*seal*forward*(bulge*(8-11*edge)-5*jaw*edge);
  p.y-=gain*.001*seal*forward*jaw*(3+3*edge);
  return p;
}
