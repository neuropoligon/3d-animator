import { Vector3 } from 'three';

//#GPT: keep sub-micron slivers left by the original eye and lip cuts oriented after float32 rounding.
export function guardRims(rest: Float32Array, pos: Float32Array, indices: ArrayLike<number>) {
  const a = new Vector3(), b = new Vector3(), c = new Vector3();
  const edge = new Vector3(), ref = new Vector3(), n = new Vector3();
  for (let pass=0; pass<3; pass++) {
    for (let j=0; j<indices.length; j+=3) {
      const i=indices[j]*3, k=indices[j+1]*3, l=indices[j+2]*3;
      if (rest[i+1]<.87 || rest[i+1]>.95) continue;
      a.fromArray(rest,i); b.fromArray(rest,k); c.fromArray(rest,l);
      ref.crossVectors(b.sub(a),c.sub(a));
      const area = ref.length();
      if (area===0 || area>1e-10) continue;
      ref.normalize();
      a.fromArray(pos,i); b.fromArray(pos,k); c.fromArray(pos,l);
      const signed = n.crossVectors(edge.subVectors(b,a),c.clone().sub(a)).dot(ref);
      if (signed > 0) continue;
      const grad = [new Vector3().subVectors(b,c),new Vector3().subVectors(c,a),edge].map(g=>g.cross(ref));
      grad[2].negate();
      const sum = grad.reduce((s,g)=>s+g.lengthSq(),0);
      if (sum<1e-14) continue;
      const shift = Math.min(1e-6, Math.max(1.2e-7,(area-signed)/Math.sqrt(sum)));
      [i,k,l].forEach((id,h)=>new Vector3().fromArray(pos,id).addScaledVector(grad[h],shift/Math.sqrt(sum)).toArray(pos,id));
    }
  }
}

//#GPT: keep the full morph compatible with the jaw sweep after reshaping the pilot's face.
// Only adjust full deltas. Group the UV seam duplicates to avoid cracks under the chin.
export function fitChin(pos: Float32Array, full: Float32Array, jaw: Float32Array, indices: ArrayLike<number>) {
  const groups = new Map<string, number[]>(), seams = new Map<number, number[]>();
  for (let i=0; i<pos.length; i+=3) {
    if (pos[i+1]<.81 || pos[i+1]>.907 || Math.abs(pos[i])>.068) continue;
    const key = [pos[i],pos[i+1],pos[i+2]].map(n=>Math.round(n*1e6)).join('/');
    const group = groups.get(key) ?? [];
    group.push(i);
    groups.set(key, group);
    seams.set(i, group);
  }
  const moving = (i: number) => full[i] || full[i+1] || full[i+2];
  const point = (i: number, t: number) => new Vector3().fromArray(pos,i)
    .addScaledVector(new Vector3().fromArray(jaw,i),t);
  const a = new Vector3(), b = new Vector3(), c = new Vector3();
  const u = new Vector3(), w = new Vector3(), cross = new Vector3();
  const ga = new Vector3(), gb = new Vector3(), gc = new Vector3();
  const rows: { ids:number[]; ab:Vector3; ac:Vector3; ref:Vector3; limit:number }[] = [];
  for (let j=0; j<indices.length; j+=3) {
    const ids = [indices[j]*3,indices[j+1]*3,indices[j+2]*3];
    if (!ids.every(i=>seams.has(i)) || !ids.some(moving)) continue;
    const [i,k,l] = ids;
    const rest = point(k,0).sub(point(i,0)).cross(point(l,0).sub(point(i,0))).normalize();
    for (const t of [0,.5,.7,.8,.9,1]) {
      const ab = point(k,t).sub(point(i,t)), ac = point(l,t).sub(point(i,t));
      const n = new Vector3().crossVectors(ab,ac);
      for (const ref of [rest,n.clone().normalize()]) {
        const area = n.dot(ref);
        if (area>1e-12) rows.push({ ids, ab, ac, ref, limit:area*.015 });
      }
    }
  }
  for (let round=0;round<12;round++) {
    let count = 0;
    for (const { ids, ab, ac, ref, limit } of rows) {
      a.fromArray(full,ids[0]); b.fromArray(full,ids[1]); c.fromArray(full,ids[2]);
      u.copy(ab).add(b).sub(a); w.copy(ac).add(c).sub(a);
      const gap = limit-cross.crossVectors(u,w).dot(ref);
      if (gap<=1e-14) continue;
      gb.crossVectors(w,ref); gc.crossVectors(ref,u); ga.addVectors(gb,gc).negate();
      const grad = [ga,gb,gc];
      const denom = grad.reduce((sum,g,k)=>sum+(moving(ids[k]) ? g.lengthSq() : 0),0);
      if (denom<1e-15) continue;
      count++;
      grad.forEach((g,k)=>{
        if (!moving(ids[k])) return;
        g.multiplyScalar(1.05*gap/denom);
        for (const i of seams.get(ids[k])!) {
          full[i]+=g.x; full[i+1]+=g.y; full[i+2]+=g.z;
        }
      });
    }
    if (!count) break;
  }
}
