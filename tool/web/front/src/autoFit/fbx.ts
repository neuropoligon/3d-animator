import {Group,LoadingManager,Mesh,SkinnedMesh,type Material,type Object3D} from 'three';
import {FBXLoader} from 'three/examples/jsm/loaders/FBXLoader.js';
import {GLTFExporter} from 'three/examples/jsm/exporters/GLTFExporter.js';

import {mergeVertices} from 'three/examples/jsm/utils/BufferGeometryUtils.js';

//#GPT: Mixamo may replace the dot in embedded image paths (e.g. skin_jpg).
// Edit only length-prefixed Filename strings, without shifting binary offsets.
function imagePaths(bytes:ArrayBuffer) {
  const data=new Uint8Array(bytes),view=new DataView(bytes);
  const decoder=new TextDecoder();
  if(!decoder.decode(data.subarray(0,20)).startsWith('Kaydara FBX Binary')) return bytes;
  let copy:Uint8Array|undefined;
  for(let i=8;i+9<data.length;i++) {
    if(data[i]!==83 || data[i-1]!==101 || decoder.decode(data.subarray(i-8,i)).toLowerCase()!=='filename') continue;
    const length=view.getUint32(i+1,true),end=i+5+length;
    if(length<5 || length>4096 || end>data.length) continue;
    const suffix=decoder.decode(data.subarray(end-5,end)).match(/_(jpe?g|png)$/i);
    if(!suffix) continue;
    copy??=data.slice();
    copy[end-suffix[0].length]=46;
  }
  return copy?.buffer??bytes;
}

//#GPT: accept a local Mixamo FBX With Skin without uploading the user's files.
// Only embedded maps are resolved. Reject animation-only FBXs before export.
export async function fbx(bytes:ArrayBuffer) {
  const manager=new LoadingManager();
  const blobs=new Set<string>();
  let started=false,finish!:()=>void;
  const ready=new Promise<void>(ok=>{finish=ok;});
  manager.onStart=()=>{started=true;};
  manager.onLoad=()=>finish();
  manager.setURLModifier(url=>{
    if(url.startsWith('blob:')) {blobs.add(url);return url;}
    if(url.startsWith('data:image/')) return url;
    return 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFgAI/ScL1WQAAAABJRU5ErkJggg==';
  });
  const mats=new Set<Material>();
  const root=new FBXLoader(manager).parse(imagePaths(bytes),'');
  try {
    let skin=false;
    const unbound:Object3D[]=[];
    root.traverse(node=>{
      if(node instanceof SkinnedMesh && node.skeleton?.bones.length) {
        skin=true;
        // FBXLoader expands each triangle. Index matching corners with the same
        // normals, UVs and skin weights so the normal update sees its neighbours.
        if(!node.geometry.index && !Object.keys(node.geometry.morphAttributes).length) {
          const old=node.geometry;
          node.geometry=mergeVertices(old,1e-6);
          old.dispose();
        }
      }
      if(node instanceof Mesh && !(node instanceof SkinnedMesh) && !node.children.length) unbound.push(node);
      if(node instanceof Mesh) for(const material of [node.material].flat()) mats.add(material);
    });
    if(!skin) throw Error('rig');
    if(started) await ready;
    // FBX authoring tools may include unbound control shapes larger than
    // the entire character. Measure and export the skinned character only.
    unbound.forEach(obj=>obj.removeFromParent());
    const metres=new Group();
    metres.scale.setScalar(Number(root.userData.unitScaleFactor??1)*.01);
    metres.add(root);
    metres.updateMatrixWorld(true);
    const out=await new GLTFExporter().parseAsync(metres,{
      binary:true,trs:true,onlyVisible:false,animations:root.animations
    });
    if(!(out instanceof ArrayBuffer)) throw Error('format');
    return out;
  } finally {
    for(const url of blobs) URL.revokeObjectURL(url);
    for(const mat of mats) mat.dispose();
    root.traverse(node=>{if(node instanceof Mesh) node.geometry.dispose();});
  }
}
