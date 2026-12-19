import { orcIdentity, orcPivot } from './orcIdentity';
import { fitChin, guardRims } from './fitChin';
import { ogreHead } from './ogreHead';
import { traits, pinna, nasal } from './faceTraits';
import { Matrix4, Vector3 } from 'three';

export const neutral = { eyeSize: 0, spacing: 0, tilt: 0, jaw: 0, mouth: 0, age: 0, ogre: 0, ...traits };
export type Face = typeof neutral;

function smooth(t: number) {
  const x = Math.max(0, Math.min(1, t));
  return x*x*(3-2*x);
}

//#GPT: one rest-space field for the archer's skin, eyelids, eyeballs and oral inserts.
// Coordinates in metres. The eye centres come from the bind pose, not the skin surface.
export function warp(p: Vector3, f: Face, tooth = false) {
  const { x, y, z } = p;
  const a = Math.abs(x), sign = Math.sign(x);
  if (tooth) {
    // //#GPT: tusk tips in front of the upper lip must not inherit the nose or brow deformation.
    const u = smooth((.055-a)/.031);
    p.x += x*(f.jaw*.0012+u*f.mouth*.00072+f.ogre*.0055);
    p.y -= f.ogre*.00006;
    p.z += f.ogre*.000235;
    return p;
  }
  if (f.earStyle || f.ears || f.earSize || f.earAngle) pinna(p, f);
  if (f.nose || f.noseWidth || f.noseTip) nasal(p, f);
  if (y < .805 || y > .981 || a > .082 || z < -.04) return f.ogre ? ogreHead(p,f.ogre) : p;
  const dx = a-.02164, dy = y-.9284;
  const orbit = smooth((.0216-Math.abs(dx))/.0106)*smooth((.028-Math.abs(dy))/.017)
    * smooth((z-.012)/.023);
  const eyeGain = f.ogre*smooth((.944-y)/.006)*smooth((.071-z)/.013);
  const angle = (f.tilt+.62*eyeGain)*.0014, scale = 1+f.eyeSize*.0015-.0012*eyeGain;
  const u = scale*Math.cos(angle)-1, w = scale*Math.sin(angle);
  p.x += sign*orbit*(dx*u-dy*w+f.spacing*.000024+eyeGain*.000028);
  p.y += orbit*(dy*u+dx*w);
  p.z += orbit*(z-.0472)*(scale-1);

  const lower = smooth((y-.805)/.05)*smooth((.907-y)/.017)*smooth((.079-a)/.034)*smooth((z+.04)/.05);
  const lips = smooth((.055-a)/.031)*smooth((.9-y)/.011)*smooth((y-.854)/.021)*smooth((z-.01)/.016);
  p.x += x*(lower*f.jaw*.0012 + lips*f.mouth*.00072);
  // Soft tissue changes only. Keep the eye openings, mouth and the jaw hinge stable.
  const sag = f.age*.000008*smooth((.919-y)/.007);
  const cheek = smooth((a-.023)/.015)*smooth((.06-a)/.019)*smooth((z+.005)/.033);
  const bag = Math.exp(-(((y-.912)/.006)**2+((a-.025)/.015)**2))*smooth((z-.025)/.02);
  p.y -= sag*(5*cheek*Math.exp(-(((y-.886)/.023)**2))+1.6*bag);
  p.z += sag*(2.2*bag-3.5*cheek*Math.exp(-(((y-.896)/.014)**2)));
  p.x += sign*sag*3*cheek*Math.exp(-(((y-.869)/.018)**2));
  return f.ogre ? ogreHead(p,f.ogre) : p;
}

//#GPT: update eye and lip joint centres together with inverse binds. Jaw width leaves the central hinge fixed.
function joints(json: any, floats: (i: number) => Float32Array, face: Face, orc:boolean) {
  const skin = json.skins[0], matrices = floats(skin.inverseBindMatrices);
  const bind = new Map<number, Matrix4>();
  skin.joints.forEach((id: number, i: number) => bind.set(id, new Matrix4().fromArray(matrices, i*16).invert()));
  skin.joints.forEach((id: number, i: number) => {
    const node = json.nodes[id];
    if (!/^(mixamorig:(Left|Right)Eye|lip)/.test(node.name)) return;
    const parent = json.nodes.findIndex((n: any) => n.children?.includes(id));
    const world = bind.get(id)!.clone();
    const rest=new Vector3().setFromMatrixPosition(world);
    const pivot=orc ? orcPivot(rest,face,node.name) : warp(rest,face);
    node.translation = pivot.clone().applyMatrix4(bind.get(parent)!.clone().invert()).toArray();
    world.setPosition(pivot).invert().toArray(matrices, i*16);
  });
}

//#GPT: bake into a fresh copy. The pilot has packed float accessors, including sparse expression deltas.
export function shapeFace(src: ArrayBuffer, face: Face, orc=false) {
  const buf = src.slice(0), header = new DataView(buf);
  const len = header.getUint32(12, true), bin = 28+len;
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 20, len)));
  const offset = (a: any) => bin+(json.bufferViews[a.bufferView].byteOffset || 0)+(a.byteOffset || 0);
  const floats = (id: number) => {
    const a = json.accessors[id];
    if (a.componentType !== 5126 || json.bufferViews[a.bufferView].byteStride) throw Error('Unsupported face layout');
    return new Float32Array(buf, offset(a), a.count*(a.type === 'MAT4' ? 16 : 3));
  };
  // //#GPT: newer rigs carry eyelids in the face mesh, older ones use two separate shells.
  const nodes = new Set(json.nodes.map((n: any) => n.name));
  const lids = json.meshes.some((mesh: any) => ['Left','Right'].every(side =>
    mesh.extras?.targetNames?.includes('eyeBlink' + side + '_arc')));
  if (!nodes.has('Eye_L') || !nodes.has('Eye_R') || (!orc && !lids && !(nodes.has('EyeLid_L') && nodes.has('EyeLid_R'))))
    throw Error('Missing eye inserts');
  joints(json, floats, face,orc);
  const deform=orc ? orcIdentity : warp;
  const point = new Vector3(), result = new Vector3(), delta = new Vector3();
  const axis = [new Vector3(), new Vector3(), new Vector3()];
  const normal = new Vector3(), temp = new Vector3();
  for (const mesh of json.meshes) for (const pr of mesh.primitives) {
    const tooth = mesh.name?.startsWith('Teeth_') || json.materials[pr.material]?.name?.startsWith('teeth_');
    const pos = floats(pr.attributes.POSITION), normals = floats(pr.attributes.NORMAL);
    const old = pos.slice();
    for (let j = 0; j < pos.length; j += 3) {
      if (pos[j+1] < .805) continue;
      point.fromArray(old, j);
      deform(result.copy(point), face, tooth).toArray(pos, j);
      if (result.equals(point)) continue;
      // Inverse transpose from the local derivatives, preserving the original seam normals.
      for (let k = 0; k < 3; k++) {
        const d = axis[k].copy(point);
        d.setComponent(k, d.getComponent(k)+.000001);
        deform(d, face, tooth).sub(result);
      }
      normal.set(0, 0, 0);
      for (let k = 0; k < 3; k++)
        normal.addScaledVector(temp.crossVectors(axis[(k+1)%3], axis[(k+2)%3]), normals[j+k]);
      normal.normalize().toArray(normals, j);
    }
    const bounds = (id: number, data: Float32Array, sparse = false) => {
      const min = Array(3).fill(sparse ? 0 : Infinity), max = Array(3).fill(sparse ? 0 : -Infinity);
      for (let j = 0; j < data.length; j++) {
        min[j%3] = Math.min(min[j%3], data[j]);
        max[j%3] = Math.max(max[j%3], data[j]);
      }
      Object.assign(json.accessors[id], { min, max });
    };
    const index = json.accessors[pr.indices];
    const Index = index.componentType === 5123 ? Uint16Array : index.componentType === 5121 ? Uint8Array : Uint32Array;
    const triangles = new Index(buf, offset(index), index.count);
    if (!orc && pos.length > 30000) guardRims(old, pos, triangles);
    bounds(pr.attributes.POSITION, pos);
    const jaw = new Float32Array(pos.length);
    for (const target of pr.targets ?? []) {
      const id = target.POSITION;
      if (id === undefined) continue;
      const s = json.accessors[id].sparse;
      const data = s ? new Float32Array(buf, offset(s.values), s.count*3) : floats(id);
      const indices = !s ? null : s.indices.componentType === 5121 ? new Uint8Array(buf, offset(s.indices), s.count)
        : s.indices.componentType === 5123 ? new Uint16Array(buf, offset(s.indices), s.count)
        : new Uint32Array(buf, offset(s.indices), s.count);
      for (let j = 0; j < data.length; j += 3) {
        const i = indices ? indices[j/3]*3 : j;
        if (old[i+1] < .79 || !(data[j] || data[j+1] || data[j+2])) continue;
        point.fromArray(old, i).add(delta.fromArray(data, j));
        deform(point, face, tooth).sub(result.fromArray(pos, i)).toArray(data, j);
      }
      const key = mesh.extras?.targetNames?.[pr.targets.indexOf(target)];
      if (key === 'jawOpen') {
        if (!indices) jaw.set(data);
        else indices.forEach((index, j) => jaw.set(data.subarray(j*3,j*3+3), index*3));
      }
      if (!orc && key === 'full' && !s && pos.length > 30000) {
        fitChin(pos, data, jaw, triangles);
      }
      bounds(id, data, !!s);
    }
  }
  return pack(json, new Uint8Array(buf, bin-8));
}

//#GPT: retain original images, indices, sparse data and alignment when JSON size changes.
export function pack(json: any, binary: Uint8Array) {
  const bytes = new TextEncoder().encode(JSON.stringify(json));
  const size = Math.ceil(bytes.length/4)*4;
  const out = new Uint8Array(20+size+binary.length);
  new Uint32Array(out.buffer, 0, 5).set([0x46546c67, 2, out.length, size, 0x4e4f534a]);
  out.fill(32, 20, 20+size);
  out.set(bytes, 20);
  out.set(binary, 20+size);
  return out.buffer;
}

export function withBuild(buf: ArrayBuffer, weights: Record<string, number>) {
  const len = new DataView(buf).getUint32(12, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 20, len)));
  for (const mesh of json.meshes) {
    mesh.extras?.targetNames?.forEach((key: string, index: number) => {
      if (Object.hasOwn(weights, key)) mesh.weights[index] = weights[key];
    });
  }
  return pack(json, new Uint8Array(buf, 20+len));
}
