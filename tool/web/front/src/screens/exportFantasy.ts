import { bindHeight } from '../components/chitinSkin';
import { chitinRelief, giantRelief } from '../components/giantRelief';
import { giantRelax } from '../components/giantRelax';
import { Matrix4, Vector3 } from 'three';
import { fantasyField } from '../components/fantasyProportions';
import { resizeSkeleton, reshapeSurface, surfaceNormals, type Proportions } from '../components/humanProportions';
import { footSupport } from '../components/footSupport';
import { pack } from './faceShape';
import { addFantasyMotion } from './fantasyMotion';

//#GPT: compose chitin after relative targets to avoid subtracting the plates twice.
// Static GLBs keep the editable build weights. Animated files bake them for engine import.
export function exportFantasy(source:ArrayBuffer,weights:Record<string,number>,p:Proportions,clips?:ArrayBuffer,runtime=false) {
  const field=fantasyField(p);
  const len=new DataView(source).getUint32(12,true);
  const json=JSON.parse(new TextDecoder().decode(new Uint8Array(source,20,len)));
  const bytes=source.slice(20+len);
  function offset(a:any) {
    const view=json.bufferViews[a.bufferView];
    if(view.byteStride) throw Error('Unexpected pilot stride');
    return 8+(view.byteOffset??0)+(a.byteOffset??0);
  }
  function ints(a:any,count=a.count) {
    const Index=a.componentType===5121 ? Uint8Array : a.componentType===5123 ? Uint16Array : Uint32Array;
    return new Index(bytes,offset(a),count);
  }
  function floats(id:number,width=3) {
    const a=json.accessors[id];
    return new Float32Array(bytes,offset(a),width*a.count);
  }
  function bounds(a:any,values:Float32Array) {
    a.min=Array(3).fill(a.sparse?0:Infinity);
    a.max=Array(3).fill(a.sparse?0:-Infinity);
    values.forEach((v,i)=>{a.min[i%3]=Math.min(a.min[i%3],v);a.max[i%3]=Math.max(a.max[i%3],v);});
  }
  const skin=json.skins[0], ids:number[]=skin.joints;
  const matrices=floats(skin.inverseBindMatrices,16);
  const nodes=ids.map(id=>json.nodes[id]);
  const parents=ids.map(id=>nodes.findIndex(n=>n.children?.includes(id)));
  const rest=nodes.map(n=>new Vector3().fromArray(n.translation));
  const inverses=nodes.map((_,i)=>new Matrix4().fromArray(matrices,16*i));
  const {inverse,local}=resizeSkeleton(inverses,parents,field);
  const body=json.meshes[0], attr=body.primitives[0].attributes;
  const joints=json.accessors[attr.JOINTS_0];
  const lift=footSupport({inverses,parents,rest},{
    positions:floats(attr.POSITION),joints:ints(joints,joints.count*4),weights:floats(attr.WEIGHTS_0,4),
  },true)(field,local,inverse);
  nodes.forEach((node,i)=>{
    node.translation=local[i].clone().multiplyScalar(field.scale).toArray();
    const m=inverse[i].clone();
    for(let j=12;j<15;j++) m.elements[j]*=field.scale;
    m.toArray(matrices,i*16);
  });
  Object.assign(body.extras,{sf3dProportions:p,sf3dBuild:weights});
  const v=new Vector3(),delta=new Vector3();
  for(const mesh of json.meshes) {
    const names:string[]=mesh.extras?.targetNames??[];
    const mix=names.map((name,i)=>weights[name]??mesh.weights?.[i]??0);
    if(names.length) mesh.weights=clips ? mix.map(()=>0) : mix;
    for(const pr of mesh.primitives) {
      const pos=floats(pr.attributes.POSITION), normal=floats(pr.attributes.NORMAL);
      const index=ints(json.accessors[pr.indices]),old=pos.slice();
      if(!field.neutral) reshapeSurface(field,old,normal.slice(),index,surfaceNormals(old,index),pos,normal);
      const baked=pos.slice();
      for(const [n,target] of (pr.targets??[]).entries()) {
        for(const key of ['POSITION','NORMAL']) {
          if(target[key]===undefined) continue;
          const a=json.accessors[target[key]],s=a.sparse;
          const ids=s ? ints(s.indices,s.count) : null;
          const data=s ? new Float32Array(bytes,offset(s.values),s.count*3) : floats(target[key]);
          const relax=key==='POSITION' && !s && names[n]==='muscle' && p.species==='goblin' && p.giant ?
            giantRelax(old,data,index) : null;
          if(key==='NORMAL' && !s && names[n]==='muscle' && p.species==='goblin' && p.giant) {
            const fit=giantRelief(data.length);
            if(fit) for(let j=0;j<data.length;j++)
              data[j]+=(fit.normals[j]-fit.weights[j]*(normal[j]+data[j]))*p.giant*.01;
          }
          for(let j=0;j<data.length;j+=3) {
            if(!relax && !(data[j] || data[j+1] || data[j+2])) continue;
            const i=ids ? ids[j/3]*3 : j;
            delta.fromArray(data,j);
            if(key==='POSITION') {
              field.move(v.fromArray(old,i).add(delta)).sub(delta.fromArray(pos,i));
              if(relax) v.addScaledVector(delta.fromArray(relax,i),(p.giant??0)*.01);
              if(clips && mix[n]) delta.fromArray(baked,i).addScaledVector(v,mix[n]).toArray(baked,i);
              v.multiplyScalar(field.scale).toArray(data,j);
            } else if(clips && mix[n]) v.fromArray(normal,i).addScaledVector(delta,mix[n]).toArray(normal,i);
          }
          if(key==='POSITION') bounds(a,data);
        }
      }
      const shell=p.species==='goblin' && p.chitin ? chitinRelief(pos.length) : undefined;
      if(shell) for(let j=0;j<pos.length;j++) {
        baked[j]+=shell.positions[j]*bindHeight*p.chitin!*.01;
        normal[j]+=shell.normals[j]*p.chitin!*.01;
      }
      for(let j=0;j<pos.length;j+=3) {
        v.fromArray(baked,j).multiplyScalar(field.scale).toArray(pos,j);
        if(clips || shell) v.fromArray(normal,j).normalize().toArray(normal,j);
      }
      bounds(json.accessors[pr.attributes.POSITION],pos);
    }
  }
  // Godot requests tangents even on untextured gum, palate and tusk surfaces.
  // Provide planar UVs only on those inserts. Never replace the artist's UVs.
  const chunks:Float32Array[]=[];
  let length=bytes.byteLength-8;
  for(const mesh of json.meshes) for(const {attributes:a} of mesh.primitives) {
    if(a.TEXCOORD_0!==undefined) continue;
    const pos=floats(a.POSITION), count=pos.length/3, uv=new Float32Array(count*2);
    for(let i=0;i<count;i++) {
      uv[2*i]=pos[3*i]+.31*pos[3*i+2];
      uv[2*i+1]=pos[3*i+1]-.57*pos[3*i+2];
    }
    const bufferView=json.bufferViews.push({buffer:0,byteOffset:length,byteLength:uv.byteLength,target:34962})-1;
    a.TEXCOORD_0=json.accessors.push({bufferView,componentType:5126,count,type:'VEC2'})-1;
    chunks.push(uv);
    length+=uv.byteLength;
  }
  const bin=new Uint8Array(length+8);
  bin.set(new Uint8Array(bytes));
  new DataView(bin.buffer).setUint32(0,length,true);
  let cursor=bytes.byteLength;
  for(const uv of chunks) { bin.set(new Uint8Array(uv.buffer),cursor);cursor+=uv.byteLength; }
  json.buffers[0].byteLength=length;
  if(clips) return addFantasyMotion(json,bin.subarray(8),clips,{ids,parents,rest,local,lift},field,p,weights,runtime);
  return pack(json,bin);
}
