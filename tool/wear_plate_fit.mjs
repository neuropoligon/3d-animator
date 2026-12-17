// Sample the same shoulder profile that SF3DEquip applies before skinning.
import {V} from './anim_fix_core.mjs';

function smooth(lo,hi,x) {
  const t=Math.max(0,Math.min(1,(x-lo)/(hi-lo)));
  return t*t*(3-2*t);
}

//#GPT: Work on the collision copy only. Godot already applies the actual mesh clearance.
export function fittedPoint(point,fields) {
  let result=point;
  for(const field of fields) {
    if(field.side*point[0]<0) continue;
    const rel=V.sub(point,field.center), t=V.dot(rel,field.axis);
    const radial=V.sub(rel,V.mul(field.axis,t));
    const delta=field.shift.map((x,i)=>x+radial[i]*field.gain[i]);
    const b=field.limits;
    let mix=b?smooth(b[0],b[1],t)*(1-smooth(b[2],b[3],t)):1;
    //#GPT: Match the radial falloff applied to the same contact fields in Godot.
    if(field.radius>0) mix*=1-smooth(.7*field.radius,field.radius,V.len(radial));
    result=V.add(result,V.mul(delta,mix));
  }
  return result;
}

//#GPT: Include raised collar edges and straps driven by the clavicles, not just spine-led points.
export function collarSamples(parts, height, span) {
  const ids=[];
  parts.forEach((part,i)=>{
    const step=Math.max(1,Math.ceil(part.pos.length/3/1800));
    for(let j=0;j<part.pos.length/3;j+=step) {
      const y=part.pos[j*3+1];
      if(Math.abs(y-height)<span*.85) ids.push([i,j]);
    }
  });
  return ids;
}

//#GPT: Raise the inner lip around the shoulder pivot only while the arm crosses the chest.
// A rotation vector keeps the two mirrored sides continuous at zero angle.
export function crownTurn(arm, side, up, displacement, span) {
  if(!(span>0)) return [0,0,0];
  const across=1-smooth(.2,.8,V.dot(arm,side));
  const contact=smooth(.008,.09,V.dot(displacement,up)/span);
  const hinge=V.cross(up,side);
  return V.mul(hinge,.115*across*contact);
}

//#GPT: Preserve the original seat and use the fitted shell only to estimate contact and roll.
// Convert tilt to a short translation perpendicular to the support so the lip stays seated.
export function hingeTracks(baseline,contact) {
  for(const [name,clip] of Object.entries(contact)) {
    if(!clip.hinges) continue;
    const source=baseline[name];
    if(source && (source.offsets.length!==clip.offsets.length || source.fps!==clip.fps || source.start!==clip.start))
      continue;
    const offsets=clip.offsets.map((row,i)=>row.map((shift,side)=>{
      const turn=clip.hinges[i][side].slice(3);
      return V.add(source?.offsets[i][side]??shift,V.mul(V.cross(shift,turn),2.1));
    }));
    const hinges=clip.hinges.map(row=>row.map(h=>[...h.slice(0,3),...V.mul(h.slice(3),.65)]));
    baseline[name]={...clip,hinges,offsets};
  }
  return baseline;
}
