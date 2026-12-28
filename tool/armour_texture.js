// «Текстура брони» (2026-12-28, the user: «варианты … как изменить текстуру, всякие царапины, пятна, эмблемы …
// функционал изменения текстуры комплекта … как отдельный пункт меню»): the pieces a character has already, opened
// together as a set (or one alone), given another material, marks of use, emblems, paint - on all of them at once or
// on one - and only those that changed made again in Blender. It works on armour_set_maker.js's KIT (the same state,
// the same previews); the screen is the web shell's EquipTexture.tsx.
// Part of armour_gen_editor.html's module, right after the set maker (armour_gen_ui.editor_page puts both in).

// ------------------------------------------------------------------ each preview's own marks
// the emblems and the damage are drawn by the materials' shader from uniforms: in a set every piece has its own
const kitU = () => {
  const U = {}; for (const [k, u] of Object.entries({ ...DECAL, ...DMG })) U[k] = { value: Array.isArray(u.value) ? u.value.map((v) => v.clone()) : u.value };
  U.uDecalN.value = U.uDmgN.value = 0; return U;
};
function kitMat(src, e) {
  const c = src.clone(); c.customProgramCacheKey = src.customProgramCacheKey;
  c.onBeforeCompile = (sh, r) => { src.onBeforeCompile(sh, r); Object.assign(sh.uniforms, e.U); }; return c;
}
function kitAs(i, f) {   // the editor's state as this piece of the set for a moment (what paints, dents, dresses works on S and parts)
  const j = KIT.jobs[i], e = j && WORN.get(j.item); if (!e || !e.kit) return null;
  const keep = [S.piece, S.p, S.style, S.sides, S.idle, LOOK.R, helmetObj, parts, paintMembers, bodyGeo];
  S.piece = j.piece; S.p = j.params; S.style = j.style; S.sides = j.sides; parts = e.parts || []; bodyGeo = e.body || bodyGeo;   // (what lies under it: a dent stops at that)
  try { return f(j, e, KIT.items[i]); } finally { [S.piece, S.p, S.style, S.sides, S.idle, LOOK.R, helmetObj, parts, paintMembers, bodyGeo] = keep; }
}
function kitSkin(i) {   // what a piece is covered with, put on its preview and into its job by its parameters
  return kitAs(i, (j, e) => {
    if (isMade()) { delete S.p.made_look; helmetObj = e.root; madeLook(); helmetObj = null; const s = madeSpecs(); if (s) S.p.made_look = s; return; }
    applyLook(S.p, e.R);
    for (const o of e.meshes) {
      const s = LOOK.specs[ROLE_MAT[o.userData.role]], g = o.geometry; o.material = kitMat(mats[o.userData.role], e);
      if (s && s.tex) {   // laid by the position, as meshesOf does
        const U = g.attributes.uv, P = g.attributes.position, N = g.attributes.normal; g.userData.uv0 ||= Float32Array.from(U.array);
        for (let k = 0; k < U.count; k++) { const ax = Math.abs(N.getX(k)), ay = Math.abs(N.getY(k)), az = Math.abs(N.getZ(k)), [a, b] = ax >= ay && ax >= az ? [P.getZ(k), P.getY(k)] : ay >= az ? [P.getX(k), P.getZ(k)] : [P.getX(k), P.getY(k)]; U.setXY(k, a / LOOK.U, b / LOOK.U); }
        U.needsUpdate = true;
      } else if (g.userData.uv0) { g.attributes.uv.array.set(g.userData.uv0); g.attributes.uv.needsUpdate = true; }
    }
    j.mesh.mats = LOOK.specs; j.mesh.pattern_unit = LOOK.U;
  });
}
function kitMarks(i, dents) {   // the paint, the emblems, the damage of a piece on its preview and in its job; dents: its surface too
  return kitAs(i, (j, e) => {
    if (!e.parts || !j.mesh) return;
    if (dents) {
      for (const { acc, v0 } of e.parts) if (v0) { for (let k = 0; k < v0.length; k++) acc.v[k] = v0[k]; applyPinches(acc.v, S.p.pinches, null, () => acc.f.filter((f, k) => SMOOTHED.has(acc.role[k]))); }
      for (const m of e.meshes) {
        const g = m.geometry, P = g.attributes.position, src = m.userData.src, v = e.parts[m.userData.part].acc.v;
        for (let k = 0; k < src.length; k++) P.setXYZ(k, v[3 * src[k]], v[3 * src[k] + 1], v[3 * src[k] + 2]);
        P.needsUpdate = true; g.computeVertexNormals(); evenSeams(g); g.attributes.normal.needsUpdate = true; m.boundingSphere = null;
      }
      const all = new Float32Array(e.parts.reduce((s, x) => s + x.acc.v.length, 0)); let at = 0;
      for (const { acc } of e.parts) { all.set(acc.v, at); at += acc.v.length; }
      j.mesh.v = b64(all);
    }
    fillMembers(); for (const m of e.meshes) paintMesh(m);
    const P = S.p.paints || [], pics = P.filter((L) => L.t === 'decal');
    if (pics.length && !e.atlas) { e.atlas = document.createElement('canvas'); e.atlas.width = e.atlas.height = 1024; e.tex = new THREE.CanvasTexture(e.atlas); e.tex.colorSpace = THREE.SRGBColorSpace; e.U.uDecalAtlas.value = e.tex; }
    if (e.atlas) decalInto(e.U, e.atlas, e.tex, pics);
    damageInto(e.U, P.filter((L) => L.t === 'damage'));
    j.mesh.paint = paintPayload();
  });
}
const kitDecals = () => KIT.jobs.forEach((j, i) => { const e = j && WORN.get(j.item); if (e && e.kit && e.atlas) kitAs(i, () => decalInto(e.U, e.atlas, e.tex, (S.p.paints || []).filter((L) => L.t === 'decal'))); });   // (a picture came in)

// ------------------------------------------------------------------ what changed; steps back
// (nothing in it is the same as not there: a library material laid and taken off, marks wiped)
const kitBare = (v) => v == null || (typeof v === 'object' && !Object.keys(v).length);
const kitSig = (p) => sorted(Object.fromEntries(Object.entries({ ...p, made_look: undefined, lib_for: kitBare(p.libmat) ? undefined : p.lib_for }).filter(([, v]) => !kitBare(v))));
const kitChanged = () => KIT.jobs.map((j, i) => (j && kitSig(j.params) !== j.was ? i : -1)).filter((i) => i >= 0);
const kitPick = (p) => Object.fromEntries(KIT_LOOK.map((k) => [k, p[k]]));
const kitSnap = () => ({ look: KIT.look, ui: KIT.ui, items: KIT.items.map((x) => ({ p: x.p && { ...x.p }, own: x.own, mine: x.mine && { ...x.mine } })), params: KIT.jobs.map((j) => j && { ...j.params }) });
function kitNote(kind) {   // before a change: a slider pulled is one step
  const h = KIT.hist, now = performance.now();
  if (!(h.kind === kind && now - h.at < 900)) { h.undo.push(kitSnap()); if (h.undo.length > 40) h.undo.shift(); }
  h.redo.length = 0; h.kind = kind; h.at = now; histSync();
}
async function kitStep(back) {
  const h = KIT.hist, from = back ? h.undo : h.redo, to = back ? h.redo : h.undo; if (KIT.busy || busy || BAKE.left.length || !from.length) return;
  to.push(kitSnap()); const s = from.pop(); h.kind = '';
  KIT.look = s.look; KIT.ui = s.ui;
  const turn = KIT.jobs.map((j, i) => (j && s.params[i] && kitSig(j.params) !== kitSig(s.params[i]) ? i : -1)).filter((i) => i >= 0);
  for (const i of turn) { Object.assign(KIT.items[i], s.items[i]); KIT.jobs[i].params = { ...s.params[i] }; if (!KIT.items[i].p) { KIT.items[i].p = { ...s.params[i] }; KIT.items[i].own = true; } }
  await kitLive(turn);
  for (const i of turn) { kitSkin(i); kitMarks(i, true); }
  applyLook(S.p, LOOK.R); histSync();
  kitSay({ type: 'undone', look: KIT.look, ...kitAll() });
}
// a piece shown as it was made (its GLB) is built here before anything is changed on it
async function kitLive(list) {
  const l = (list || KIT.jobs.map((_, i) => i)).filter((i) => { const j = KIT.jobs[i]; return j && !(WORN.get(j.item) || {}).kit; });
  if (l.length) { const b = await kitBuild(KIT.items, KIT.look, l); if (b.errs.length) throw new Error(b.errs.map((e) => `${LABEL[e.piece] || e.piece}: ${e.log}`).join('\n')); }
  return l;
}
const kitOwn = (i) => { const x = KIT.items[i], j = KIT.jobs[i]; x.p = { ...j.params }; delete x.p.made_look; x.own = true; x.style = j.style; x.sides = [...j.sides]; };   // (built again: exactly as it stands)

// ------------------------------------------------------------------ the pieces made before, opened
const UNDER0 = new Map(DATA.saved.map((x) => [x.item, x.under || []]));   // what each was made over
async function kitSaved(names) {
  if (busy || REBUILDING || KIT.busy || BAKE.left.length) throw new Error('{{js:ag.kit_busy}}');
  const list = names.map((k) => DATA.saved.find((x) => x.item === k)).filter((x) => x && PIECES[x.piece] && DATA.worn.some((w) => w.item === x.item));
  if (!list.length) throw new Error('{{js:ag.kit_none}}');
  if (resultRoot) setShow(false);
  if (KIT.was) kitClose();
  KIT.busy = true; KIT.stop = false;
  try {
    const params = list.map((x) => { const p = { ...DEFAULTS, ...PIECES[x.piece].defaults, ...x.params }; delete p.made_look; return p; });
    KIT.items = list.map((x, i) => ({ piece: x.piece, style: x.style, sides: x.sides && x.sides.length ? [...x.sides] : ['L', 'R'], item: x.item, own: true, p: { ...params[i] }, base: kitPick(params[i]) }));
    KIT.look = null; KIT.edit = -1; const has = (k) => (params.find((p) => p[k]) || {})[k]; KIT.ui = { wear: has('kit_wear'), emblem: has('kit_emblem') }; KIT.hist.undo.length = KIT.hist.redo.length = 0; KIT.saved = true;
    kitOpen();
    KIT.jobs = list.map((x, i) => ({ item: x.item, piece: x.piece, style: x.style || null, kitStyle: x.style, sides: [...KIT.items[i].sides], params: params[i], mesh: null, two: '', point: '', on: true, was: kitSig(params[i]) }));
    // with what they were made over (a shirt under the plate): it is measured on that again
    const under = [...new Set(list.flatMap((x) => UNDER0.get(x.item) || []))].filter((k) => !names.includes(k)).map((k) => DATA.worn.find((w) => w.item === k)).filter((w) => w && !HELD.includes(w.piece) && !list.some((x) => x.piece === w.piece));
    const all = [...under, ...list.map((x) => DATA.worn.find((y) => y.item === x.item))].filter((w) => !WORN.has(w.item)); let n = 0; kitSay({ type: 'open', done: 0, total: all.length });
    await Promise.all(all.map(async (w) => { await loadWorn(w); kitSay({ type: 'open', done: ++n, total: all.length }); }));
    for (const w of [...under, ...list]) { const e = WORN.get(w.item); e.on = e.root.visible = true; }
    bodyFor = null; restPose(); hideBody(); applyPose();   // (what is measured on: built with the first piece that is changed)
  } finally { KIT.busy = false; }
  S.idle = true; histSync();
  const pics = kitThumbs(); kitFocus(-1);
  const out = kitAll(); for (const x of out.items) x.thumb = pics[x.i];
  return out;
}
// (a piece Blender's generator makes whole takes no brush: its material and the drawn texture only)
const kitCan = (i) => { const j = KIT.jobs[i]; return !!j && !(MADE.includes(j.piece) && !knightOn(j.params)); };

// ------------------------------------------------------------------ marks of use
// o: {scratch, dent, soot, rust, blood, mud: on or not, amount 0..1, seed}; all off: the marks laid so before are taken away
const KIT_WEAR = ['scratch', 'dent', 'soot', 'rust', 'blood', 'mud'];
const noAuto = (l) => (l || []).filter((q) => !q.auto);
function wearOn(o, n) {   // the piece in S and parts: its pinches and paints with these marks
  const got = KIT_WEAR.some((k) => o[k]) ? battleWear((o.seed || 1) + 7919 * n, o, o.amount ?? .5) : null, old = noAuto(S.p.paints);
  // (the emblems over the stains, as the preview has them)
  return { pinches: [...noAuto(S.p.pinches), ...(got ? got.dents : [])], paints: [...old.filter((L) => !L.emb), ...(got ? got.paints : []), ...old.filter((L) => L.emb)], kit_wear: got ? o : undefined };
}
async function kitWear(o) {
  if (KIT.edit >= 0) { restPose(); try { Object.assign(S.p, wearOn(o, KIT.edit)); } finally { applyPose(); } changed('pinch'); return kitOneNow(); }
  if (!KIT.was) return null;
  const list = KIT.jobs.map((j, i) => i).filter((i) => KIT.jobs[i] && KIT.jobs[i].on && kitCan(i));
  await kitLive(list); kitNote('wear'); KIT.ui = { ...KIT.ui, wear: o };
  restPose();   // (where the ground is: the mud goes by it)
  try {
    for (const i of list) {
      const before = KIT.jobs[i].params.pinches, q = kitAs(i, () => wearOn(o, i)); if (!q) continue;
      Object.assign(KIT.jobs[i].params, q); kitOwn(i); kitMarks(i, sorted(before || []) !== sorted(q.pinches));
    }
  } finally { applyPose(); }
  return kitAll();
}

// ------------------------------------------------------------------ emblems put by themselves
// place: the kinds it goes on (the outermost of them that is on), its half height as a share of the character's
const KIT_EMB = { chest: [['tabard', 'cuirass', 'hauberk', 'vest', 'tunic', 'undercloth'], .056], back: [['cloak', 'tabard', 'cuirass', 'hauberk', 'vest', 'tunic'], .075], shoulders: [['pauldron'], .034],
  head: [['helmet', 'coif', 'hood'], .024], arms: [['bracer'], .024], legs: [['greave', 'cuisse'], .036], shield: [['shield'], .1] };
const kitPlaceOf = (place) => { const [on] = KIT_EMB[place]; for (const k of on) { const i = KIT.jobs.findIndex((j, n) => j && j.on && j.piece === k && kitCan(n)); if (i >= 0) return i; } return -1; };
const kitPlaces = () => Object.keys(KIT_EMB).filter((k) => kitPlaceOf(k) >= 0);
function kitHit(meshes, at, d, r) {   // the piece's surface seen from d over the point at: {p, n}, n the mean way out over the picture
  const rc = new THREE.Raycaster(at.clone().addScaledVector(d, HEIGHT), d.clone().negate(), 0, 1.3 * HEIGHT), m = new THREE.Mesh(undefined, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide })); let best = null;
  for (const o of meshes) { m.geometry = o.geometry; const h = rc.intersectObject(m, false)[0]; if (h && (!best || h.distance < best.distance)) best = h; }
  m.material.dispose(); if (!best) return null;
  const p = best.point.clone(), n = new V3(), q = new V3(), w = new V3();
  for (const o of meshes) { const P = o.geometry.attributes.position, N = o.geometry.attributes.normal; for (let i = 0; i < P.count; i++) { if (q.fromBufferAttribute(P, i).distanceToSquared(p) > r * r) continue; w.fromBufferAttribute(N, i); if (w.dot(d) > .1) n.add(w); } }
  return { p, n: n.lengthSq() > 1e-9 ? n.normalize() : d.clone() };
}
function kitAim(place, meshes, sides, kind, pts) {   // where to look for its place: [{at, d (the way out), up}]
  const J = (k) => joint(k), hips = J('hips') || new V3(), out = [], side = (s) => Math.sign((J('arm_' + s) || new V3(s === 'L' ? 1 : -1, 0, 0)).x - hips.x) || 1;
  const S2 = sides.length ? sides : ['L', 'R'];
  if (place === 'chest' || place === 'back') { const b = J('neck') || J('head'); if (b) out.push({ at: hips.clone().lerp(b, place === 'chest' ? .7 : .68), d: new V3(0, 0, place === 'chest' ? 1 : -1), up: UP }); }
  else if (place === 'head') {
    const box = new THREE.Box3(); for (const m of meshes) { m.geometry.computeBoundingBox(); box.union(m.geometry.boundingBox); }
    const c = box.getCenter(new V3()), h = J('head'); if (h) { c.x = h.x; box.min.y = Math.max(box.min.y, h.y - .02 * HEIGHT); }
    out.push({ at: new V3(c.x, box.min.y + .68 * (box.max.y - box.min.y), c.z), d: new V3(0, .3, 1).normalize(), up: UP });
  } else if (place === 'shoulders') { for (const s of S2) { const a = J('arm_' + s); if (a) out.push({ at: a, d: new V3(.75 * side(s), .55, .3).normalize(), up: UP }); } }
  else if (place === 'arms') { for (const s of S2) { const a = J('forearm_' + s), b = J('hand_' + s); if (a && b) { const u = a.clone().sub(b).normalize(), d = new V3(0, 1, .45); out.push({ at: a.lerp(b, .5), d: d.addScaledVector(u, -d.dot(u)).normalize(), up: u }); } } }
  else if (place === 'legs') { for (const s of S2) { const [k, l] = kind === 'greave' ? ['leg_', 'foot_'] : ['upleg_', 'leg_'], a = J(k + s), b = J(l + s); if (a && b) out.push({ at: a.lerp(b, .5), d: new V3(.35 * side(s), 0, 1).normalize(), up: UP }); } }
  else for (const x of pts) if (x.node && x.node.face) { const f = x.node.face; out.push({ at: f.p.clone(), d: f.n.clone(), up: f.up.clone(), r: .55 * Math.min(f.hh, f.hw) }); }
  return out;
}
// on the chest or the back a hood's cape, a gorget, a belt may lie over it: lower, to where the whole picture is seen
function kitClear(a, meshes, r) {
  const mine = new Set(meshes), all = [...meshes, ...[...WORN.values()].filter((e) => e.on && !e.meshes.some((m) => mine.has(m))).flatMap((e) => e.meshes)], side = new V3().crossVectors(a.up, a.d).normalize();
  const m = new THREE.Mesh(undefined, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide })), rc = new THREE.Raycaster(); rc.far = 1.3 * HEIGHT;
  const seen = (p) => { rc.set(p.clone().addScaledVector(a.d, HEIGHT), a.d.clone().negate()); let best = 1e9, own = false; for (const o of all) { m.geometry = o.geometry; const h = rc.intersectObject(m, false)[0]; if (h && h.distance < best) { best = h.distance; own = mine.has(o); } } return own; };
  let at = a.at;
  for (let k = 0; k < 9; k++) { const p = a.at.clone().addScaledVector(a.up, -.014 * k * HEIGHT); if ([[0, .95], [0, -.95], [.7, .6], [-.7, .6]].every(([x, y]) => seen(p.clone().addScaledVector(side, x * r).addScaledVector(a.up, y * r)))) { at = p; break; } }
  m.material.dispose(); return { ...a, at };
}
function emblemOn(o, places) {   // the piece in S and parts: its paints with the emblem o on these places of it
  const r5 = (x) => Math.round(x * 1e5) / 1e5, old = (S.p.paints || []).filter((L) => !L.emb), d = o && decalOf(o.name), add = [];
  const meshes = KIT.edit >= 0 ? pieceGroup.children : (WORN.get(KIT.jobs.find((j) => j && j.params === S.p)?.item) || {}).meshes || [];
  if (d) for (const place of places) for (const a0 of kitAim(place, meshes, S.sides, S.piece, parts)) {
    const r = (a0.r || KIT_EMB[place][1] * HEIGHT) * (o.size || 1), a = place === 'chest' || place === 'back' ? kitClear(a0, meshes, r) : a0, h = kitHit(meshes, a.at, a.d, r); if (!h) continue;
    const [R0, U0] = decalFrame(h.n.toArray(), 0), ang = Math.atan2(-a.up.dot(R0), a.up.dot(U0));
    add.push({ t: 'decal', emb: place, img: d.path, name: d.name, p: h.p.toArray().map(r5), n: h.n.toArray().map(r5), r: r5(r), ang: r5(ang), flip: false, a: o.a ?? 1, look: o.look || 'paint', ...((o.look || 'paint') === 'paint' ? { c: o.c || '#c9a227' } : {}) });
  }
  return { paints: [...old, ...add], kit_emblem: add.length ? o : undefined };
}
// o: {name, look, c, a, size, places: [...]} or null (all of them taken off)
async function kitEmblem(o) {
  if (KIT.edit >= 0) { restPose(); try { Object.assign(S.p, emblemOn(o, Object.keys(KIT_EMB).filter((k) => (o && o.places || []).includes(k) && KIT_EMB[k][0].includes(S.piece)))); } finally { applyPose(); } changed('paint'); return kitOneNow(); }
  if (!KIT.was) return null;
  const on = new Map(); for (const k of (o && o.places) || []) { const i = kitPlaceOf(k); if (i >= 0) on.set(i, [...(on.get(i) || []), k]); }
  const list = [...new Set([...on.keys(), ...KIT.jobs.map((j, i) => (j && (j.params.paints || []).some((L) => L.emb) ? i : -1)).filter((i) => i >= 0)])];
  await kitLive(list); kitNote('emblem'); KIT.ui = { ...KIT.ui, emblem: o };
  restPose();
  try { for (const i of list) { const q = kitAs(i, () => emblemOn(o, on.get(i) || [])); if (!q) continue; Object.assign(KIT.jobs[i].params, q); kitOwn(i); kitMarks(i, false); } } finally { applyPose(); }
  return kitAll();
}

// ------------------------------------------------------------------ one piece of them: its look, the brush
const brushNow = () => ({ on: PINCH.on && PINCH.tool === 'paint', fill: PAINT.fill, look: PAINT.look, c: PAINT.c, a: PAINT.a, dmg: PAINT.dmg, decal: PAINT.decal, num: PAINT.num, flip: PAINT.flip, r: PINCH.r, s: PINCH.s, ang: PINCH.ang });
function kitBrush(o) {   // {on, fill, look, c, a, dmg, decal, num, flip, r, s, ang}: the paint brush over the piece open
  for (const k of ['fill', 'look', 'c', 'a', 'dmg', 'decal', 'num', 'flip']) if (o[k] !== undefined) PAINT[k] = o[k];
  for (const k of ['r', 's', 'ang']) if (o[k] !== undefined) PINCH[k] = o[k];
  if (o.fill === 'brush' || o.fill === 'erase') { PINCH.sh = 'circle'; PINCH.asp = 1; }
  if (o.on !== undefined) { PINCH.on = !!o.on && KIT.edit >= 0 && !isMade(); PINCH.tool = 'paint'; hot([], null); }
  pinchSync(); ghostAgain(); return brushNow();
}
// marks, emblems: how many were put by hand; wear, emblem: what was asked to be laid by itself; places: where an emblem can go on it
const kitOneNow = () => { const P = noAuto(S.p.paints), dec = (L) => L.t === 'decal'; return { i: KIT.edit, look: kitPick(S.p), marks: P.filter((L) => !dec(L)).length + (S.p.pinches || []).filter((q) => q.dent && !q.auto).length, emblems: P.filter((L) => dec(L) && !L.emb).length,
  wear: S.p.kit_wear || null, emblem: S.p.kit_emblem || null, places: Object.keys(KIT_EMB).filter((k) => KIT_EMB[k][0].includes(S.piece)), drawn: Object.keys(S.p.uvtex || {}).length > 0, brush: !isMade(), changed: kitSig(S.p) !== (KIT.jobs[KIT.edit] || {}).was }; };
function kitOne(p) {   // the look of the piece open: {material, tint, ...}, a key null: as it was; null: all of it as it was
  if (KIT.edit < 0) return null;
  const base = KIT.items[KIT.edit].base || {};
  for (const [k, v] of Object.entries(p || base)) S.p[k] = v == null ? base[k] : v;
  if (!p || p.material || p.libmat) delete S.p.uvtex;   // (another metal: not under the texture drawn before)
  if (isMade() && p) { if (p.material) S.p.made_mat = p.material; if (p.libmat) S.p.lib_for = S.piece; }
  changed(!p || 'libmat' in p ? 'libmat' : 'look'); return kitOneNow();
}
function kitClean(what) {   // off the piece open: 'marks' (what the brush and the stamps left) or 'emblems' put by hand
  if (KIT.edit < 0) return null; const em = what === 'emblems';
  S.p.paints = (S.p.paints || []).filter((L) => L.auto || L.emb || L.proj || (L.t === 'decal') !== em); if (!em) S.p.pinches = (S.p.pinches || []).filter((q) => q.auto || !q.dent);
  changed('pinch'); return kitOneNow();
}
function kitFocus(i) {   // the camera on one piece (one of a pair), or on the whole character
  const j = KIT.jobs[i], e = j && WORN.get(j.item); if (!e || !e.meshes.length) { view(['front', 'side', 'back'].includes(curView) ? curView : 'front', null, true); return; }
  const hips = joint('hips') || new V3(), v = new V3(), pts = [], pair = kitPair(j);
  for (const o of e.meshes) { const n = o.geometry.attributes.position.count, st = Math.max(1, Math.floor(n / 1200)); o.updateMatrixWorld(true); for (let k = 0; k < n; k += st) pts.push(o.getVertexPosition(k, v).applyMatrix4(o.matrixWorld).clone()); }
  const one = pair ? pts.filter((q) => q.x > hips.x) : pts, box = new THREE.Box3().setFromPoints(one.length ? one : pts), c = box.getCenter(new V3());
  const eye = new V3(...(KIT_ARM.includes(j.piece) ? [.15, .8, 1] : KIT_EYE[j.piece] || [.3, .12, 1])).normalize(), dist = 1.25 * Math.max(box.getSize(v).length(), .12 * HEIGHT) / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
  controls.target.copy(c); camera.position.copy(c).addScaledVector(eye, dist); camera.near = dist / 100; camera.far = dist * 100; camera.updateProjectionMatrix(); controls.update();
}
async function kitPicture(name, png) {   // the user's own picture among the emblems
  const slug = 'my_' + (slugN(name.replace(/\.\w+$/, '')) || Date.now().toString(36)), js = await kitAsk('decal_save', { name: slug, png, dir: DATA.decals_dir }, '_decal_' + slug);
  DATA.decals = [...(DATA.decals || []).filter((d) => d.name !== js.decal.name), js.decal]; decalButtons(); DECAL_IMG.delete(js.decal.path); return kitPictures();
}
const kitPictures = () => (DATA.decals || []).filter((d) => !d.name.startsWith('digit_')).map((d) => ({ name: d.name, label: d.label, own: d.label === d.name, url: new URL(fileUrl(d.path), location.href).href }));
Object.assign(window.agKit, { open: kitSaved, live: async (l) => { await kitLive(l); return kitAll(); }, all: kitAll, wear: kitWear, emblem: kitEmblem, brush: kitBrush, one: kitOne, oneNow: () => (KIT.edit < 0 ? null : kitOneNow()), clean: kitClean, focus: kitFocus, pictures: kitPictures, addPicture: kitPicture });
