//#GPT: Centre the sampling cylinder inside the garment when the spine sits on its back wall.
function cuirassAxis(limb) {
  const d = limb.out(limb.angOf(FRONT)), offsets = [];
  for (const t of [.22,.32,.42,.52,.62,.72]) {
    const o = limb.axis(t), reach = .22 * HEIGHT;
    const hits = castAll(o.addScaledVector(d, -reach), d, 2 * reach)
      .filter(h => skinOf(h, ['Arm','Hand','Head','Neck']) < .5);
    if (hits.length < 2) continue;
    const lo = hits[0].distance - reach, hi = hits.at(-1).distance - reach;
    if (hi - lo > .045 * HEIGHT) offsets.push((hi + lo) / 2);
  }
  if (offsets.length < 3) return limb;
  const offset = median(offsets);
  if (Math.abs(offset) < .024 * HEIGHT || Math.abs(offset) > .10 * HEIGHT) return limb;
  return new Limb(limb.axis(0).addScaledVector(d, offset), limb.axis(1).addScaledVector(d, offset));
}

//#GPT: Include attached clothing and rigid details, excluding rays escaping along arms and hair.
function torsoOutside(o, d, first, foreign) {
  const hits = castAll(o, d, .21 * HEIGHT);
  let result = first;
  for (const h of hits) {
    if (skinOf(h, foreign) > .5) break;
    if (result && h.distance - result.distance > .048 * HEIGHT) break;
    result = h;
  }
  return result;
}

//#GPT: Sample the upper arm in chest space so torso rotation doesn't inflate the plate.
// The fitted clearance is shared by preview, masks and export. No animation keys are edited.
function shoulderEnvelope(side, centre, arm, span, sign) {
  const pos = bodyGeo.attributes.position, count = Math.min(SKIN_VERTS,pos.count);
  const pivot = BONES.indexOf(PB.spine2 || PB.spine1);
  if (pivot < 0) return () => 0;
  const ids = [], bones = new Set([PB['arm_'+side],PB['shoulder_'+side]]);
  const p = new V3(), q = new V3(), v = new V3();
  for (let i=0;i<count;i++) {
    p.fromBufferAttribute(pos,i);
    if (p.distanceToSquared(arm) > span*span) continue;
    let share = 0;
    for (let j=i*4;j<i*4+4;j++) if (bones.has(BONES[vBone[j]])) share+=vW[j];
    if (share>.12) ids.push(i);
  }
  const N=24, grid=Array.from({length:N},()=>Array(N).fill(0));
  const saved=pose, mats=BONES.map(()=>new THREE.Matrix4());
  try {
    for (pose of ['rest','side','front','guard_high','two_high','guard','two','down']) {
      applyPose();
      const inv=BONES[pivot].matrixWorld.clone().multiply(SKEL.boneInverses[pivot]).invert();
      mats.forEach((m,k)=>m.copy(inv).multiply(BONES[k].matrixWorld).multiply(SKEL.boneInverses[k]));
      for (const i of ids) {
        p.fromBufferAttribute(pos,i); q.set(0,0,0);
        for (let j=i*4;j<i*4+4;j++) if (vW[j]>0)
          q.addScaledVector(v.copy(p).applyMatrix4(mats[vBone[j]]),vW[j]);
        const x=Math.round(16*sign*(q.x-centre.x)/span), y=Math.round(16*(q.y-arm.y)/span)+16;
        if (x>=0 && x<=17 && y>=0 && y<N)
          grid[y][x]=Math.max(grid[y][x],(arm.z-q.z)/span);
      }
    }
  } finally { pose=saved; restPose(); }
  const dilated = grid.map((row,i)=>row.map((z,j)=>{
    for (let y=Math.max(0,i-1);y<=Math.min(N-1,i+1);y++)
      for (let x=Math.max(0,j-1);x<=Math.min(N-1,j+1);x++) z=Math.max(z,grid[y][x]);
    return z;
  }));
  const g=blur(dilated,3,false);
  return (x,y,z) => {
    const u=x*16, v=y*16+16, i=Math.floor(v), j=Math.floor(u);
    if (i<0 || j<0 || i>=N-1 || j>=N-1) return 0;
    const row=k=>g[k][j]+(g[k][j+1]-g[k][j])*(u-j);
    const depth=row(i)+(row(i+1)-row(i))*(v-i);
    const back=(arm.z-z)/span;
    return span*smooth(.04,.28,back)*Math.min(.18,Math.max(0,depth+.04-back));
  };
}

//#GPT: Blend only the armhole and shoulder band toward the skin under them.
// Use existing bones so the same four influences animate in the viewer and in the GLB.
function fitShoulderEdges(acc, flags, mix) {
  const pos = bodyGeo.attributes.position, ix = bodyGeo.index.array;
  const p = new V3(), a = new V3(), b = new V3(), c = new V3(), bc = new V3();
  const centre = joint('neck');
  if (!centre) return;
  for (const side of ['L','R']) {
    const arm = joint('arm_'+side), collar = joint('shoulder_'+side);
    if (!arm || !collar) continue;
    const span = Math.abs(arm.x-centre.x);
    if (span < .025*HEIGHT) continue;
    const sign = Math.sign(arm.x-centre.x);
    const clearance = shoulderEnvelope(side,centre,arm,span,sign);
    const allowed = new Set([PB['arm_'+side],PB['shoulder_'+side],PB.spine,PB.spine1,PB.spine2,PB.neck].filter(Boolean));
    for (let i=0;i<flags.length;i++) {
      if (!flags[i]) continue;
      p.fromArray(acc.v,3*i);
      const x = sign*(p.x-centre.x)/span, y=(p.y-arm.y)/span;
      const weight = smooth(.40,.86,x)*(1-smooth(1.05,1.30,x))*smooth(-1.04,-.48,y)*(1-smooth(.5,.8,y));
      if (weight < .001) continue;
      const pad = clearance(x,y,p.z)*weight;
      acc.v[3*i+2] -= pad;
      const hit = bodyGeo.boundsTree.closestPointToPoint(p,{},0,.36*span);
      if (!hit) continue;
      const j = hit.faceIndex*3;
      a.fromBufferAttribute(pos,ix[j]); b.fromBufferAttribute(pos,ix[j+1]); c.fromBufferAttribute(pos,ix[j+2]);
      if (!THREE.Triangle.getBarycoord(hit.point,a,b,c,bc)) continue;
      const m = new Map();
      for (let t=0;t<3;t++) for (let k=4*ix[j+t];k<4*ix[j+t]+4;k++) {
        const id=vBone[k], w=vW[k]*bc.getComponent(t);
        if (w>0 && allowed.has(BONES[id])) m.set(id,(m.get(id)||0)+w);
      }
      const sum=[...m.values()].reduce((s,w)=>s+w,0);
      if (sum<.5) continue;
      const strength = (flags[i]&1) ? .095 : .65;
      mix(i,weight*strength,[...m.keys()],[...m.values()].map(w=>w/sum));
    }
  }
}

//#GPT: Test actual posed forearm and hand triangles against the generated plates before export.
// Compact the indexed surfaces once and refit the two BVHs across the editor's test poses.
function cuirassContacts() {
  const pos = bodyGeo.attributes.position, indices = bodyGeo.index.array;
  const distal = new Set();
  for (const s of 'LR') PB['forearm_' + s]?.traverse(b => { if (b.isBone) distal.add(b); });
  if (!distal.size) return [];
  const mask = new Uint8Array(Math.min(pos.count, SKIN_VERTS));
  for (let i=0; i<mask.length; i++) {
    let share = 0;
    for (let j=i*4; j<i*4+4; j++) if (distal.has(BONES[vBone[j]])) share += vW[j];
    mask[i] = share > .65;
  }
  const arms = [], surfaces = [];
  for (let i=0; i<indices.length; i+=3) {
    const a=indices[i], b=indices[i+1], c=indices[i+2];
    if (mask[a] && mask[b] && mask[c]) arms.push([a,b,c]);
  }
  if (!arms.length) return [];
  const matrices = BONES.map(() => new THREE.Matrix4());
  function surface(vertices, bi, bw, faces) {
    const g = new THREE.BufferGeometry(), ids = new Map(), triangles = [];
    const id = i => { if (!ids.has(i)) ids.set(i,ids.size); return ids.get(i); };
    for (const face of faces) for (let j=2; j<face.length; j++)
      triangles.push(id(face[0]),id(face[j-1]),id(face[j]));
    const out = new THREE.BufferAttribute(new Float32Array(ids.size*3),3);
    g.setAttribute('position',out); g.setIndex(triangles);
    const v=new V3(), q=new V3(), sum=new V3();
    surfaces.push({g, update() {
      for (const [i,k] of ids) {
        v.fromArray(vertices,3*i); sum.set(0,0,0);
        for (let j=i*4; j<i*4+4; j++) if (bw[j]>0)
          sum.addScaledVector(q.copy(v).applyMatrix4(matrices[bi[j]]),bw[j]);
        out.setXYZ(k,sum.x,sum.y,sum.z);
      }
      g.computeBoundingBox();
      if (g.boundsTree) g.boundsTree.refit(); else g.computeBoundsTree();
    }});
    return g;
  }
  const armGeo = surface(pos.array,vBone,vW,arms);
  for (const {acc} of parts) {
    const faces=acc.f.filter((_,k)=>acc.m[k]===PLATE);
    if (faces.length) surface(acc.v,acc.bi,acc.bw,faces);
  }
  if (surfaces.length === 1) return [];
  const initial = pose, hits = [], identity = new THREE.Matrix4();
  try {
    for (pose of ['rest','side','front','squat','down','elbows','guard','guard_high','two','two_high']) {
      applyPose();
      matrices.forEach((m,i)=>m.multiplyMatrices(BONES[i].matrixWorld,SKEL.boneInverses[i]));
      surfaces.forEach(s=>s.update());
      if (surfaces.slice(1).some(s=>s.g.boundsTree.intersectsGeometry(armGeo,identity))) hits.push(pose);
    }
    return hits;
  } finally {
    pose=initial; applyPose();
    for (const {g} of surfaces) { g.disposeBoundsTree?.(); g.dispose(); }
  }
}
