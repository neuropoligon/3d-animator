import { MathUtils, Vector3 } from 'three';
import { fantasyField } from './fantasyProportions';
import { giantRelief } from './giantRelief';
import { reachPresets } from './longArms';

const cache=new WeakMap<Float32Array,Float32Array>();

//#GPT: combine the #8 surface fit with the same local smoothing on the giant+muscle endpoint for all three
// render paths. Cache it in bind units so dragging a slider never rebuilds adjacency.
export function giantRelax(rest:Float32Array,muscle:ArrayLike<number>,index:ArrayLike<number>) {
  const saved=cache.get(rest);
  if(saved) return saved;
  const {move,scale}=fantasyField(reachPresets.giantForm);
  const smooth=MathUtils.smoothstep;
  const pt=new Vector3(),tmp=new Vector3();
  const weld=new Map<string,number>(),ids=new Int32Array(rest.length/3).fill(-1);
  const neighbours:Set<number>[]=[],points:Vector3[]=[],mask:number[]=[];
  for(let i=0;i<rest.length;i+=3) {
    pt.fromArray(rest,i).add(tmp.fromArray(muscle,i));
    const x=Math.abs(pt.x),y=pt.y;
    if(x<.029 || x>.41 || y<.64 || y>.898) continue;
    // UV twins must get identical offsets, including at the sleeve seam.
    const key=[pt.x,y,pt.z].map(v=>Math.round(v*1e6)).join('/');
    let id=weld.get(key);
    if(id===undefined) {
      id=points.length;
      weld.set(key,id);
      const arm=smooth(x,.062,.105)*(1-smooth(x,.336,.387));
      const shoulder=1-smooth(x,.14,.209);
      const top=smooth(y,.713,.776)*(1-smooth(y,.843,.877));
      const fore=smooth(x,.204,.259)*smooth(y,.68,.728);
      mask.push(arm*Math.max(top*(.25+.75*shoulder),fore));
      points.push(move(pt.clone()));
      neighbours.push(new Set());
    }
    ids[i/3]=id;
  }
  for(let i=0;i<index.length;i+=3) {
    for(let k=0;k<3;k++) {
      const a=ids[index[i+k]], b=ids[index[i+(k+1)%3]];
      if(a>=0 && b>=0 && a!==b) {neighbours[a].add(b);neighbours[b].add(a);}
    }
  }
  // Diffuse peaks, then recover broad volume without restoring sharp corners.
  const current=points.map(p=>p.clone()),next=points.map(p=>p.clone());
  for(const amount of [.52,.52,.52,.52,.52,.52,.52,.52,-.32,-.32]) {
    neighbours.forEach((adj,i)=>{
      if(!mask[i] || !adj.size) return;
      tmp.set(0,0,0);
      for(const j of adj) tmp.add(current[j]);
      next[i].copy(current[i]).lerp(tmp.multiplyScalar(1/adj.size),amount*mask[i]);
    });
    current.forEach((p,i)=>p.copy(next[i]));
  }
  const offsets=new Float32Array(rest.length);
  ids.forEach((id,i)=>{
    if(id>=0) tmp.copy(current[id]).sub(points[id]).clampLength(0,.011).toArray(offsets,3*i);
  });
  const fit=giantRelief(rest.length);
  if(fit) {
    // The scan is normalized to unit height. The engine scales the bind mesh later.
    const height=reachPresets.giantForm.height*.01/scale;
    for(let i=0;i<offsets.length;i++) offsets[i]+=height*fit.positions[i];
  }
  cache.set(rest,offsets);
  return offsets;
}
