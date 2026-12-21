import {Vector3,BufferGeometry,BufferAttribute} from 'three';
import {Glb} from './glb';

export const stages=5, brace=.103;
const half=1.01,fade=.17,serving=.094;

//#GPT: bend each limb by rotating consecutive arc segments. Find the
// curvature at which the two kinks and the tips preserve string length.
function bend(draw:number) {
  function curve(bend:number) {
    const samples=[new Vector3()];
    for(let i=1;i<=128;i++) {
      const t=(i-.5)/128,z=t*half;
      const slope=Math.max(0,(z-fade)/(half-fade));
      const a=bend*slope;
      const tangent=new Vector3(0,-.2*slope,1).applyAxisAngle(new Vector3(1,0,0),a);
      tangent.sub(new Vector3(0,-.2*slope,1)).multiplyScalar(half/128);
      samples.push(tangent.add(samples[i-1]));
    }
    return samples;
  }
  let lo=0,hi=1.65;
  for(let i=0;i<20;i++) {
    const mid=(lo+hi)*.5,p=curve(mid)[128];
    if(Math.hypot(half-serving+p.z,draw-.098+p.y)>half-serving) lo=mid;else hi=mid;
  }
  const samples=curve((lo+hi)/2);
  return (v:Vector3)=>{
    const u=Math.min(128,Math.abs(v.z)*128/half),i=Math.min(127,Math.floor(u));
    const shift=samples[i].clone().lerp(samples[i+1],u-i);
    shift.z*=Math.sign(v.z);
    return v.add(shift);
  };
}

//#GPT: two sections of serving meet the fingers across a short straight
// contact patch. The original bow has no intermediate string vertices.
function stringMesh(draw:number,deform:ReturnType<typeof bend>) {
  const pos:number[]=[],tri:number[]=[];
  const ends=[deform(new Vector3(-.003,-.095,-half)),new Vector3(0,-draw,-serving),
    new Vector3(0,-draw,serving),deform(new Vector3(-.008,-.101,half))];
  for(const [j,end] of ends.entries()) for(let k=0;k<10;k++) {
    const angle=Math.PI*2*k/10;
    pos.push(end.x+.0032*Math.cos(angle),end.y+.0032*Math.sin(angle),end.z);
    const a=10*j+k,b=10*j+(k+1)%10;
    if(j<3) tri.push(a,b,a+10,b,b+10,a+10);
  }
  return {pos:new Float32Array(pos),tri:new Uint32Array(tri)};
}
function normals(p:Float32Array,index:Uint32Array) {
  const geo=new BufferGeometry();
  geo.setAttribute('position',new BufferAttribute(p,3));
  geo.setIndex(new BufferAttribute(index,1));
  geo.computeVertexNormals();
  return geo.getAttribute('normal').array as Float32Array;
}

//#GPT: create synchronized blend shapes for limbs and string on the weapon.
// Each morph has its own normals so glancing light follows the bend.
function flex(g:Glb,prop:Glb,mesh:any,draw:number) {
  mesh.weights=Array(stages).fill(0);
  mesh.extras={targetNames:mesh.weights.map((_:number,i:number)=>'Draw_'+(i+1))};
  const curves=Array.from({length:stages},(_,j)=>{
    const length=brace+(draw-brace)*(j+1)/stages;
    const move=bend(length);
    return {move,string:stringMesh(length,move)};
  });
  const start=stringMesh(brace,v=>v);
  for(const [i,p] of mesh.primitives.entries()) {
    const ref=prop.doc.meshes[0].primitives[i];
    const isString=i===2;
    const pos=isString?start.pos:prop.read(ref.attributes.POSITION,3);
    const indices=isString?start.tri:prop.read(ref.indices,1,true);
    const n=isString?normals(pos,indices):prop.read(ref.attributes.NORMAL,3);
    if(isString) {
      p.attributes={POSITION:g.append(pos,3,true),NORMAL:g.append(n,3)};
      p.indices=g.append(indices,1);
      p.material=g.doc.materials.push({name:'Serving',doubleSided:true,
        pbrMetallicRoughness:{baseColorFactor:[.87,.66,.29,1],metallicFactor:0,roughnessFactor:.72}})-1;
    }
    p.targets=curves.map(({move,string})=>{
      const shape=isString?string.pos:pos.slice();
      if(!isString) for(let k=0;k<shape.length;k+=3)
        move(new Vector3().fromArray(pos,k)).toArray(shape,k);
      const next=isString||i===0?normals(shape,indices):n;
      return {POSITION:g.append(shape.map((x,k)=>x-pos[k]),3,true),
        NORMAL:g.append(next.map((x,k)=>x-n[k]),3)};
    });
  }
}

//#GPT: merge only the static, calibrated library prop. Preserve its authored
// materials. Both browser and Godot play the same self-contained GLB.
export function equip(g:Glb,prop:Glb,socket:number,draw:number,rear:number) {
  const dst=g.doc,src=prop.doc;
  const offset=g.appendBinary(prop);
  for(const key of ['images','samplers','textures','materials']) dst[key]??=[];
  const v=dst.bufferViews.length,a=dst.accessors.length,s=dst.samplers.length;
  const im=dst.images.length,t=dst.textures.length,m=dst.materials.length;
  for(const view of src.bufferViews) dst.bufferViews.push({...view,byteOffset:(view.byteOffset??0)+offset});
  for(const acc of src.accessors) dst.accessors.push({...acc,bufferView:acc.bufferView+v});
  for(const image of src.images) dst.images.push({...image,bufferView:image.bufferView+v});
  dst.samplers.push(...src.samplers??[]);
  for(const tex of src.textures) dst.textures.push({...tex,source:tex.source+im,
    sampler:tex.sampler===undefined?undefined:tex.sampler+s});
  for(const mat of structuredClone(src.materials)) {
    const p=mat.pbrMetallicRoughness;
    for(const slot of [p?.baseColorTexture,p?.metallicRoughnessTexture,mat.normalTexture,mat.occlusionTexture,mat.emissiveTexture])
      if(slot) slot.index+=t;
    dst.materials.push(mat);
  }
  const mesh=structuredClone(src.meshes[0]);
  for(const pr of mesh.primitives) {
    pr.indices+=a;pr.material+=m;
    for(const k in pr.attributes) pr.attributes[k]+=a;
  }
  if(draw) flex(g,prop,mesh,draw);
  const marker=dst.nodes[socket],e=marker.extras;
  const pos=new Vector3().fromArray(e.axis).multiplyScalar(rear*e.units);
  const id=dst.nodes.push({name:draw?'IK_Bow':'IK_Spear',mesh:dst.meshes.push(mesh)-1,
    rotation:e.orientation,scale:[e.units,e.units,e.units],translation:pos.toArray()})-1;
  (marker.children??=[]).push(id);
  return id;
}
