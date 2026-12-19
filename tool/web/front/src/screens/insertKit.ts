import { pack } from './faceShape';
import type { Parts } from './PartFields';
import type { Arch } from './liveTeeth';

export interface Kit { eyes?: HTMLCanvasElement; teeth?: Record<string,Arch|null> }
export type Edit = { params: Parts; eyes: boolean; teeth: boolean };

function unpack(buf: ArrayBuffer) {
  const len = new DataView(buf).getUint32(12,true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buf,20,len)));
  const binary = new Uint8Array(buf,28+len);
  function raw(id: number) {
    const bv = json.bufferViews[id];
    return binary.subarray(bv.byteOffset ?? 0, (bv.byteOffset ?? 0)+bv.byteLength);
  }
  function data(id: number) {
    const a = json.accessors[id];
    const bv = raw(a.bufferView);
    return new Float32Array(buf,bv.byteOffset+(a.byteOffset ?? 0),a.count*Number(a.type.slice(-1)));
  }
  function node(name: string) { return json.nodes.find((n:any) => n.name === name); }
  function prim(name: string) { return json.meshes[node(name)?.mesh]?.primitives[0]; }
  function image(name: string) {
    const pbr = json.materials[prim(name).material].pbrMetallicRoughness;
    return json.images[json.textures[pbr.baseColorTexture.index].source];
  }
  return { json, binary, raw, data, node, prim, image };
}

//#GPT: replace only the requested inserts. The iris shares UVs with the rigged eyeballs.
export function insertKit(source: ArrayBuffer, kit: Kit) {
  const base = unpack(source);
  const { json } = base;
  const chunks = [base.binary];
  let length = base.binary.byteLength;
  function append(bytes: ArrayBufferView, target?: number) {
    const offset = length;
    const raw = new Uint8Array(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    const padding = new Uint8Array((4-raw.length%4)%4);
    chunks.push(raw,padding);
    length += raw.length+padding.length;
    return json.bufferViews.push({buffer:0,byteOffset:offset,byteLength:raw.length,target})-1;
  }
  function texture(map: HTMLCanvasElement, name: string) {
    const dest = base.image(name);
    dest.bufferView = append(Uint8Array.from(atob(map.toDataURL('image/png').split(',')[1]), c=>c.charCodeAt(0)));
    dest.mimeType = 'image/png';
  }
  if (kit.eyes) texture(kit.eyes,'Eye_L');
  if (kit.teeth) {
    for (const name of ['Teeth_Upper','Teeth_Lower']) {
      const pr = base.prim(name), donor = kit.teeth[name];
      if (!donor) {
        delete base.node(name).mesh;
        delete base.node(name).skin;
        continue;
      }
      texture(donor.map,name);
      const {pos:p,normals:n,delta,dn,uv,indices}=donor;
      const count = p.length/3;
      const joints = new Uint8Array(count*4), weights = new Float32Array(count*4);
      const jointView = json.accessors[pr.attributes.JOINTS_0];
      const joint = base.raw(jointView.bufferView).slice(jointView.byteOffset ?? 0,(jointView.byteOffset ?? 0)+4);
      if (jointView.componentType !== 5121) throw Error('Unexpected pilot skin');
      const weight = base.data(pr.attributes.WEIGHTS_0).slice(0,4);
      for (let i=0;i<count;i++) {
        joints.set(joint,i*4); weights.set(weight,i*4);
      }
      function attr(id: number, values: Float32Array | Uint8Array, type: string, dim: number, bounds=false) {
        const accessor: any = {bufferView:append(values,34962),componentType:values instanceof Uint8Array ? 5121 : 5126,
          count:values.length/dim,type};
        if (bounds) {
          const min = [Infinity,Infinity,Infinity], max = [-Infinity,-Infinity,-Infinity];
          values.forEach((v,i)=>{min[i%3]=Math.min(min[i%3],v);max[i%3]=Math.max(max[i%3],v);});
          Object.assign(accessor,{min,max});
        }
        json.accessors[id]=accessor;
      }
      attr(pr.attributes.POSITION,p,'VEC3',3,true);
      attr(pr.attributes.NORMAL,n,'VEC3',3);
      attr(pr.attributes.TEXCOORD_0,uv,'VEC2',2);
      attr(pr.attributes.JOINTS_0,joints,'VEC4',4);
      attr(pr.attributes.WEIGHTS_0,weights,'VEC4',4);
      attr(pr.targets[0].POSITION,delta,'VEC3',3,true);
      attr(pr.targets[0].NORMAL,dn,'VEC3',3);
      json.accessors[pr.indices]={componentType:5123,count:indices.length,type:'SCALAR',bufferView:append(indices,34963)};
    }
  }
  const bin = new Uint8Array(length+8);
  new Uint32Array(bin.buffer,0,2).set([length,0x004e4942]);
  let offset=8;
  for (const chunk of chunks) { bin.set(chunk,offset); offset+=chunk.length; }
  json.buffers[0].byteLength=length;
  return pack(json,bin);
}
