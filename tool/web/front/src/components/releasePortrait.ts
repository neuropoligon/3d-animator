import * as THREE from 'three';

//#GPT: the face editor replaces GLBs repeatedly. Release GPU buffers and decoded skin images.
export function releasePortrait(root: THREE.Object3D) {
  const textures = new Set<THREE.Texture>();
  root.traverse(obj => {
    if (!(obj instanceof THREE.Mesh)) return;
    obj.geometry.dispose();
    if (obj instanceof THREE.SkinnedMesh) obj.skeleton?.dispose();
    for (const mat of [obj.material].flat()) {
      for (const value of Object.values(mat)) if (value instanceof THREE.Texture) textures.add(value);
      mat.dispose();
    }
  });
  for (const texture of textures) {
    texture.image?.close?.();
    texture.dispose();
  }
}
