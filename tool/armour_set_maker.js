// A whole set of armour at once (2026-12-27, the user: «кнопка "сгенерировать комплект" чтобы можно было сразу все части
// для отдельного персонажа сгенерировать»): its pieces built one after another on the character (inside out, as «Rebuild
// by layers» does), shown together with the skin under them hidden, then queued to Blender in one go.
// Part of armour_gen_editor.html's module (armour_gen_ui.editor_page puts it in). The set's screen is the web shell's
// (EquipSet.tsx): it calls window.agKit through the adapter (tool/web/adapters/armour_editor.js) and hears window.agKitSay.
// saved: the pieces of it are ones made before, opened to be changed (armour_texture.js); take: the piece being made here is taken as it stands
const KIT = { items: [], look: null, jobs: [], was: null, busy: false, now: false, stop: false, edit: -1, made: new Map(), fresh: new Map(), baked: new Set(), saved: false, take: false, ui: {}, hist: { undo: [], redo: [], kind: '', at: 0 } };
const kitStyle = (set, piece) => (set !== 'knight' ? set : ({ undercloth: 'cloth_arming', helmet: 'knight_helm', elbow: 'elbow_knight', poleyn: 'poleyn_knight', footwear: 'foot_knight', glove: 'glove_knight' })[piece] || 'knight');
const kitSay = (o) => { try { window.agKitSay?.(o); } catch (e) { console.error(e); } };
// under a set stay the clothes and the hair that are ticked in «Worn» and that the set has none of its own of
const KIT_UNDER = ['undercloth', 'trousers', 'brayette', 'hair', 'beard', 'brows', 'lashes'];
const kitUnder = (item, piece) => KIT_UNDER.includes(piece) && !((DATA.saved.find((x) => x.item === item) || {}).params || {}).harness;   // (another set's own leggings or suit go with it)
function kitSet(x) {   // the editor's state for a piece of the set: the style's own measures, the set's look over them, what was changed by hand
  S.piece = x.piece; S.idle = false; S.sides = x.sides ? [...x.sides] : ['L', 'R']; S.style = ''; S.name = ''; S.nameTouched = false;
  S.p = { ...DEFAULTS, ...PIECES[x.piece].defaults };
  if (x.p) { Object.assign(S.p, x.p); S.style = x.style; } else applyStyle(x.style);
  x.base ||= kitPick(S.p);
  if (!x.own) { kitDress(KIT.look); Object.assign(S.p, x.mine); }
}
// the set's look over a piece's parameters: {material, detail, trim, tint, cloth, wear, hammer, glow, libmat}
const KIT_LOOK = ['material', 'detail', 'trim', 'tint', 'cloth', 'wear', 'hammer', 'glow', 'libmat', 'made_mat', 'lib_for'];
function kitDress(look) {
  if (!look) return;
  for (const [k, v] of Object.entries(look)) if (KIT_LOOK.includes(k) && v != null && v !== '') S.p[k] = v;
  if (look.trim && !S.p.trim) S.p.trim = '';   // (a piece without a rim gets none)
  if (isMade()) { if (look.material) S.p.made_mat = look.material; if (look.libmat) S.p.lib_for = S.piece; }
}
function kitName(x) {   // the piece of this set made before: made again over it (KIT.keep: not touched, a new name)
  const base = `${S.piece}_${styleOf(S.piece, S.p, S.style)}`, e = DATA.saved.find((y) => y.item === base);
  if (x.item && !KIT.keep) return x.item;
  return e && !KIT.keep && e.piece === S.piece && slugN(styleOf(e.piece, e.params || {}, e.style)) === slugN(styleOf(S.piece, S.p, S.style)) && !(e.params || {}).kit_own ? base : autoName();
}
function kitOpen() {   // the pieces worn put aside: only the set (and the clothes under it) on the character
  if (KIT.was) return;
  KIT.was = new Map([...WORN].map(([k, e]) => [k, { e, on: e.on }]));
  if (BACK_ON) { const q = KIT.was.get(BACK_ON); if (q) q.on = true; BACK_ON = null; }   // (off only while it was edited: on again after the set, not over it)
  const kinds = new Set(KIT.items.map((x) => x.piece));
  for (const [k, e] of [...WORN]) if (!e.on || !kitUnder(k, e.piece) || kinds.has(e.piece)) { e.on = false; if (e.root) e.root.visible = false; WORN.delete(k); }
}
function kitDrop(item, any) { const e = WORN.get(item); if (e && (e.kit || any)) { e.root.removeFromParent(); for (const m of e.meshes) m.geometry.dispose(); if (e.tex) e.tex.dispose(); WORN.delete(item); } }
function kitWipe() { for (const m of [...pieceGroup.children]) { pieceGroup.remove(m); m.geometry.dispose(); } parts = []; lastBuild = null; previewMask = null; }   // the piece taken alone: its working copy goes
function kitClose() {   // the set off, the worn ones as they were
  if (!KIT.was) return;
  if (KIT.edit >= 0) { if (PINCH.on) { PINCH.on = false; hot([], null); pinchSync(); } pending = false; kitWipe(); }
  for (const [k, e] of [...WORN]) if (e.kit) kitDrop(k);
  const now = new Map(WORN);
  WORN.clear(); for (const [k, { e, on }] of KIT.was) if (!now.has(k)) { e.on = on; if (e.root) e.root.visible = on; WORN.set(k, e); }
  // (a set made here stays on; pieces opened to be changed are worn as they were before, in their new look)
  for (const [k, e] of now) { if (!KIT.baked.has(k)) { e.on = !!(KIT.was.get(k) || {}).on; if (e.root) e.root.visible = e.on; } WORN.set(k, e); }
  KIT.was = null; KIT.baked.clear(); KIT.jobs = []; KIT.items = []; KIT.edit = -1; KIT.saved = false; KIT.hist.undo.length = KIT.hist.redo.length = 0;
  S.idle = true; restPose(); buildBody(); hideBody(); applyPose(); changed('worn');
}
async function kitPiece(x) {   // one piece built and put on: {job, entry} (its preview from Blender's generator: a closed helmet)
  kitSet(x);
  const made = isMade(), layer = kindLayer() ?? LAYER[S.piece] ?? 0, e = { on: true, piece: x.piece, layer: layer === LAYER[x.piece] ? null : layer, kit: true, U: kitU() }; let meshes = [], root = null, mask = null, mesh = null, sides = S.sides, R = 0;
  if (made) {
    const key = JSON.stringify([x.piece, S.p[x.piece], S.p.head_gap, S.sides]), h = KIT.made.get(key) || await madePreview(x.piece, x.piece === 'helmet' ? [] : S.sides);
    if (!h) throw new Error($('status').textContent);
    KIT.made.set(key, h); helmetObj = h.root; madeLook(); madePlace(h.root, x.piece); helmetObj = null;
    root = h.root; root.traverse((o) => { if (o.isSkinnedMesh) meshes.push(o); }); mask = h.mask;
  } else {
    if (!KIT.take) { buildBody(); rebuildNow(); }
    if (!parts.length || !lastBuild) throw new Error($('warn').textContent || '{{js:ag.layers_stopped}}'.replace('{0}', LABEL[x.piece] || x.piece));
    sides = lastBuild.sides.filter((q) => q !== 'C'); mesh = payload(); R = LOOK.R; mask = previewMask; root = new THREE.Group();
    for (const o of [...pieceGroup.children]) if (o.isMesh) { o.material = kitMat(o.material, e); root.add(o); meshes.push(o); }
    e.parts = parts; e.body = bodyGeo; parts = []; lastBuild = null; previewMask = null;
  }
  const item = kitName(x);
  const job = { item, piece: x.piece, style: S.style || null, sides, params: { ...S.p, ...(made && madeSpecs() ? { made_look: madeSpecs() } : {}) }, mesh, two: '', point: '', live: true };
  scene.add(root); root.visible = true;
  WORN.set(item, Object.assign(e, { root, meshes, mask, R, harness: S.p.harness || '' }));
  return { job, layer };
}
// the set built: items [{piece, style, p, sides, own}], look: {material, detail, trim, tint, ...} over every piece (null:
// each piece's own); only: these of them again, the rest as they stand
async function kitBuild(items, look, only) {
  if (busy || REBUILDING || KIT.busy || BAKE.left.length) throw new Error('{{js:ag.kit_busy}}');
  if (resultRoot) setShow(false);
  // (from the shell come bare {piece, style}: a piece changed by hand here stays as it was made)
  if (only) items = items.map((x, i) => { const o = KIT.items[i]; return o && o.piece === x.piece && o.style === x.style ? o : { ...x }; });
  if (!only) { KIT.saved = false; KIT.ui = {}; KIT.hist.undo.length = KIT.hist.redo.length = 0; for (const j of KIT.jobs) { const e = j && WORN.get(j.item); if (e && !e.kit) { e.on = false; if (e.root) e.root.visible = false; } } }   // (a set made and shown as it came out: off, another is put on)
  KIT.items = items; KIT.look = look; KIT.busy = true; KIT.stop = false; KIT.edit = -1;
  const errs = [], away = [], t0 = performance.now(), was = HIST.restoring; HIST.restoring = true;
  if (!KIT.was) { kitOpen(); only = null; }
  try {
    if (!only) { for (const [k, e] of [...WORN]) if (e.kit) kitDrop(k); KIT.jobs = []; hideBody(); }   // (the skin back out from under them: a new set is measured on it)
    // inside out: each lies over those under it
    const todo = items.map((x, i) => ({ x, i })).filter(({ i }) => !only || only.includes(i)).map((q) => { kitSet(q.x); return { ...q, L: kindLayer() ?? 0 }; }).sort((a, b) => a.L - b.L);
    // (the old ones of those are not measured on nor kept under: each is to lie on the new ones, as when the set was put on)
    for (const { i } of todo) { const e = KIT.jobs[i] && WORN.get(KIT.jobs[i].item); if (e && e.on) { e.on = false; away.push(e); } }
    for (const [n, { x, i }] of todo.entries()) {
      if (KIT.stop) break;
      kitSay({ type: 'build', done: n, total: todo.length, piece: x.piece });
      await new Promise((r) => setTimeout(r, 0));
      const old = KIT.jobs[i], same = old && old.piece === x.piece && old.kitStyle === x.style; if (old) { kitDrop(old.item, true); if (same) x.item = old.item; hideBody(); }
      try {
        KIT.now = true; const q = await kitPiece(x), on = same ? old.on !== false : true; KIT.jobs[i] = q.job; q.job.kitStyle = x.style; q.job.on = on; if (same) q.job.was = old.was; x.item = q.job.item;
        const e = WORN.get(q.job.item); e.on = e.root.visible = on; if ((q.job.params.paints || []).length) kitMarks(i, false);
      } catch (er) { console.error(er); KIT.jobs[i] = null; errs.push({ piece: x.piece, log: er.message }); } finally { KIT.now = false; }
    }
  } finally {
    S.idle = true; KIT.busy = false; HIST.restoring = was;
    for (const e of away) if ([...WORN.values()].includes(e)) e.on = true;   // (stopped before it came to them)
    for (const m of [...pieceGroup.children]) { pieceGroup.remove(m); m.geometry.dispose(); }
    parts = []; lastBuild = null; previewMask = null;
    restPose(); buildBody(); hideBody(); applyPose();
  }
  histSync();
  const out = { ok: !errs.length, errs, ms: Math.round(performance.now() - t0), ...kitAll() };
  const pics = kitThumbs(only || null); for (const x of out.items) if (pics[x.i]) x.thumb = pics[x.i];
  kitSay({ type: 'built', ...out });
  return out;
}
// how the set stands now, for the shell: every piece with its materials; which are not as they were made (changed); what
// marks and emblem were asked for (ui)
const kitItem = (i) => { const j = KIT.jobs[i], p = j && j.params; return j ? { i, item: j.item, piece: j.piece, again: DATA.saved.some((y) => y.item === j.item), of: kitOf(i), on: j.on, look: kitPick(p), drawn: Object.keys(p.uvtex || {}).length > 0, brush: kitCan(i) } : { i, piece: (KIT.items[i] || {}).piece, failed: true }; };
const kitAll = () => ({ items: KIT.items.map((_, i) => kitItem(i)), changed: kitChanged(), ui: KIT.ui, places: kitPlaces() });
// what a piece is of, the most of it first: [{slot, label, color}] (the metal, leather, rings, cloth it shows)
const KIT_SLOT = ['plate', 'strap', 'detail', 'mail', 'quilt', 'trim', 'wood', 'glow'];
function kitOf(i) {
  const j = KIT.jobs[i], e = j && WORN.get(j.item); if (!e) return [];
  const A = {}, a = new V3(), b = new V3(), c = new V3(), p = j.params;
  for (const o of e.meshes) {
    const P = o.geometry.attributes.position, ix = o.geometry.index, sl = o.userData.role ? KIT_SLOT[ROLE_MAT[o.userData.role]] : madeSlot((o.userData.ownMat || o.material).name); if (!ix) continue;
    const st = 3 * Math.max(1, Math.floor(ix.count / 6000)); let s = 0;
    for (let t = 0; t + 2 < ix.count; t += st) { a.fromBufferAttribute(P, ix.getX(t)); b.fromBufferAttribute(P, ix.getX(t + 1)).sub(a); c.fromBufferAttribute(P, ix.getX(t + 2)).sub(a); s += b.cross(c).length(); }
    A[sl] = (A[sl] || 0) + s * st;
  }
  const all = Object.values(A).reduce((x, y) => x + y, 0) || 1, specs = j.mesh ? j.mesh.mats : null, seen = new Set();
  const lab = (sl) => (((p.libmat || {})[sl] || {}).name) || ({ plate: DATA.mat_labels[p.made_mat || p.material], strap: DATA.mat_labels.leather, mail: DATA.lib_slots.mail, quilt: DATA.mat_labels.cloth, trim: DATA.mat_labels[p.trim] || DATA.mat_labels.leather, wood: DATA.mat_labels.wood })[sl];
  return Object.entries(A).filter(([sl, s]) => s > .07 * all && !['detail', 'glow'].includes(sl) && lab(sl)).sort((x, y) => y[1] - x[1]).map(([sl]) => {
    const s = specs && specs[KIT_SLOT.indexOf(sl)], col = s ? s.col : PRESETS[p.made_mat || 'steel'][0]; return { slot: sl, label: lab(sl), color: '#' + new THREE.Color(...col).getHexString() };
  }).filter((x) => !seen.has(x.label) && seen.add(x.label)).slice(0, 3);
}
// a small picture of each piece alone (one side of a pair), as it is on the character now
const KIT_EYE = { helmet: [.5, .12, 1], coif: [.45, .1, 1], hood: [.45, .1, 1], belt: [.25, .3, 1], tassets: [.35, .1, 1], footwear: [.85, .4, .75], pauldron: [.55, .3, 1], greave: [.5, .1, 1], cuisse: [.5, .1, 1], poleyn: [.5, .1, 1], cloak: [.4, .1, -1], sheath: [.5, .1, -.8] };
const KIT_ARM = ['bracer', 'glove', 'rerebrace', 'elbow'], KIT_WHOLE = ['cuirass', 'hauberk', 'tassets', 'trousers', 'belt', 'undercloth', 'tunic', 'vest'];
const kitPair = (j) => j.sides.length === 2 && !KIT_WHOLE.includes(j.piece);   // (one of each side)
// a held thing lies any way in the hand: seen across its thinnest side, a long one from corner to corner of the picture, its far end up
function kitHeld(piece, pts) {
  const mid = pts.reduce((s, q) => s.add(q), new V3()).divideScalar(pts.length), hands = ['hand_L', 'hand_R'].map((n) => joint(n)).filter(Boolean).sort((a, b) => a.distanceTo(mid) - b.distanceTo(mid));
  const from = piece === 'weapon' && hands[0] ? hands[0].clone() : mid, last = (o) => pts.reduce((b, q) => (q.distanceTo(o) > b.distanceTo(o) ? q : b), pts[0]), far = last(from);
  const a = far.clone().sub(last(far)).normalize();   // (from end to end: the wrist lies beside the grip)
  if (piece === 'sheath' && a.y < 0) a.negate();
  const u = new V3(Math.abs(a.y) < .9 ? 0 : 1, Math.abs(a.y) < .9 ? 1 : 0, 0).cross(a).normalize(), w = a.clone().cross(u), R = .2 * far.distanceTo(from), ends = pts.filter((q) => q.distanceTo(from) > R); let best = 1e9, eye = u;   // (without the grip: a bow's is as thick as the bow is deep)
  for (let k = 0; k < 36; k++) { const d = u.clone().multiplyScalar(Math.cos(k * Math.PI / 36)).addScaledVector(w, Math.sin(k * Math.PI / 36)); let lo = 1e9, hi = -1e9; for (const q of ends) { const s = q.dot(d); lo = Math.min(lo, s); hi = Math.max(hi, s); } if (hi - lo < best) { best = hi - lo; eye = d; } }
  if (hands[0] && piece === 'shield' ? eye.dot(mid.clone().sub(hands[0])) < 0 : eye.z < 0) eye.negate();   // (a shield by its face, not by its straps)
  if (piece === 'shield') return { eye: eye.addScaledVector(a, .15).normalize(), up: a.negate() };
  return { up: a.clone().add(eye.clone().cross(a)).normalize(), eye: eye.addScaledVector(eye.clone().cross(a), .25).normalize() };
}
function kitThumbs(list, size = 168) {
  const out = {}, idx = list || KIT.jobs.map((_, i) => i), was = renderer.getSize(new THREE.Vector2()), pr = renderer.getPixelRatio(), hid = [], cam = new THREE.PerspectiveCamera(22, 1, .01, 100);
  restPose(); for (const o of scene.children) if (o.visible && !o.isLight) { o.visible = false; hid.push(o); }
  renderer.setPixelRatio(1); renderer.setSize(size, size, false);
  try {
    for (const i of idx) {
      const j = KIT.jobs[i], e = j && WORN.get(j.item); if (!e || !e.meshes.length) continue;
      const box = new THREE.Box3(), v = new V3(), off = [], vis = e.root.visible;
      e.root.visible = true; e.root.updateMatrixWorld(true);
      for (const o of e.meshes) if ((o.userData.part || 0) > 0 && j.sides.length === 2) { o.visible = false; off.push(o); }
      // up along the arm from the hand, seen from its back; anything else upright
      const dir = KIT_ARM.includes(j.piece) && joint('arm_L') && joint('hand_L') ? joint('arm_L').clone().sub(joint('hand_L')).normalize() : null;
      const see = j.piece === 'elbow' ? new V3(0, .55, -1) : new V3(0, 1, .45);   // (an elbow's cop is behind the arm)
      let eye = dir ? see.clone().addScaledVector(dir, -dir.dot(see)).normalize() : new V3(...(KIT_EYE[j.piece] || [.3, .1, 1])).normalize();
      let pts = []; for (const o of e.meshes) if (o.visible) { const P = o.geometry.attributes.position, st = Math.max(1, Math.floor(P.count / 1500)); for (let k = 0; k < P.count; k += st) pts.push(o.getVertexPosition(k, v).applyMatrix4(o.matrixWorld).clone()); }
      if (dir || (kitPair(j) && !off.length && joint('arm_L'))) { const s = Math.sign(joint('arm_L').x), one = pts.filter((q) => q.x * s > 0); if (one.length) pts = one; }   // (a pair in one mesh, as Blender makes them: one of them fills the picture)
      for (const q of pts) box.expandByPoint(q); if (box.isEmpty()) { e.root.visible = vis; for (const o of off) o.visible = true; continue; }
      const held = ['weapon', 'sheath', 'shield'].includes(j.piece) ? kitHeld(j.piece, pts) : null; if (held) eye = held.eye;
      const mid = box.getCenter(new V3()); cam.up.copy(held ? held.up : dir || new V3(0, 1, 0)); cam.position.copy(mid).add(eye); cam.lookAt(mid); cam.updateMatrixWorld(true);
      let r = 0; for (const q of pts) { v.copy(q).applyMatrix4(cam.matrixWorldInverse); r = Math.max(r, Math.abs(v.x), Math.abs(v.y)); }
      const d = 1.12 * r / Math.tan(THREE.MathUtils.degToRad(11)) + .3 * r; cam.position.copy(mid).addScaledVector(eye, d); cam.near = d / 50; cam.far = d * 5; cam.updateProjectionMatrix();
      renderer.render(scene, cam);
      const cv = document.createElement('canvas'); cv.width = cv.height = size; cv.getContext('2d').drawImage(renderer.domElement, 0, 0); out[i] = cv.toDataURL('image/webp', .86);
      e.root.visible = vis; for (const o of off) o.visible = true;
    }
  } finally {
    for (const o of hid) o.visible = true; renderer.setPixelRatio(pr); renderer.setSize(was.x, was.y, false); applyPose(); renderer.render(scene, camera);
  }
  return out;
}
// the materials of the whole set changed: no piece built again, only what it is covered with
// (keys: what is new in it - on every piece, also where one was given its own; the rest of a piece's own stays)
async function kitLook(look, keys) {
  if (!KIT.was || KIT.busy || KIT.edit >= 0) return null;
  await kitLive(); kitNote('look:' + (keys || []).join()); KIT.look = look;
  KIT.jobs.forEach((j, i) => {
    const x = KIT.items[i]; if (!j) return;
    if (!keys) x.mine = null; else if (x.mine) for (const k of keys) { delete x.mine[k]; if (k === 'material') delete x.mine.made_mat; if (k === 'libmat') delete x.mine.lib_for; }
    if (keys && (keys.includes('material') || keys.includes('libmat'))) { delete j.params.uvtex; if (x.p) delete x.p.uvtex; }   // (another metal: not under the texture drawn before)
    kitAs(i, () => { Object.assign(S.p, x.base); kitDress(look); Object.assign(S.p, x.mine); if (x.p) Object.assign(x.p, kitPick(S.p)); });
    kitSkin(i);
  });
  applyLook(S.p, LOOK.R);
  return kitAll();
}
function kitShow(i, on) { const j = KIT.jobs[i], e = j && WORN.get(j.item); if (!e) return false; j.on = on; e.on = on; e.root.visible = on; hideBody(); return true; }
async function kitMake(keep, only) {   // what is on show (only: these of them) made in Blender, one after another, each put on as it comes
  if (busy || KIT.busy || KIT.edit >= 0 || BAKE.left.length) return { ok: false };
  const mine = () => KIT.jobs.map((j, i) => (j && j.on && (!only || only.includes(i)) ? i : -1)).filter((i) => i >= 0);
  await kitLive(mine().filter((i) => !KIT.jobs[i].live));   // (opened as it was made: built here first)
  const jobs = mine().map((i) => KIT.jobs[i]); if (!jobs.length) return { ok: false };
  if (keep) {   // the pieces of this set made before stay: these are given new names
    const taken = new Set([...DATA.saved.map((x) => x.item), ...DATA.worn.map((w) => w.item)]);
    for (const j of jobs) {
      if (!taken.has(j.item)) continue;
      const base = j.item.replace(/_\d+$/, ''); let n = 2; while (taken.has(`${base}_${n}`)) n++;
      const e = WORN.get(j.item), x = KIT.items.find((y) => y.item === j.item); WORN.delete(j.item); j.item = `${base}_${n}`; if (e) WORN.set(j.item, e); if (x) x.item = j.item; taken.add(j.item);
    }
  }
  const all = jobs.map((j) => j.item), set = KIT.jobs.filter((j) => j && j.on).map((j) => j.item), under = [...WORN].filter(([k, e]) => e.on && !set.includes(k) && layerOf(e)).map(([k]) => k);
  jobs.sort((a, b) => (LAYER[a.piece] || 0) - (LAYER[b.piece] || 0));
  BAKE.batch = Date.now(); BAKE.left = [...all]; BAKE.seen = 0; KIT.fresh.clear();
  const under1 = (j) => [...under, ...set.filter((k) => k !== j.item)];
  for (const j of jobs) KIT.fresh.set(j.item, { item: j.item, piece: j.piece, style: j.style, sides: j.sides.length ? j.sides : ['L', 'R'], params: j.params, under: under1(j), layer: (WORN.get(j.item) || {}).layer });
  layersSync(); kitSay({ type: 'make', done: 0, total: jobs.length, item: jobs[0].item });
  for (const j of jobs) {
    const { item, piece, style, sides, params, mesh, two, point } = j;
    const js = await send('bake', { batch: BAKE.batch, job: { item, piece, style, sides, params, mesh, two, point, under: under1(j), replace: DATA.saved.some((x) => x.item === item) } }, '{{js:ag.bake_sending}}'.replace('{0}', item), '_bakeq_' + item);
    if (!js || !js.ok) { BAKE.left = []; layersSync(); kitSay({ type: 'made', ok: false, log: (js && js.log) || $('status').textContent }); return { ok: false }; }
  }
  bakeWatch();
  return { ok: true, items: all };
}
function kitDone(d) {   // a piece of the set is made: in the lists as one made by «Generate» (bakeWatch goes on with it)
  const n = KIT.fresh.get(d.item); if (!n) return;
  KIT.fresh.delete(d.item); const { layer, ...e } = n, i = DATA.saved.findIndex((x) => x.item === d.item), w = DATA.worn.find((x) => x.item === d.item), v = Math.round(Date.now() / 1000);
  if (i >= 0) DATA.saved[i] = e; else DATA.saved.push(e);
  if (w) Object.assign(w, { v, piece: e.piece, glb: d.glb || w.glb, mask: d.mask }); else DATA.worn.push({ item: d.item, glb: d.glb, v, piece: e.piece, mask: d.mask });
  if (layer != null) DATA.worn.find((x) => x.item === d.item).layer = layer;
  const j = KIT.jobs.find((y) => y && y.item === d.item); if (j) j.was = kitSig(n.params);
  UNDER0.set(d.item, n.under);
  // what he wears is this set now: of what was on before it, its clothes and hair stay
  if (!KIT.was || KIT.saved) return;
  KIT.baked.add(d.item); for (const [k, q] of KIT.was) if (!kitUnder(k, q.e.piece)) q.on = false;
}
function kitEdit(i) {   // one piece of the set in the editor's own tabs, the others on the character round it
  const j = KIT.jobs[i]; if (!j || KIT.busy || KIT.edit >= 0) return false;
  KIT.edit = i; const e = WORN.get(j.item); if (e) { e.on = false; e.root.visible = false; }
  S.piece = j.piece; S.p = { ...j.params }; delete S.p.made_look; S.sides = j.sides.length ? [...j.sides] : ['L', 'R']; S.style = j.style; S.name = j.item; S.nameTouched = true; S.idle = false;
  buildBody(); hideBody(); histReset(); pending = true; changed('piece'); pending = false; rebuild(); listWorn(); return true;   // (built at once: a tool is taken to it next)
}
// the pieces made painted on their unwraps by an image model, one after another: the largest first, the others after it
// (as «Repaint the set» of the Materials tab does with a piece painted there). opts: {want, model ('codex' or OpenRouter's), items}
async function kitPaint(opts) {
  if (busy || KIT.busy || BAKE.left.length) throw new Error('{{js:ag.kit_busy}}');
  const first = ['cuirass', 'hauberk', 'tassets', 'helmet'], order = (w) => (first.includes(w.piece) ? first.indexOf(w.piece) : 9), log = [];
  const list = DATA.worn.filter((w) => opts.items.includes(w.item)).sort((a, b) => order(a) - order(b)), again = []; let sample = null, n = 0; KIT.stop = false; KIT.busy = true;
  try {
    for (const w of list) {
      if (KIT.stop) break;
      kitSay({ type: 'paint', done: n++, total: list.length, item: w.item });
      const I = await send('uv_info', { item: w.item, piece: w.piece }, '{{js:ag.uv_reading}}', '_uv_info');
      if (!I || !I.ok) { log.push({ item: w.item, ok: false, log: (I && I.log) || '' }); continue; }
      const slots = Object.keys(I.slots), sl = slots.includes('plate') ? 'plate' : slots.includes('strap') ? 'strap' : slots[0], x = DATA.saved.find((y) => y.item === w.item), P = (x && x.params) || {};
      const lab = (k) => (DATA.lib_slots[k] || k).replace(/\s*\(.*\)/, '');
      const prompt = '{{js:ag.uv_edit_text}}'.replace('{want}', opts.want || '{{js:ag.uv_want_default}}').replace('{mat}', DATA.mat_labels[P.made_mat || P.material] || '').replace('{piece}', LABEL[w.piece] || w.piece).replace('{part}', lab(sl)).replace(/\{size\}/g, I.size)
        + (sample ? '\n' + '{{js:ag.uv_set_ref}}' : '');
      const js = await send('ai_texture', { item: w.item, piece: w.piece, slot: sl, model: opts.model, prompt, ...(sample || {}) }, '{{js:ag.uv_set_progress}}'.replace('{0}', n).replace('{1}', list.length).replace('{2}', w.item).replace('{3}', lab(sl)), '_ai_texture');
      if (!js || !js.ok || !js.uvtex) { log.push({ item: w.item, ok: false, log: (js && js.log) || '' }); if (!sample) break; continue; }
      const all = { ...(P.uvtex || {}), ...js.uvtex }, q = await send('uv_apply', { item: w.item, piece: w.piece, uvtex: all }, '{{js:ag.uv_applying}}', '_uv_apply');
      if (!q || (!q.ok && !q.need_make)) { log.push({ item: w.item, ok: false, log: (q && q.log) || '' }); continue; }
      const at = KIT.jobs.findIndex((j) => j && j.item === w.item), j = KIT.jobs[at];
      if (j) { const same = kitSig(j.params) === j.was; j.params = { ...j.params, uvtex: all }; if (KIT.items[at].p) KIT.items[at].p.uvtex = all; if (same && q.ok) j.was = kitSig(j.params); }
      if (q.ok && x) x.params = { ...x.params, uvtex: all };
      sample ||= { ref: js.uvtex[sl].path, ref_mask: `${I.folder}/${sl}_mask.png` };
      if (!q.ok) { if (at >= 0) again.push(at); log.push({ item: w.item, ok: at >= 0, log: at >= 0 ? '' : q.log }); continue; }   // (scratches, an emblem on it: baked over the new colours)
      w.v = Math.round(Date.now() / 1000); const old = WORN.get(w.item); if (old && old.root) scene.remove(old.root); WORN.delete(w.item); await wearPiece(w, true);
      log.push({ item: w.item, ok: true, cost: (js.ai || {}).cost });
    }
  } finally { KIT.busy = false; listWorn(); }
  const out = { ok: log.length > 0 && log.every((y) => y.ok), items: log, again }; kitSay({ type: 'painted', ...out }); return out;
}
const kitAsk = async (action, extra, status) => { const js = await send(action, extra, '…', status); if (!js || !js.ok) throw new Error((js && js.log) || $('status').textContent); return js; };
async function kitBack() {   // back from it: the piece as it is now in the set
  const i = KIT.edit; if (i < 0) return null; const x = KIT.items[i], j = KIT.jobs[i], e = WORN.get(j.item);
  if (PINCH.on) { PINCH.on = false; hot([], null); pinchSync(); }
  if (rangeTimer || pending) { pending = false; rebuild(); }   // (a slider's last pull)
  if (e && kitSig(S.p) === kitSig(j.params) && S.sides.join() === j.sides.join()) {   // nothing changed on it: as it stood
    KIT.edit = -1; kitWipe(); S.idle = true; e.on = e.root.visible = j.on !== false;
    restPose(); buildBody(); hideBody(); applyPose(); histSync();
    return { ok: true, errs: [], ...kitAll() };
  }
  x.mine = { ...x.mine, ...Object.fromEntries(KIT_LOOK.filter((k) => sorted(S.p[k] ?? null) !== sorted(j.params[k] ?? null)).map((k) => [k, S.p[k]])) };
  kitNote('piece' + i);
  x.p = { ...S.p }; x.style = S.style || x.style; x.sides = [...S.sides]; x.own = true;
  KIT.take = !isMade() && parts.length > 0 && !!lastBuild;   // (it is built already)
  try { return await kitBuild(KIT.items, KIT.look, [i]); } finally { KIT.take = false; }
}
window.agKit = {
  sets: () => Object.entries(SETS).map(([k, s]) => ({ set: k, label: DATA.style_labels[k] || k, look: s.look || null, pieces: s.pieces.map((q) => ({ piece: q, style: kitStyle(k, q), label: LABEL[q] || q })) })),
  // every look a piece can have, for «swap» and «add» in the set (what is held in the hand and the hair are not of a set)
  styles: () => {
    const was = S.piece, out = {};
    for (const k of Object.keys(PIECES)) { if (HELD.includes(k) || ['hair', 'beard', 'brows', 'lashes'].includes(k)) continue; S.piece = k; const l = Object.keys(styleSet() || {}).filter((s) => DATA.style_labels[s]); if (l.length) out[k] = l.map((s) => ({ style: s, label: DATA.style_labels[s] })); }
    S.piece = was; return out;
  },
  build: kitBuild, make: kitMake, close: kitClose, edit: kitEdit, back: kitBack, look: kitLook, show: kitShow, paint: kitPaint, thumbs: kitThumbs,
  stop: () => { KIT.stop = true; if (BAKE.left.length) $('bakeStop').click(); },
  // what the shell picks from: the metals with their colours, the library, the image models; a texture drawn for the set
  metals: () => Object.keys(PRESETS).filter((k) => !['cloth', 'wood'].includes(k)).map((k) => ({ id: k, label: DATA.mat_labels[k] || k, color: '#' + new THREE.Color(...PRESETS[k][0]).getHexString(), metal: PRESETS[k][2] > 0 })),
  lib: (q, source) => kitAsk('matlib_search', { source, q, dir: DATA.materials_dir }, '_matlib_search').then((js) => js.found.map((x) => ({ ...x, thumb: source === 'custom' ? fileUrl(x.thumb) : x.thumb }))),
  libGet: (x) => kitAsk('matlib_get', { source: x.source, id: x.id, size_cm: x.size_cm, dir: DATA.materials_dir }, '_matlib_get').then((js) => js.material),
  texture: (o) => kitAsk('set_texture', { ...o, dir: DATA.materials_dir }, '_set_texture'),
  models: () => kitAsk('ai_models', {}, '_ai_models'), price: (model) => kitAsk('ai_price', { model }, '_ai_price').then((js) => js.price),
  state: () => ({ on: !!KIT.was, busy: KIT.busy, left: [...BAKE.left], jobs: KIT.jobs.map((j) => j && { item: j.item, piece: j.piece }) }),
};
