// Bake rigid thigh plates around their knees. The waist layer stays attached to the pelvis.
import {Rig,V,Q,readGLB,readClips,pose} from './anim_fix_core.mjs';
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

//#GPT: Measure signed flexion in the pelvis frame, relative to each leg's rest direction.
export function thighTurn(rest,axis,pelvis,side,limit) {
  const local=Q.rot(Q.conj(pelvis),axis);
  const a=Math.atan2(local[2],-local[1])-Math.atan2(rest[2],-rest[1]);
  const t=Math.min(1,Math.max(0,(Math.atan2(Math.sin(a),Math.cos(a))-1.05)/.33));
  // Move the upper lip away from the groin, leaving the knee planted.
  return V.mul(V.norm(V.cross(side,axis)),limit*t*t*(3-2*t));
}

//#GPT: During extension the upper inside rim swings into the pelvic guard.
// Share the available clearance between both sides and keep the knee pivot fixed.
export function pelvicRelief(axes,pelvis,across,limit){
  const smooth=(x,a,b)=>{
    const t=Math.max(0,Math.min(1,(x-a)/(b-a)));
    return t*t*(3-2*t);
  };
  const bend=axes.map(v=>{
    const d=Q.rot(Q.conj(pelvis),v);
    return Math.atan2(d[2],-d[1]);
  });
  const spread=V.dot(V.sub(axes[0],axes[1]),across);
  const extended=1-smooth(Math.max(...bend),0.05,0.38);
  const wide=smooth(spread,0.48,0.96);
  // Move both rims together so the leading leg does not catch the trailing panel.
  const stride=smooth(-Math.min(...bend),0.20,0.55);
  const load=extended*Math.max(wide,stride);
  return axes.map((axis,k)=>V.mul(V.norm(V.cross(V.mul(across,k?-1:1),axis)),limit*load));
}

//#GPT: Bake the correction into the same paired hinge tracks as deep flexion.
function bake(model,item,waist,limit) {
  const rig=new Rig(model.json), S=rig.sem, rest=rig.rest, clips={};
  if([S.hips,S.thigh_L,S.thigh_R,S.shin_L,S.shin_R].includes(undefined)) throw Error('Missing leg joints');
  for(const clip of readClips(model)) {
    if(clip.name==='RESET') continue;
    const offsets=[], hinges=[];
    for(let i=0;i<clip.frames;i++) {
      const w=rig.world(pose(rig,clip,i)), p=w.pos;
      const pelvis=Q.mul(w.rot[S.hips],Q.conj(rest.rot[S.hips]));
      const across=V.norm(V.sub(p[S.thigh_L],p[S.thigh_R]));
      const axes=['L','R'].map(s=>V.norm(V.sub(p[S['shin_'+s]],p[S['thigh_'+s]])));
      const relief=pelvicRelief(axes,pelvis,across,limit);
      hinges.push(['L','R'].map((side,k)=>{
        const id=S['thigh_'+side], end=S['shin_'+side];
        const turn=thighTurn(V.sub(rest.pos[end],rest.pos[id]),V.sub(p[end],p[id]),
                             pelvis,V.mul(across,k?-1:1),limit);
        return [...p[end],...V.add(turn,relief[k])];
      }));
      offsets.push([[0,0,0],[0,0,0]]);
    }
    if(hinges.some(row=>row.some(h=>V.len(h.slice(3))>.0001)))
      clips[clip.name]={fps:clip.fps,start:clip.t0,offsets,hinges};
  }
  return {item,clips:{},layer:{item:waist,clips}};
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const [model,item,waist,out,angle]=process.argv.slice(2);
  const limit=Number(angle);
  if(!(limit>0 && limit<=.05)) throw Error('Invalid thigh turn');
  const data=bake(readGLB(readFileSync(model)),item,waist,limit);
  writeFileSync(out,JSON.stringify(data));
  console.log('THIGH_FIT_OK',Object.keys(data.layer.clips).length);
}
