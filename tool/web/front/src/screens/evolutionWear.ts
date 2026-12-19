import { MathUtils } from 'three';
import { readRig } from './evolutionRig';
import { pack } from './faceShape';
import { surfaceNormals } from '../components/humanProportions';

import { splitCoverage } from './wearCover';
import { anchorWaist, shirtSeam } from './wearSeams';
import { binding, fitShell, lining } from './wearBinding';
import type { WearItem } from './wearCatalog';

type Doc=ReturnType<typeof readRig>;
type Asset=WearItem & {bytes:ArrayBuffer};

//#GPT: allow extra cuff clearance for the giant. Keep the two four-bone bindings and the
// character's joint palette and the same two independent sets of shape coefficients.
export function addEquipment(model:ArrayBuffer,items:Asset[]) {
  const rig=readRig(model), {json,binary}=rig;
  const body=json.meshes[0], skin=body.primitives[0];
  const names:string[]=body.extras.targetNames;
  const field=(k:string)=>rig.floats(skin.targets[names.indexOf(k)].POSITION);
  const offset=field('goblin'), pilot=rig.floats(skin.attributes.POSITION).slice();
  for(let i=0;i<pilot.length;i++) pilot[i]+=offset[i];
  const normals0=rig.floats(skin.attributes.NORMAL).slice();
  const dn0=rig.floats(skin.targets[names.indexOf('goblin')].NORMAL);
  for(let i=0;i<normals0.length;i++) normals0[i]+=dn0[i];
  // //#GPT: anchor the clothing on private joint buffers. The character and
  // restored coverage patches must keep the original rig when gear is removed.
  const jointNames=json.skins[0].joints.map((id:number)=>json.nodes[id].name);
  const garmentSkin=[0,1].map(side=>{
    const joint=json.accessors[skin.attributes['JOINTS_'+side]];
    const bones=rig.indices(joint,joint.count*4).slice();
    const weights=rig.floats(skin.attributes['WEIGHTS_'+side],4).slice();
    anchorWaist(pilot,bones,weights,jointNames);
    return {bones,weights};
  });
  const chunks=[binary];
  let length=binary.length;
  function view(bytes:Uint8Array,target?:number) {
    const id=json.bufferViews.push({buffer:0,byteOffset:length,byteLength:bytes.length,target})-1;
    const pad=(4-bytes.length%4)%4;
    chunks.push(bytes,new Uint8Array(pad)); length+=bytes.length+pad;
    return id;
  }
  function attribute(data:Float32Array|Uint16Array|Uint32Array,dim:number) {
    const bufferView=view(new Uint8Array(data.buffer as ArrayBuffer,data.byteOffset,data.byteLength),dim===1?34963:34962);
    const componentType=data instanceof Float32Array?5126:data instanceof Uint16Array?5123:5125;
    const acc:any={bufferView,componentType,type:dim===1?'SCALAR':'VEC'+dim,count:data.length/dim};
    if(dim===3) {
      const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
      for(let i=0;i<data.length;i++) {
        min[i%3]=Math.min(min[i%3],data[i]);max[i%3]=Math.max(max[i%3],data[i]);
      }
      Object.assign(acc,{min,max});
    }
    return json.accessors.push(acc)-1;
  }
  function material(doc:Doc,index:number) {
    const mat=structuredClone(doc.json.materials[index]);
    const pbr=mat.pbrMetallicRoughness??{};
    for(const part of [mat.normalTexture,mat.occlusionTexture,mat.emissiveTexture,pbr.baseColorTexture,pbr.metallicRoughnessTexture]) {
      if(!part) continue;
      const tex=doc.json.textures[part.index],img=doc.json.images[tex.source],bv=doc.json.bufferViews[img.bufferView];
      const first=bv.byteOffset??0;
      const source=json.images.push({...img,bufferView:view(doc.binary.subarray(first,first+bv.byteLength))})-1;
      part.index=json.textures.push({source})-1;
    }
    return json.materials.push(mat)-1;
  }
  function insert({id:name,bytes,region}:Asset) {
    const doc=readRig(bytes);
    const palette=(d:Doc)=>d.json.skins[0].joints.map((i:number)=>d.json.nodes[i].name).join();
    if(palette(rig)!==palette(doc) || doc.json.meshes.length!==1) throw Error('Equipment skeleton mismatch');
    const keys=names.filter(k=>region==='forearm' ? !/head|neck|pelvis/i.test(k)
      :region==='legs'||region==='foot' ? !/head|neck|chest|shoulders|arms|hands/i.test(k)
      :region==='torso'||region==='head' ? !/hands/i.test(k):true);
    if(region==='garment' && items.some(item=>item.region==='torso')) keys.push('lining_torso');
    if(name==='trousers_wool' && items.some(item=>item.id==='undercloth_shirt')) keys.push('lining_garment');
    const primitives=doc.json.meshes[0].primitives.map((pr:any)=>{
      const a=pr.attributes;
      if((pr.mode??4)!==4 || pr.indices===undefined || a.JOINTS_0===undefined ||
        a.WEIGHTS_0===undefined || Object.values<number>(a).some(id=>
          doc.json.bufferViews[doc.json.accessors[id].bufferView].byteStride)) throw Error('Unexpected mesh layout');
      const raw=doc.indices(doc.json.accessors[pr.indices]);
      const base=raw instanceof Uint32Array ? raw : new Uint16Array(raw);
      const original=doc.floats(a.POSITION);
      const seam=name==='undercloth_shirt' && a.TEXCOORD_0!==undefined &&
        a.TEXCOORD_1===undefined && a.COLOR_0===undefined && doc.json.accessors[a.TEXCOORD_0].componentType===5126
        ? shirtSeam(original,base,doc.floats(a.TEXCOORD_0,2)):undefined;
      const points=seam?.points??original.slice();
      const indices=seam?.indices??base;
      // The closed front was cut into two panels with a 6 mm opening. Overlap
      // the inner edges slightly and sample the centre seam on the same skin patch.
      if(name==='cuirass_leather') for(let j=0;j<points.length;j+=3) {
        const x=points[j],z=points[j+2];
        const centre=Math.max(0,Math.min(1,(.032-Math.abs(x))/.027))*Math.min(1,Math.max(0,z/.026));
        points[j]-=Math.sign(x)*.0042*centre;
      }
      // Raise the long hem above the thigh hinge before binding it to the pelvis.
      if(name==='undercloth_shirt') for(let j=0;j<points.length;j+=3) {
        const lift=Math.max(0,.616-points[j+1])*.52;
        points[j+1]+=lift;
        points[j]*=1-lift*1.88;
        points[j+2]-=(points[j+2]+.024)*lift*1.5;
      }
      const samples=points.slice();
      if(name==='cuirass_leather') for(let j=0;j<points.length;j+=3)
        if(Math.abs(points[j])<.002 && points[j+2]>.025) samples[j]=0;
      const {project,influence}=binding(samples,pilot,region);
      const shift=project(offset);
      fitShell(points,region,name,project(normals0));
      for(let j=0;j<points.length;j++) points[j]-=shift[j];
      const normals=surfaceNormals(points,indices);
      const attributes:Record<string,number>={POSITION:attribute(points,3),NORMAL:attribute(normals,3)};
      for(const key of ['TEXCOORD_0','TEXCOORD_1','COLOR_0']) {
        if(a[key]===undefined) continue;
        if(key==='TEXCOORD_0' && seam) {
          attributes[key]=attribute(seam.tex,2);
          continue;
        }
        const id=a[key],acc=doc.json.accessors[id],bv=doc.json.bufferViews[acc.bufferView];
        const from=bv.byteOffset??0;
        const bufferView=view(doc.binary.subarray(from,from+bv.byteLength),34962);
        attributes[key]=json.accessors.push({...acc,bufferView})-1;
      }
      for(const side of [0,1]) {
        const {bones,weights}=garmentSkin[side];
        const result=influence(bones,weights);
        attributes['JOINTS_'+side]=attribute(result.joints,4);
        attributes['WEIGHTS_'+side]=attribute(result.weights,4);
      }
      let zero:number|undefined;
      const targets=keys.map(key=>{
        const delta=key==='goblin'?shift:key==='lining_torso'?lining(samples,'torso'):
          key==='lining_garment'?lining(samples,'waist'):project(field(key));
        // Reserve room for the sleeve near the widened wrist, only on the giant.
        if(key==='g_size_giant' && name==='bracer_leather') for(let j=0;j<delta.length;j+=3) {
          const cuff=MathUtils.smoothstep(Math.abs(samples[j]),.288,.336);
          delta[j+1]+=.14*cuff*(samples[j+1]-.781);
          delta[j+2]+=.14*cuff*(samples[j+2]+.032);
        }
        if(key!=='goblin' && !delta.some(v=>Math.abs(v)>.00001)) {
          zero??=attribute(new Float32Array(delta.length),3);
          return {POSITION:zero};
        }
        const target:Record<string,number>={POSITION:attribute(delta,3)};
        if(key==='goblin' || /^(lean|muscle|full|size_height)$/.test(key)) {
          const moved=points.map((v,i)=>v+delta[i]);
          const dn=surfaceNormals(moved,indices);
          for(let i=0;i<dn.length;i++) dn[i]-=normals[i];
          target.NORMAL=attribute(dn,3);
        }
        return target;
      });
      return {attributes,indices:attribute(indices,1),material:material(doc,pr.material),targets};
    });
    // Remove targets that have no influence on any surface of this particular item.
    const active=keys.map((key,i)=>key==='goblin'||primitives.some((pr:any)=>{
      const acc=json.accessors[pr.targets[i].POSITION];
      return acc.max.some((v:number,j:number)=>v>.00001 || acc.min[j]<-.00001);
    }));
    for(const pr of primitives) pr.targets=pr.targets.filter((_:unknown,i:number)=>active[i]);
    const used=keys.filter((_,i)=>active[i]);
    const mesh=json.meshes.push({name,primitives,extras:{targetNames:used},weights:used.map(()=>0)})-1;
    const node=json.nodes.push({mesh,skin:0,name})-1;
    json.nodes[json.scenes[0].nodes[0]].children.push(node);
  }
  for(const item of items) {
    try {insert(item);} catch(e) {throw Error(item.id,{cause:e});}
  }
  const linings=new Map<string,Float32Array>();
  for(const region of new Set(items.map(item=>item.region))) {
    if(!['foot','garment','legs'].includes(region)) continue;
    const delta=lining(pilot,region);
    linings.set('lining_'+region,delta);
    names.push('lining_'+region);
    body.weights.push(0);
    for(const pr of body.primitives) {
      const n=json.accessors[pr.attributes.POSITION].count;
      pr.targets.push({POSITION:attribute(pr===skin?delta:new Float32Array(n*3),3)});
    }
  }
  splitCoverage(rig,pilot,new Set(items.map(r=>r.id)),linings,attribute);
  const buffer=new Uint8Array(length+8);
  new Uint32Array(buffer.buffer,0,2).set([length,0x004e4942]);
  let cursor=8;
  for(const chunk of chunks) {buffer.set(chunk,cursor);cursor+=chunk.length;}
  json.buffers[0].byteLength=length;
  return pack(json,buffer);
}
