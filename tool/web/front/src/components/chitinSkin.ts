import { Color, MeshStandardMaterial, MeshBasicMaterial, TextureLoader, SRGBColorSpace, type Mesh, type Texture } from 'three';
import plateUrl from './chitin.jpg';
import { reachPresets } from './longArms';
import { fantasyField } from './fantasyProportions';
import { pack } from '../screens/faceShape';

//#GPT: the fit is normalized to unit stature. Neither growth nor shedding
// should change the joint transforms, rest pose or the player's facial kit.
export const bindHeight=3/fantasyField(reachPresets.giantForm).scale;

type Skin=MeshStandardMaterial|MeshBasicMaterial;
const uniforms=new WeakMap<Skin,{value:number}>();
let shell:Texture|undefined;

const lidBase=new WeakMap<Skin,Color>();
const lidTint=[.20,.33,1.27];

//#GPT: eyelids use a separate UV island and texture. Leave the eyeballs intact.
export function previewLids(mesh:Mesh,amount:number) {
  const mat=mesh.userData.lit??mesh.material;
  if(mat?.name!=='eyelid_skin') return;
  if(!lidBase.has(mat)) lidBase.set(mat,mat.color.clone());
  const c=lidBase.get(mat)!;
  mat.color.setRGB(c.r*(1-.80*amount),c.g*(1-.67*amount),c.b*(1+.27*amount));
  mesh.userData.flat?.color?.copy(mat.color);
}

//#GPT: share one atlas, update just a uniform while scrubbing. Match the
// existing GLTF UV orientation and keep the original skin and normal map.
export function previewChitin(mesh:Mesh,amount:number) {
  for(const mat of [mesh.userData.lit??mesh.material,mesh.userData.flat]) {
    if(!(mat instanceof MeshStandardMaterial || mat instanceof MeshBasicMaterial) || !mat.map) continue;
    const existing=uniforms.get(mat);
    if(existing) {existing.value=amount;continue;}
    if(!amount) continue;
    if(!shell) {
      shell=new TextureLoader().load(plateUrl);
      shell.flipY=false;
      shell.colorSpace=SRGBColorSpace;
    }
    const factor={value:amount};
    uniforms.set(mat,factor);
    const previous=mat.onBeforeCompile;
    mat.onBeforeCompile=(shader,renderer)=>{
      previous.call(mat,shader,renderer);
      shader.uniforms.shellAtlas={value:shell};
      shader.uniforms.shellWeight=factor;
      shader.fragmentShader='uniform sampler2D shellAtlas; uniform float shellWeight;\n'+shader.fragmentShader
        .replace('#include <map_fragment>',`
          #include <map_fragment>
          diffuseColor.rgb=mix(diffuseColor.rgb,diffuse*texture2D(shellAtlas,vMapUv).rgb,shellWeight);
        `);
    };
    mat.customProgramCacheKey=()=> 'sf3d-chitin';
    mat.needsUpdate=true;
  }
}

//#GPT: standalone GLB viewers need a single baked albedo. Keep all other
// textures and materials untouched. Godot receives both maps separately.
export async function chitinAtlas() {
  const response=await fetch(plateUrl);
  if(!response.ok) throw Error('Chitin atlas '+response.status);
  return new Uint8Array(await response.arrayBuffer());
}

export async function colourChitin(model:ArrayBuffer,percent?:number) {
  if(!percent) return model;
  const length=new DataView(model).getUint32(12,true);
  const doc=JSON.parse(new TextDecoder().decode(new Uint8Array(model,20,length)));
  const pr=doc.meshes[0].primitives[0];
  const pbr=doc.materials[pr.material].pbrMetallicRoughness;
  const lid=doc.materials.find((m:{name:string})=>m.name==='eyelid_skin')?.pbrMetallicRoughness;
  if(lid?.baseColorFactor) lidTint.forEach((v,i)=>{
    lid.baseColorFactor[i]=Math.min(1,lid.baseColorFactor[i]*(1+(v-1)*percent*.01));
  });
  const image=doc.images[doc.textures[pbr.baseColorTexture.index].source];
  const view=doc.bufferViews[image.bufferView];
  const bin=new Uint8Array(model,28+length);
  let bytes=await chitinAtlas();
  if(percent<100) {
    const [skin,plates]=await Promise.all([
      createImageBitmap(new Blob([bin.slice(view.byteOffset??0,(view.byteOffset??0)+view.byteLength)])),
      createImageBitmap(new Blob([bytes.slice()]))
    ]);
    const canvas=document.createElement('canvas');
    canvas.width=skin.width;canvas.height=skin.height;
    const ctx=canvas.getContext('2d')!;
    ctx.drawImage(skin,0,0);
    ctx.globalAlpha=percent*.01;
    ctx.drawImage(plates,0,0,canvas.width,canvas.height);
    skin.close();plates.close();
    const blob=await new Promise<Blob>((ok,fail)=>canvas.toBlob(b=>b?ok(b):fail(Error('JPEG')),'image/jpeg',.95));
    bytes=new Uint8Array(await blob.arrayBuffer());
  }
  const out=new Uint8Array(8+bin.length+Math.ceil(bytes.length/4)*4);
  new Uint32Array(out.buffer,0,2).set([out.length-8,0x004e4942]);
  out.set(bin,8);out.set(bytes,8+bin.length);
  image.bufferView=doc.bufferViews.push({buffer:0,byteOffset:bin.length,byteLength:bytes.length})-1;
  image.mimeType='image/jpeg';
  doc.buffers[0].byteLength=out.length-8;
  return pack(doc,out);
}
