import { defaults, type Proportions } from '../components/humanProportions';
import { sizeHuman } from './sizeHuman';
import { bakeHumanArms } from './bakeHumanArms';
import { pack } from './faceShape';

type Attributes = Record<'POSITION'|'NORMAL',number>;

//#GPT: the SF3D male template has dense float vectors in unique, non-interleaved buffer views.
// Make the selected pose the zero-weight mesh. Importers may discard glTF's initial morph weights.
export function exportHuman(template:ArrayBuffer, weights:Record<string,number>, proportions:Proportions=defaults) {
  const size = new DataView(template).getUint32(12,true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(template,20,size)));
  const binary = template.slice(20+size);
  const mesh = json.meshes[0];
  const names:string[] = mesh.extras.targetNames;
  const mix = names.map(name=>weights[name] ?? 0);
  mesh.extras.sf3dBuild = weights;
  mesh.extras.sf3dProportions = proportions;
  const scale=sizeHuman(json,binary,proportions);
  if(json.animations?.length) bakeHumanArms(json,binary,weights,proportions,scale);

  function vectors(id:number) {
    const accessor=json.accessors[id];
    const view=json.bufferViews[accessor.bufferView];
    return new Float32Array(binary,8+(view.byteOffset??0)+(accessor.byteOffset??0),3*accessor.count);
  }

  function bounds(id:number) {
    const data=vectors(id);
    const min=[Infinity,Infinity,Infinity], max=[-Infinity,-Infinity,-Infinity];
    for(let i=0;i<data.length;i++) {
      const axis=i%3;
      min[axis]=Math.min(min[axis],data[i]);
      max[axis]=Math.max(max[axis],data[i]);
    }
    Object.assign(json.accessors[id],{min,max});
  }

  for(const primitive of mesh.primitives) {
    for(const key of ['POSITION','NORMAL'] as const) {
      const base=vectors(primitive.attributes[key]);
      const targets:Float32Array[]=primitive.targets.map((t:Attributes)=>vectors(t[key]));
      const next=base.slice();
      for(const [j,w] of mix.entries()) {
        if(w===0) continue;
        for(let i=0;i<next.length;i++) next[i]+=w*targets[j][i];
      }
      if(key==='NORMAL') {
        for(let i=0;i<next.length;i+=3) {
          const length=Math.hypot(next[i],next[i+1],next[i+2]) || 1;
          for(let k=i;k<i+3;k++) next[k]/=length;
        }
      }
      // Preserve every absolute endpoint, including the original neutral shape.
      for(const target of targets) {
        for(let i=0;i<base.length;i++) target[i]+=base[i]-next[i];
      }
      base.set(next);
    }
    bounds(primitive.attributes.POSITION);
    for(const t of primitive.targets) bounds(t.POSITION);
  }
  return pack(json,new Uint8Array(binary));
}
