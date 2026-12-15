// Included by armour_gen_ui in the editor module.
//#GPT: the middle of the band spans most angles. Hanging bags usually occupy just a few.
function beltBounds(pr, meshes, limb) {
  const scale=pr.belt==='belt_sash' ? .028 : .012;
  const half=1.3*scale*HEIGHT*(pr.bl_width??100)/100/limb.len;
  if (pr.bl_at!=null) return [pr.bl_at/100,half];
  const bins=Array.from({length:36},()=>[]);
  for (const mesh of meshes) {
    mesh.updateMatrixWorld(true);
    const P=mesh.geometry.attributes.position;
    for (let i=0;i<P.count;i++) {
      const v=new V3().fromBufferAttribute(P,i).applyMatrix4(mesh.matrixWorld).sub(limb.a);
      const h=v.dot(limb.u);
      v.addScaledVector(limb.u,-h);
      const index=Math.floor(((limb.angOf(v.normalize())/TAU+1)%1)*bins.length);
      bins[index].push(h/limb.len);
    }
  }
  const full=bins.filter(b=>b.length);
  if (full.length<24) return [.22,half];
  const lo=median(full.map(b=>b.reduce((a,x)=>Math.min(a,x),Infinity)));
  const hi=median(full.map(b=>b.reduce((a,x)=>Math.max(a,x),-Infinity)));
  return [(lo+hi)/2,Math.max(half,(hi-lo)*.55)];
}

//#GPT: generation and re-fitting use the same torso-only supports, strictly below the belt.
function supportsBelt(w, level) {
  return layerOfW(w)<level && (SOFT_KINDS.includes(w.piece)
    || ['cuirass','torso','fauld','hips','tassets'].includes(w.piece));
}

//#GPT: a fused buckle translates as one patch, feathered into the strap on both sides.
function buckleMoves(P,points,move,buckle) {
  const values=points.map(move), arc=buckle?.manual||buckle?.auto;
  if (!arc?.width) return values;
  const {cx,cz}=buckle.auto;
  const distances=points.map((_,i)=>{
    const a=Math.atan2(P.getX(i)-cx,P.getZ(i)-cz)*360/TAU;
    return Math.abs((a-arc.angle+540)%360-180)-arc.width/2;
  });
  const core=values.filter((_,i)=>distances[i]<=0);
  if (!core.length) return values;
  const shift=core.reduce((v,d)=>v.add(d),new V3()).divideScalar(core.length);
  const normal=new V3(Math.sin(arc.angle*TAU/360),0,Math.cos(arc.angle*TAU/360));
  let outer=-Infinity;
  for(const d of core) outer=Math.max(outer,d.dot(normal));
  shift.addScaledVector(normal,outer-shift.dot(normal));
  return values.map((v,i)=>{
    const t=Math.max(0,Math.min(1,1-distances[i]/14));
    return v.lerp(shift,t*t*(3-2*t));
  });
}

//#GPT: sample saved belts against the currently worn layers, even after the last shirt comes off.
function seatSavedBelt(wall, on) {
  if (!bodyGeo || !wall.item || !wall.pts.length) return;
  const { limb } = limbOf('cuirass', 'C');
  const geo = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(wall.pts, 3));
  geo.computeBoundsTree();
  const far = .6 * HEIGHT, n = 72;
  const underneath = on.filter(w => supportsBelt(w,wall.L));
  const surfaces = underneath.map(w => {
    const tri = [];
    for (const mesh of WORN.get(w.item).meshes) {
      mesh.updateMatrixWorld(true);
      const g = mesh.geometry, P = g.attributes.position, idx = mesh.userData.pieceIndex || g.index?.array;
      const v = new V3();
      for (let i=0; i<(idx ? idx.length : P.count); i++) {
        v.fromBufferAttribute(P,idx ? idx[i] : i).applyMatrix4(mesh.matrixWorld);
        tri.push(v.x,v.y,v.z);
      }
    }
    if (!tri.length) return null;
    const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(tri,3));
    g.computeBoundsTree();
    return {g,soft:SOFT_KINDS.includes(w.piece)};
  }).filter(Boolean);
  const height = p => p.clone().sub(limb.a).dot(limb.u) / limb.len;
  const attrs = geo.attributes.position;
  let lo=Infinity, hi=-Infinity;
  for (let i=0;i<attrs.count;i++) {
    const h=height(new V3().fromBufferAttribute(attrs,i));
    lo=Math.min(lo,h); hi=Math.max(hi,h);
  }
  if (!(hi>lo)) return;
  const rows = [.18,.5,.82].map(f => {
    const o=limb.axis(lo+(hi-lo)*f);
    return Array.from({length:n},(_,i)=>{
      const d=limb.out(i*TAU/n), h=castOn(geo,o,d,far);
      if (!h) return null;
      const body=castAll(o,d,far).filter(x=>!kindOfHit(x) && skinOf(x,['Arm','Hand','Head'])<=.5);
      if (!body.length) return null;
      let own=body[0].distance;
      for (const x of body) { if (x.distance-own>.04*HEIGHT) break; own=x.distance; }
      let hard=own, soft=0;
      for (const layer of surfaces) {
        const hit=castOn(layer.g,o.clone().addScaledVector(d,far),d.clone().negate(),far);
        if (!hit || far-hit.distance < own-MM(3) || far-hit.distance>own+.06*HEIGHT) continue;
        if (layer.soft) soft+=MM(CINCH_LAYER);
        else hard=Math.max(hard,far-hit.distance);
      }
      return Math.max(own+soft,hard)+MM(1.2)-h.distance;
    });
  });
  const valid = rows.filter(row=>row.filter(v=>v!==null).length>=.7*n);
  if (!valid.length) return;
  // Do not collapse a missing sector or press an attachment through the supporting surface.
  const offsets = valid.map(row=>snugRow(row.map(x=>x??0),1));
  const move = p => {
    const t=height(p), d=p.clone().sub(limb.axis(t)), r=d.length();
    if (r<1e-6) return new V3();
    d.multiplyScalar(1/r);
    const a=((limb.angOf(d)/TAU)%1+1)%1*n, j=Math.floor(a)%n;
    const read=row=>row[j]+(row[(j+1)%n]-row[j])*(a-Math.floor(a));
    const u=Math.max(0,Math.min(1,((t-lo)/(hi-lo)-.18)/.64))*(offsets.length-1);
    const b=Math.floor(u), v=read(offsets[b]), end=read(offsets[Math.min(offsets.length-1,b+1)]);
    return d.multiplyScalar(Math.max(-.05*HEIGHT,Math.min(.05*HEIGHT,v+(end-v)*(u-b))));
  };
  for (const mesh of wall.meshes) {
    const P=mesh.geometry.attributes.position, M=mesh.matrixWorld, inv=M.clone().invert();
    const points=Array.from({length:P.count},(_,i)=>new V3().fromBufferAttribute(P,i).applyMatrix4(M));
    if (!points.length) continue;
    const box=new THREE.Box3().setFromPoints(points), size=box.getSize(new V3());
    // Separate buckles and pouches travel as a unit.
    const delta=Math.max(size.x,size.z)<.09*HEIGHT ? move(box.getCenter(new V3())) : null;
    const moves=delta ? null : buckleMoves(P,points,move,wall.item.buckle);
    mesh.userData.cinch0=P.array.slice();
    points.forEach((p,i)=>{
      p.add(delta || moves[i]).applyMatrix4(inv);
      P.setXYZ(i,p.x,p.y,p.z);
    });
    P.needsUpdate=true;
    mesh.geometry.computeBoundingSphere();
  }
  wall.pts=beltBand(wall.item,wall.meshes);
}
