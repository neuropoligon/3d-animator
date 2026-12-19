import { bases, fantasyField, fantasyFields as fields, fantasyLimits as limits } from '../components/fantasyProportions';
import { Vector3 } from 'three';
import { pack } from './faceShape';
import type { godotRig } from './godotRig';

type Rig = ReturnType<typeof godotRig>;

//#GPT: the fitted pilot GLBs have dense non-interleaved attributes and sparse expression deltas.
export function readRig(buf:ArrayBuffer) {
  const size=new DataView(buf).getUint32(12,true);
  const json=JSON.parse(new TextDecoder().decode(new Uint8Array(buf,20,size)));
  const binary=new Uint8Array(buf,28+size);
  const offset=(a:any)=>binary.byteOffset+(json.bufferViews[a.bufferView].byteOffset??0)+(a.byteOffset??0);
  function indices(a:any,n=a.count) {
    const Type=a.componentType===5121 ? Uint8Array : a.componentType===5123 ? Uint16Array : Uint32Array;
    return new Type(buf,offset(a),n);
  }
  function floats(id:number,width=3) {
    const a=json.accessors[id];
    if(!a.sparse) return new Float32Array(buf,offset(a),width*a.count);
    const s=a.sparse, result=new Float32Array(width*a.count);
    const values=new Float32Array(buf,offset(s.values),width*s.count);
    indices(s.indices,s.count).forEach((index,j)=>result.set(values.subarray(j*width,j*width+width),index*width));
    return result;
  }
  return {json,binary,indices,floats};
}

//#GPT: recover the two subdivision passes made by orc_detail.refine. Interpolate
// original build deltas along the actual source edges, including UV duplicates.
function subdivisions(start:ReturnType<typeof readRig>,goblin:ReturnType<typeof readRig>) {
  const base=goblin.json.meshes[0].primitives[0], pr=start.json.meshes[0].primitives[0];
  const count=goblin.json.accessors[base.attributes.POSITION].count;
  const p=start.floats(pr.attributes.POSITION);
  const neighbours=Array.from({length:p.length/3},()=>new Set<number>());
  const tris=start.indices(start.json.accessors[pr.indices]);
  for(let i=0;i<tris.length;i+=3) for(let j=i;j<i+3;j++) for(let k=i;k<i+3;k++) {
    if(tris[k]<tris[j]) neighbours[tris[j]].add(tris[k]);
  }
  const old=goblin.indices(goblin.json.accessors[base.indices]);
  const key=(x:number,y:number,z:number)=>[x,y,z].map(n=>Math.round(n*1e6)).join('/');
  const edges=new Map<string,[number,number]>();
  for(let i=0;i<old.length;i+=3) for(let j=0;j<3;j++) {
    const a=old[i+j],b=old[i+(j+1)%3];
    edges.set(key((p[a*3]+p[b*3])/2,(p[a*3+1]+p[b*3+1])/2,(p[a*3+2]+p[b*3+2])/2),[a,b]);
  }
  const pairs:[number,number][]=[];
  for(let i=count;i<p.length/3;i++) {
    let pair=edges.get(key(p[3*i],p[3*i+1],p[3*i+2]));
    if(!pair) for(const a of neighbours[i]) for(const b of neighbours[i]) {
      if(a<b && [0,1,2].every(k=>Math.abs(p[a*3+k]+p[b*3+k]-2*p[i*3+k])<.000001)) pair=[a,b];
    }
    if(!pair) {
      // New midpoints were rounded to float32 before the coordinate hash.
      for(const x of [-1,0,1]) for(const y of [-1,0,1]) for(const z of [-1,0,1])
        pair??=edges.get(key(p[3*i]+x*1e-6,p[3*i+1]+y*1e-6,p[3*i+2]+z*1e-6));
    }
    if(!pair) throw Error('Incompatible evolution topology at vertex '+i);
    pairs.push(pair);
  }
  return (values:Float32Array)=>{
    if(values.length!==count*3) throw Error('Unexpected pilot vertex count');
    const result=new Float32Array(p.length);
    result.set(values);
    let at=values.length;
    for(const [a,b] of pairs) for(let k=0;k<3;k++) result[at++]=(result[a*3+k]+result[b*3+k])*.5;
    return result;
  };
}

//#GPT: one surface and one rig for the entire animation. The base is the orc.
// Independent goblin targets allow even fully muscular and heavy builds to evolve.
//#GPT: shared jaw inserts follow the same fantasy fields as the body.
export function evolutionRig(g:Rig,o:Rig,transition:ArrayBuffer) {
  const start=readRig(transition), goblin=readRig(g.model), orc=readRig(o.model);
  const {json,binary}=orc;
  if(g.config.names.join()!==o.config.names.join()) throw Error('Different skeletons');
  const expand=subdivisions(start,goblin);
  const chunks=[binary];
  let length=binary.byteLength;
  function append(values:Float32Array|Uint16Array,width=3) {
    const view=json.bufferViews.push({buffer:0,byteOffset:length,byteLength:values.byteLength,target:34962})-1;
    chunks.push(new Uint8Array(values.buffer as ArrayBuffer,values.byteOffset,values.byteLength));length+=values.byteLength;
    const min=Array(width).fill(Infinity), max=Array(width).fill(-Infinity);
    for(let i=0;i<values.length;i++) {
      const k=i%width;
      min[k]=Math.min(min[k],values[i]);max[k]=Math.max(max[k],values[i]);
    }
    return json.accessors.push({bufferView:view,componentType:values instanceof Uint16Array?5123:5126,
      count:values.length/width,type:width===3?'VEC3':'VEC4',min,max})-1;
  }
  for(const [mi,mesh] of json.meshes.entries()) {
    const src=goblin.json.meshes[mi];
    const keys:string[]=src.extras.targetNames;
    const keep=keys.filter(k=>/^(lean|full|muscle|size_|fit_|ref_)/.test(k));
    for(const [pi,pr] of mesh.primitives.entries()) {
      const pilot=start.json.meshes[mi].primitives[pi];
      const from=src.primitives[pi];
      const main=mi===0 && pi===0;
      const pos=orc.floats(pr.attributes.POSITION);
      const fit=(data:Float32Array)=>main?expand(data):data;
      const entry:Record<string,number>={};
      for(const field of ['POSITION','NORMAL']) {
        const to=orc.floats(pr.attributes[field]);
        const original=start.floats(pilot.attributes[field]);
        const points=from ? fit(goblin.floats(from.attributes[field])) : original;
        if(points.length!==to.length) throw Error('Incompatible insert: '+mesh.name);
        const delta=new Float32Array(to.length);
        for(let j=0;j<to.length;j++) delta[j]=points[j]-to[j];
        entry[field]=append(delta);
      }
      pr.targets.push(entry);
      for(const name of keep) {
        const target=from?.targets[keys.indexOf(name)];
        const dest:Record<string,number>={};
        for(const field of ['POSITION','NORMAL']) {
          if(target?.[field]!==undefined) dest[field]=append(fit(goblin.floats(target[field])));
          else if(field==='POSITION') {
            // //#GPT: carry the giant head offset too. The tusks and palate only exist on the shared topology. Their hidden
            // starting points must inherit the same head, spine and leg offsets as the jaw.
            const delta=new Float32Array(pos.length);
            const k=fields.find(k=>name==='size_'+k);
            if(!from && k) {
              const map=fantasyField({...bases.goblin,[k]:k==='height'?300:limits[k]});
              const startPos=start.floats(pilot.attributes.POSITION);
              const v=new Vector3(),p=new Vector3();
              for(let i=0;i<pos.length;i+=3)
                map.move(v.fromArray(startPos,i)).sub(p.fromArray(startPos,i)).toArray(delta,i);
            }
            dest[field]=append(delta);
          }
        }
        pr.targets.push(dest);
      }
      if(mi===0) {
        const j=start.json.accessors[pilot.attributes.JOINTS_0];
        const indices=start.indices(j,j.count*4);
        const weights=start.floats(pilot.attributes.WEIGHTS_0,4).slice();
        const current=orc.floats(pr.attributes.WEIGHTS_0,4);
        for(let n=0;n<current.length;n++) {current[n]*=.5;weights[n]*=.5;}
        pr.attributes.JOINTS_1=append(new Uint16Array(indices),4);
        pr.attributes.WEIGHTS_1=append(weights,4);
      }
    }
    mesh.extras.targetNames.push('goblin',...keep.map(k=>'g_'+k));
    mesh.weights.push(...Array(1+keep.length).fill(0));
  }
  const result=new Uint8Array(length+8);
  new Uint32Array(result.buffer,0,2).set([length,0x004e4942]);
  let cursor=8;
  for(const chunk of chunks) {result.set(chunk,cursor);cursor+=chunk.length;}
  json.buffers[0].byteLength=length;
  const rest=(src:typeof orc)=>src.json.skins[0].joints.map((i:number)=>src.json.nodes[i].translation);
  return {model:pack(json,result),config:{...o.config,species:'evolution',start:g.config,
    goblinRest:rest(goblin),orcRest:rest(orc)}};
}
