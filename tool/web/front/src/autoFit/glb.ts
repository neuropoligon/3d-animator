import {Matrix3,Matrix4,Quaternion,Vector3} from 'three';

export type Part={mesh:number; part:number; normals?:Float32Array; points:Float32Array; indices:Uint32Array; matrix:Matrix4};
export const invalid=():never=>{throw Error('format');};

//#GPT: keep the original binary streams, including UVs, weights and sparse facial
// targets. Only add dense accessors for attributes that actually change.
export class Glb {
  doc:any;
  private binary:Uint8Array;
  private added:Uint8Array[]=[];
  private size:number;
  world:Matrix4[]=[];
  parent:number[]=[];
  constructor(bytes:ArrayBuffer,clipsOnly=false) {
    const header=new DataView(bytes);
    if(bytes.byteLength<28 || header.getUint32(0,true)!==0x46546c67 || header.getUint32(4,true)!==2) invalid();
    const length=header.getUint32(12,true);
    if(length>48*1024*1024) throw Error('large');
    const doc=this.doc=JSON.parse(new TextDecoder().decode(new Uint8Array(bytes,20,length)));
    if((!clipsOnly && !doc.meshes?.length) || !doc.nodes?.length || doc.buffers?.length!==1 || doc.buffers[0].uri ||
        doc.images?.some((im:any)=>im.uri) || doc.extensionsRequired?.some((k:string)=>
          /compression|meshopt|quantization|instancing/i.test(k))) invalid();
    this.binary=new Uint8Array(bytes,28+length);
    this.size=this.binary.length;
    this.parent=doc.nodes.map(()=>-1);
    doc.nodes.forEach((n:any,i:number)=>n.children?.forEach((j:number)=>{this.parent[j]=i;}));
    const visit=(i:number,base:Matrix4)=>{
      if(this.world[i]) invalid();
      const n=doc.nodes[i];
      const local=n.matrix?new Matrix4().fromArray(n.matrix):new Matrix4().compose(
        new Vector3().fromArray(n.translation??[0,0,0]),new Quaternion().fromArray(n.rotation??[0,0,0,1]),
        new Vector3().fromArray(n.scale??[1,1,1]));
      this.world[i]=base.clone().multiply(local);
      n.children?.forEach((j:number)=>visit(j,this.world[i]));
    };
    for(const i of doc.scenes[doc.scene??0].nodes) visit(i,new Matrix4());
  }
  //#GPT: allow float UV pairs for fitted skin surfaces.
  read(id:number,width:number,indices?:false):Float32Array;
  read(id:number,width:number,indices:true):Uint32Array;
  read(id:number,width:number,indices=false) {
    const a=this.doc.accessors[id], b=this.doc.bufferViews[a.bufferView];
    const step=indices ? ({5121:1,5123:2,5125:4} as Record<number,number>)[a.componentType] : 4;
    if(!step || !b || b.extensions?.EXT_meshopt_compression || a.sparse || (!indices&&a.componentType!==5126)
      || a.count<=0 || a.count*width>24000000 || a.type!==({1:'SCALAR',2:'VEC2',3:'VEC3',4:'VEC4',16:'MAT4'} as Record<number,string>)[width]) invalid();
    const stride=b.byteStride??step*width;
    const view=new DataView(this.binary.buffer,this.binary.byteOffset+(b.byteOffset??0),b.byteLength);
    const result=indices?new Uint32Array(a.count):new Float32Array(a.count*width);
    for(let i=0;i<a.count;i++) for(let j=0;j<width;j++) {
      const start=(a.byteOffset??0)+i*stride+j*step;
      const v=!indices?view.getFloat32(start,true):step===4?view.getUint32(start,true):step===2?view.getUint16(start,true):view.getUint8(start);
      if(!Number.isFinite(v)) invalid();
      result[i*width+j]=v;
    }
    return result;
  }
  //#GPT: clone position deltas without expanding sparse face keys. The input
  // buffer may be shared by several exports, so never scale it in place.
  scaleDeltas(id:number,factor:number) {
    const src=this.doc.accessors[id];
    if(src?.type!=='VEC3'||src.componentType!==5126||!(factor>0))invalid();
    const out={...src};
    const scaled=(entry:any,count:number)=>{
      const view=this.doc.bufferViews[entry.bufferView];
      const offset=entry.byteOffset??0,stride=view?.byteStride??12;
      if(!view||view.buffer!==0||!Number.isInteger(count)||count<=0||count>600000||
        offset<0||stride<12||offset+stride*(count-1)+12>view.byteLength)invalid();
      const raw=new DataView(this.binary.buffer,this.binary.byteOffset+(view.byteOffset??0),view.byteLength);
      const values=new Float32Array(count*3);
      for(let i=0;i<count;i++)for(let j=0;j<3;j++)
        values[i*3+j]=raw.getFloat32(offset+stride*i+4*j,true)*factor;
      if(values.some(x=>!Number.isFinite(x)))invalid();
      const bufferView=this.doc.bufferViews.push({buffer:0,byteOffset:this.size,byteLength:values.byteLength})-1;
      this.added.push(new Uint8Array(values.buffer));this.size+=values.byteLength;
      return {bufferView,byteOffset:0};
    };
    if(src.bufferView!==undefined)Object.assign(out,scaled(src,src.count));
    if(src.sparse)out.sparse={...src.sparse,values:scaled(src.sparse.values,src.sparse.count)};
    for(const k of ['min','max'])if(src[k])out[k]=src[k].map((x:number)=>x*factor);
    return this.doc.accessors.push(out)-1;
  }
  //#GPT: JOINTS and WEIGHTS may be interleaved or quantized. Only the
  // nonzero influences and joint indices are needed for validation.
  components(id:number) {
    const a=this.doc.accessors[id],b=this.doc.bufferViews[a.bufferView];
    const step=({5121:1,5123:2,5126:4} as Record<number,number>)[a.componentType];
    if(!step||!b||a.type!=='VEC4'||a.count>600000||a.sparse) invalid();
    const view=new DataView(this.binary.buffer,this.binary.byteOffset+(b.byteOffset??0),b.byteLength);
    const values=new Float32Array(4*a.count);
    for(let i=0;i<values.length;i++) {
      const at=(a.byteOffset??0)+(i>>2)*(b.byteStride??4*step)+(i%4)*step;
      values[i]=step===1?view.getUint8(at):step===2?view.getUint16(at,true):view.getFloat32(at,true);
    }
    return values;
  }
  parts() {
    const parts:Part[]=[], seen=new Set<number>();
    let total=0;
    this.doc.nodes.forEach((node:any,i:number)=>{
      if(node.mesh===undefined || !this.world[i]) return;
      if(seen.has(node.mesh)) invalid();
      seen.add(node.mesh);
      let matrix=this.world[i];
      if(node.skin!==undefined) {
        const s=this.doc.skins[node.skin];
        if(s.inverseBindMatrices===undefined) invalid();
        matrix=this.world[s.joints[0]].clone().multiply(new Matrix4().fromArray(this.read(s.inverseBindMatrices,16)));
      }
      if(!matrix.determinant()) invalid();
      this.doc.meshes[node.mesh].primitives.forEach((pr:any,part:number)=>{
        if((pr.mode??4)!==4 || pr.extensions?.KHR_draco_mesh_compression) invalid();
        const points=this.read(pr.attributes.POSITION,3);
        total+=points.length/3;
        if(total>600000) throw Error('large');
        const indices=pr.indices===undefined?Uint32Array.from({length:points.length/3},(_,k)=>k):this.read(pr.indices,1,true);
        if(indices.length%3 || indices.some(k=>k>=points.length/3)) invalid();
        const v=new Vector3();
        for(let j=0;j<points.length;j+=3) v.fromArray(points,j).applyMatrix4(matrix).toArray(points,j);
        const normals=pr.attributes.NORMAL!==undefined?this.read(pr.attributes.NORMAL,3):undefined;
        if(normals) {
          const transform=new Matrix3().getNormalMatrix(matrix);
          for(let j=0;j<normals.length;j+=3) v.fromArray(normals,j).applyNormalMatrix(transform).toArray(normals,j);
        }
        parts.push({mesh:node.mesh,part,points,indices,matrix,normals});
      });
    });
    if(!parts.length) invalid();
    return parts;
  }
  //#GPT: append replacement triangle indices without modifying the input buffer.
  //#GPT: preserve UV pairs as VEC2 in both export modes.
  append(values:Float32Array|Uint32Array|Uint16Array,width=3,bounds=false) {
    const data=new Uint8Array(values.buffer,values.byteOffset,values.byteLength);
    const bufferView=this.doc.bufferViews.push({buffer:0,byteOffset:this.size,byteLength:data.length})-1;
    this.added.push(data);
    this.size+=data.length;
    const a:any={bufferView,componentType:values instanceof Uint32Array?5125:values instanceof Uint16Array?5123:5126,count:values.length/width,type:width===16?'MAT4':width===1?'SCALAR':width===4?'VEC4':width===2?'VEC2':'VEC3'};
    if(bounds) {
      a.min=Array(width).fill(Infinity);a.max=Array(width).fill(-Infinity);
      values.forEach((v,i)=>{const j=i%width;a.min[j]=Math.min(v,a.min[j]);a.max[j]=Math.max(v,a.max[j]);});
    }
    return this.doc.accessors.push(a)-1;
  }
  //#GPT: append aligned buffers for a prepared prop, preserving its UV and image views.
  appendBinary(other:Glb) {
    const start=this.size;
    this.added.push(other.binary);
    this.size+=other.binary.length;
    return start;
  }
  pack() {
    this.doc.buffers[0].byteLength=this.size;
    const json=new TextEncoder().encode(JSON.stringify(this.doc));
    const n=Math.ceil(json.length/4)*4, out=new Uint8Array(28+n+this.size);
    new Uint32Array(out.buffer,0,5).set([0x46546c67,2,out.length,n,0x4e4f534a]);
    out.fill(32,20,20+n);out.set(json,20);
    new Uint32Array(out.buffer,20+n,2).set([this.size,0x004e4942]);
    let cursor=28+n;
    for(const chunk of [this.binary,...this.added]) {out.set(chunk,cursor);cursor+=chunk.length;}
    return out.buffer;
  }
}
