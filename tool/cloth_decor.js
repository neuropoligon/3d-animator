// ---- the finish of everyday clothes, from a villager's to a lord's: a woven or embroidered border along the edges and down
// the front (tool/cloth_art: cut out of drawings by make_art.py), a figured cloth, buttons, fur along the hem and the cuffs, a
// lining, patches and a ragged hem. Put into armour_gen_editor.html (armour_gen_ui.editor_page) after armour_sewn.js, whose
// cuts it is for; a cloak has it too. The pictures lie by the piece's own UVs (spec.tex.uv: blender_lookmat.py bakes them so)
const DECOR_OFF = { dc_level: '', dc_border: '', dc_cloth: '', dc_front: false, dc_buttons: false, dc_fur: false, dc_lining: false, dc_width: 34, dc_neck: 26, dc_furc: '#4a3524' };
const DECOR_SIZE = { pomegranate: 170, damask: 190, lozenges: 88, homespun: 130 };   // mm: a figured cloth's picture on the garment, how high
const decorArt = () => DATA.cloth_art || { borders: {}, cloths: {} };
const decorBorder = (p) => decorArt().borders[p.dc_border] || null, decorCloth = (p) => decorArt().cloths[p.dc_cloth] || null;
function decorOn(p, kind = S.piece) {   // is it a piece that can have a finish: cloth, sewn by armour_sewn.js (or a cloak)
  if (p.tn_fall === false || (p.material && p.material !== 'cloth')) return false;
  if (kind === 'tunic') return !!SEWN[String(p.tunic || 'tunic_shirt').replace(/^tunic_/, '')];
  if (kind === 'trousers') return !!(p.tr_cut && TROUSERS[p.tr_cut] && !p.fitted && p.thigh === 'none' && p.knee === 'none');
  return ['skirt', 'tabard', 'cloak'].includes(kind);
}
const decorBands = (p) => {   // the borders, mm: along the hem, the cuffs, the neck, down the front
  if (!decorOn(p) || !decorBorder(p) || S.piece === 'trousers') return null; const w = p.dc_width ?? 34;
  return { hem: w, cuff: Math.max(16, Math.min(40, .8 * w)), neck: p.dc_neck ?? 26, front: p.dc_front ? Math.max(20, Math.min(46, .85 * w)) : 0 };
};
const decorLining = (p) => decorOn(p) && p.dc_lining && S.piece !== 'trousers';
function decorJag(p, r, w = 38) {   // a worn hem's teeth, no two alike: how far up at an angle (metres); r: its radius
  if (!decorOn(p) || !(p.tn_ragged > 0)) return null; const n = Math.max(12, Math.min(46, Math.round(TAU * r / MM(w)))), d = MM(8 + 40 * p.tn_ragged), sd = 17 + (p.seed ?? 1);
  return (a) => d * (jagAt(a / TAU + .5, n, sd) + .5 * jagAt(a / TAU * 1.0 + .5 + .37 / n, Math.max(5, Math.round(n / 5)), sd + 4) - .6);
}
// ---- its materials: the slots' specs (lookSpecs) with the pictures in them
function decorSpecs(p, out) {
  if (!decorOn(p)) return; const b = decorBorder(p), c = decorCloth(p), lin = (h) => { const x = new THREE.Color(h); return [x.r, x.g, x.b]; };
  const maps = (a) => ({ color: a.color, normal: a.normal || null, rough: a.rough || null, metal: a.metal || null, uv: true });
  if (b && S.piece !== 'trousers') out[TRIM] = { kind: 'leather', col: [.3, .26, .2], spot: [.45, .4, .32], rough: .85, metal: 0, tex: { ...maps(b), relief: MM(.9) } };
  if (c) { const t = lin(p.cloth); out[PLATE] = { kind: 'leather', col: t, spot: t.map((x) => Math.min(1, x * 1.6)), rough: .85, metal: 0, tex: { ...maps(c), relief: MM(.7), tint: t, mean: c.mean, gold: .62, shine: .55 } }; }   // (gold: its thread darker than drawn, shine: less of a metal - it is cloth)
  if (p.dc_fur) { const t = lin(p.dc_furc || DECOR_OFF.dc_furc); out[WOOD] = { kind: 'hair', col: t, spot: t, rough: .8, metal: 0, pattern: 'hair' }; }
}
const DECOR_TEX = new Map();
function decorTinted(x) {   // a figured cloth in the garment's colour: its ground by the picture's lightness, its gold as drawn (blender_lookmat.py does the same)
  const key = x.color + x.tint.map((v) => v.toFixed(3)); if (DECOR_TEX.has(key)) return DECOR_TEX.get(key);
  const cv = document.createElement('canvas'); cv.width = cv.height = 8; const g = cv.getContext('2d'); g.fillStyle = '#' + new THREE.Color(...x.tint).getHexString(); g.fillRect(0, 0, 8, 8);
  let t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; DECOR_TEX.set(key, t);
  const get = (path) => (path ? new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = fileUrl(path); }) : Promise.resolve(null));
  Promise.all([get(x.color), get(x.metal)]).then(([im, me]) => {
    const w = im.width, h = im.height, px = (i) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const q = c.getContext('2d', { willReadFrequently: true }); q.drawImage(i, 0, 0, w, h); return q.getImageData(0, 0, w, h); };
    const A = px(im), M = me && px(me).data, d = A.data, L = Float32Array.from({ length: 256 }, (_, i) => (i / 255 <= .04045 ? i / 255 / 12.92 : ((i / 255 + .055) / 1.055) ** 2.4)), back = new Uint8ClampedArray(4097).map((_, i) => { const v = i / 4096; return 255 * (v <= .0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - .055); });
    for (let i = 0; i < d.length; i += 4) { const r = L[d[i]], gg = L[d[i + 1]], b = L[d[i + 2]], s = (.2126 * r + .7152 * gg + .0722 * b) / x.mean, m = M ? Math.min(1, M[i] / 217) : 0, mix = (v, k) => back[Math.round(4096 * Math.min(1, v * m * (x.gold ?? 1) + x.tint[k] * s * (1 - m)))]; d[i] = mix(r, 0); d[i + 1] = mix(gg, 1); d[i + 2] = mix(b, 2); }
    cv.width = w; cv.height = h; g.putImageData(A, 0, 0); t.dispose(); t.needsUpdate = true;
  }).catch(() => {});
  return t;
}
// ---- what is sewn on
// the cloth's open edge along one of its lines (a hem, a cuff): its runs of points, in order
function decorRuns(part, name) {
  const { K, loops } = part.sewn, f = K.edges[name], out = []; if (!f) return out;
  for (const l of loops) {
    const on = l.map((i) => Math.abs(f(K.P[i])) < MM(2.5)); if (on.every((x) => x)) { out.push({ ids: l, closed: true }); continue; }
    const s = on.indexOf(false), m = l.length; let run = []; for (let k = 1; k <= m; k++) { const i = (s + k) % m; if (on[i]) run.push(l[i]); else { if (run.length > 3) out.push({ ids: run, closed: false }); run = []; } }
  }
  return out;
}
// a lock of fur: from its root under the others over its middle to the tip, a ridge down it. out: up from the fur, along: across the lock
function furLock(acc, B, M, T, out, along, wd, up, vert) {
  const len = B.distanceTo(T) / (2 * wd), b = vert(B, 0, 0), l = vert(M.clone().addScaledVector(along, -wd), -.5, .5 * len), r = vert(M.clone().addScaledVector(along, wd), .5, .5 * len), m = vert(M.clone().addScaledVector(out, up), 0, .5 * len), e = vert(T, 0, len);
  const flip = new V3().crossVectors(along, T.clone().sub(B)).dot(out) < 0; for (const f of [[b, m, l], [b, r, m], [l, m, e], [m, r, e]]) acc.face(flip ? f : [f[0], f[2], f[1]], WOOD, 'wood');
}
// fur along a line: a soft roll and its tufts, no two alike. pts, nrm: the line and its way out; dir: down from it (one, or each point's); vert(P, k, u, v)
function furAlong(acc, pts, nrm, dir, closed, R, vert, seed = 5) {
  const m = pts.length; let L = 0; const at = [0]; for (let k = 1; k < m + (closed ? 1 : 0); k++) { L += pts[k % m].distanceTo(pts[k - 1]); at.push(L); }
  const n = Math.max(6, Math.round(L / (.62 * R))), LU = LOOK.U || .2, C = [], N = [], F = [], DW = [], dirAt = (k) => (Array.isArray(dir) ? dir[k] : dir); let j = 0;
  for (let i = 0; i < n + (closed ? 0 : 1); i++) { const x = L * i / n; while (j < at.length - 2 && at[j + 1] < x) j++; const f = at[j + 1] > at[j] ? (x - at[j]) / (at[j + 1] - at[j]) : 0, a = j % m, b = (j + 1) % m, nn = nrm[a].clone().lerp(nrm[b], f).normalize(); C.push(pts[a].clone().lerp(pts[b], f).addScaledVector(nn, .3 * R).addScaledVector(dirAt(a), .1 * R)); N.push(nn); F.push(f < .5 ? a : b); DW.push(dirAt(f < .5 ? a : b)); }
  const c = C.length, U = 6, rings = C.map((P, i) => { const h = hash(i, 1, seed), dir = DW[i], t = C[closed ? (i + 1) % c : Math.min(c - 1, i + 1)].clone().sub(C[closed ? (i + c - 1) % c : Math.max(0, i - 1)]).normalize(), e2 = new V3().crossVectors(t, N[i]).normalize(); if (e2.dot(dir) < 0) e2.negate(); const e1 = N[i].clone().addScaledVector(t, -N[i].dot(t)).normalize();
    const on = (w, k) => P.clone().addScaledVector(e1, k * Math.cos(w)).addScaledVector(e2, k * Math.sin(w)), r = (q) => R * (.8 + .06 * h + .06 * hash(i, q + 3, seed));
    for (let q = 0; q < 6; q++) {   // its locks: each lies down over the roll and over the next one, the lowest hang a little off it
      const w = -1.6 + .26 * (i % 2) + q * .54 + .3 * (hash(i, q + 20, seed) - .5), g = .8 + .35 * hash(i, q + 40, seed), sk = R * (.7 * hash(i, q + 60, seed) - .35), off = .1 + .16 * hash(i, q + 80, seed) + .2 * smooth(1.2, 2.2, w + g), k = F[i], u0 = hash(i, q, 9) * 3;
      furLock(acc, on(w, .66 * R), on(w + .5 * g, .98 * R).addScaledVector(t, .4 * sk), on(w + g, R * (1 + off)).addScaledVector(t, sk), on(w + .5 * g, 1).sub(P).normalize(), t, .46 * R, .16 * R, (X, x, y) => vert(X, k, u0 + x * R / LU, y * R / LU));
    }
    return Array.from({ length: U }, (_, q) => { const w = q / U * TAU; return vert(on(w, r(q)), F[i], at[at.length - 1] * i / n / LU, q / U * TAU * R / LU); }); });
  for (let i = 0; i < (closed ? c : c - 1); i++) for (let q = 0; q < U; q++) { const a = rings[i], b = rings[(i + 1) % c]; acc.face([a[q], b[q], b[(q + 1) % U], a[(q + 1) % U]], WOOD, 'wood'); }
  if (!closed) for (const [r, back] of [[rings[0], false], [rings[c - 1], true]]) { const f = r.slice(); acc.face(back ? f.reverse() : f, WOOD, 'wood'); }
}
// the finish of a sewn part, right after it is made: patches, buttons, fur. Returns the edge's points that have no rolled hem
function decorSew(part, p, o = {}) {   // o.buttons: down its front; o.from, o.to: heights they go between
  const bare = new Set(); part.sewn.bare = bare; if (!decorOn(p)) return part; const { K, pos, nrm, w } = part.sewn, { M, g } = K, { tl } = M;
  if (p.tn_patches > 0 && !g.mat2) ragsFinish(part, { ...p, tn_holes: 0, tn_patches: Math.max(1, Math.round(p.tn_patches * (o.share ?? 1))) }, {});
  if (p.tn_ragged > 0 && !o.noHem) for (const r of decorRuns(part, 'hem')) for (const i of r.ids) bare.add(i);
  if (p.dc_fur && S.piece !== 'trousers' && !o.noFur) for (const name of Object.keys(K.edges)) {
    if (!/^(hem|cuff)/.test(name) || (o.noHem && name === 'hem') || (/^cuff/.test(name) && !(K.lc > .6))) continue;
    const s = name.at(-1), dir = name === 'hem' ? tl.u.clone().negate() : K.limbs[s].way(K.lc).clone().normalize();
    for (const r of decorRuns(part, name)) { for (const i of r.ids) bare.add(i); furAlong(part.acc, r.ids.map((i) => pos[i]), r.ids.map((i) => nrm[i]), dir, r.closed, MM(name === 'hem' ? 17 : 14), (P, k, u, v) => part.acc.vert(P, u, v, { direct: w[r.ids[k]] }), name === 'hem' ? 5 : 11); }
  }
  if (p.dc_buttons && o.buttons) sewnButtons(part, o.from, o.to);
  return part;
}
function sewnButtons(part, from, to) {   // a row of them down the front, from under the neck's slit
  const { K, geo, inf, belt } = part.sewn, { M, g } = K, { tl } = M, d = tl.out(M.fr), far = .6 * M.H, near = sewnNear(part), step = MM(38) / tl.len;
  const at = (t) => { const O = tl.axis(t).addScaledVector(d, far), h = castOn(geo, O, d.clone().negate(), far); return h ? h.point.clone() : null; };
  let t = from ?? M.tNeck; for (let k = 0; k < 200; k++, t -= MM(4) / tl.len) { const P = at(t); if (P && inf[near(P).i].nk > MM((g.slit || 0) + 12)) break; }
  for (; t > to; t -= step) { if (belt && Math.abs(t - belt.t) * tl.len < belt.w * .5 + MM(12)) continue; const P = at(t); if (!P) continue; const f = near(P), N = part.sewn.nrm[f.i]; rivet(part.acc, P.addScaledVector(N, MM(1)), N, MM(7), DETAIL, 'buckle', f); }
}
// ---- the levels: what each piece gets of it, its colours with it
const DECOR_LEVELS = {
  village: { dc_cloth: 'homespun', tn_patches: 3, tn_ragged: .5, wear: .55, detail: 'iron', tint: '#8a7248' },
  town: { dc_border: 'knot', dc_width: 28, dc_neck: 22, wear: .25, weave: 'twill', detail: 'brass', tint: '#5a3a22' },
  merchant: { dc_border: 'foliage', dc_width: 46, dc_neck: 34, dc_buttons: true, dc_lining: true, wear: .12, weave: 'twill', detail: 'gold', tint: '#4a2c1c' },
  nobility: { dc_border: 'vine', dc_cloth: 'pomegranate', dc_width: 34, dc_neck: 72, dc_front: true, dc_fur: true, dc_lining: true, wear: .05, detail: 'gold', tint: '#4a2c1c' },
};
const DECOR_WOMAN = ['tunic_kirtle', 'tunic_overskirt', 'tunic_bodice', 'tunic_blouse'];
const DECOR_COLOURS = {   // cloth, second cloth (the lining, the over skirt)
  man: { village: ['#85765b', '#544b40'], town: ['#54211c', '#40372f'], merchant: ['#31202b', '#641c19'], nobility: ['#1c3049', '#4c1a1d'] },
  woman: { village: ['#776b5c', '#594d40'], town: ['#5a201a', '#40322a'], merchant: ['#1e243c', '#8a6426'], nobility: ['#303a1c', '#4c1a1d'] },
  trousers: { village: ['#4f412f', '#403730'], town: ['#4a4138', '#4a4138'], merchant: ['#3a342f', '#3a342f'], nobility: ['#2c2622', '#2c2622'] },
  cloak: { village: ['#6f6149', '#5f564a'], town: ['#3f4a37', '#4a4038'], merchant: ['#4a2126', '#3a2f24'], nobility: ['#1d2b45', '#5a1f22'] },
};
function decorLevel(k) {   // '' the plain one: the finish off, the colours left
  const p = S.p, kind = S.piece, woman = DECOR_WOMAN.includes(p.tunic) && kind === 'tunic' || kind === 'skirt', was = p.dc_level; Object.assign(p, DECOR_OFF, { dc_level: k }); if (was || k) Object.assign(p, { tn_patches: 0, tn_ragged: 0 });
  if (!k) return; Object.assign(p, DECOR_LEVELS[k]); const c = DECOR_COLOURS[kind === 'trousers' || kind === 'cloak' ? kind : woman ? 'woman' : 'man'][k]; p.cloth = c[0]; p.cloth2 = c[1];
  if (kind === 'trousers') Object.assign(p, { tn_ragged: 0, tn_patches: k === 'village' ? 2 : 0, dc_fur: false, dc_buttons: false, dc_border: '', dc_cloth: k === 'village' ? 'homespun' : k === 'nobility' ? 'damask' : '' });
  if (kind === 'tabard' || kind === 'cloak') Object.assign(p, { dc_buttons: false, tn_patches: kind === 'tabard' && k === 'village' ? 2 : 0 });
  if (kind === 'cloak') Object.assign(p, { tn_ragged: 0, dc_front: k !== 'village' && k !== 'town' });
  if (kind === 'skirt') Object.assign(p, { dc_buttons: false, dc_front: k === 'merchant' || k === 'nobility' });
  if (woman) { if (k === 'town') p.dc_width = 42; if (k === 'merchant') Object.assign(p, { dc_buttons: false, dc_front: true, dc_width: 60 }); if (k === 'nobility') Object.assign(p, { dc_border: 'jewels', dc_neck: 64, dc_width: 34 }); }
  if (kind === 'tunic' && !woman) p.tn_belt = k === 'village' ? 2 : 3;
}
// ---- its controls: a block of its own at the end of the panel
const DECOR_TICKS = [['dc_front', '{{js:ag.dc_front}}'], ['dc_buttons', '{{js:ag.dc_buttons}}'], ['dc_fur', '{{js:ag.dc_fur}}'], ['dc_lining', '{{js:ag.dc_lining}}']];
const DECOR_NAMES = { village: '{{js:ag.dc_village}}', town: '{{js:ag.dc_town}}', merchant: '{{js:ag.dc_merchant}}', nobility: '{{js:ag.dc_nobility}}' };
const decorSpecRows = () => ['{{js:ag.dc_group}}', ['trim', 'wood'], [
  ['dc_width', 14, 90, 2, '{{js:ag.dc_width}}', '', '', () => !!S.p.dc_border && S.piece !== 'trousers'],
  ['dc_neck', 0, 110, 2, '{{js:ag.dc_neck}}', '{{js:ag.dc_neck_info}}', '', () => !!S.p.dc_border && ['tunic', 'tabard'].includes(S.piece)]], () => !isMade() && decorOn(S.p)];
function decorHtml() {
  const A = decorArt(), pics = (id, list, none) => `<div class="dcPics" id="${id}"><button data-v="" title="${none}">${none}</button>${Object.entries(list).map(([k, a]) => `<button data-v="${k}" title="${a.label}"><img src="${fileUrl(a.color)}" alt="${a.label}" loading="lazy"></button>`).join('')}</div>`;
  return `<style>.dcPics{display:grid;gap:4px;margin:3px 0 8px}#dcBorders{grid-template-columns:1fr 1fr}#dcCloths{grid-template-columns:repeat(5,1fr)}.dcPics button{padding:2px;min-width:0;overflow:hidden;line-height:0}.dcPics button:first-child{line-height:1.3;font-size:11px;padding:4px}#dcBorders button:first-child{grid-column:1/-1}.dcPics img{width:100%;height:100%;object-fit:cover;border-radius:3px;display:block}#dcBorders img{height:22px}#dcCloths img{aspect-ratio:1}.dcPics button.on{outline:2px solid var(--accent,#e8590c);outline-offset:-1px}</style>` +
    `<div class="note">{{js:ag.dc_level}}</div><div class="row" style="margin:2px 0 6px"><span class="seg" id="dcLevel"><button data-v="">{{js:ag.dc_plain}}</button>${Object.entries(DECOR_NAMES).map(([k, l]) => `<button data-v="${k}">${l}</button>`).join('')}</span></div>` +
    `<div id="r_dcb"><div class="note">{{js:ag.dc_border}}</div>${pics('dcBorders', A.borders, '{{js:ag.dc_none}}')}</div><div class="note">{{js:ag.dc_cloth}}</div>${pics('dcCloths', A.cloths, '{{js:ag.dc_none}}')}` +
    DECOR_TICKS.map(([k, l]) => `<label class="chk" id="r_${k}"><input type="checkbox" id="i_${k}"> ${l}</label>`).join('') +
    `<div class="row"><span class="note">{{js:ag.cloth}}</span><input type="color" id="i_dc1"><span class="note" style="margin-left:8px">{{js:ag.dc_second}}</span><input type="color" id="i_dc2"><span class="note" style="margin-left:8px" id="l_dcf">{{js:ag.dc_furc}}</span><input type="color" id="i_dcf"></div>`;
}
function decorWire(gi) {
  $('g_' + gi).classList.add('decorBox'); $('r_dcb').after($('r_dc_width'), $('r_dc_neck'));   // (whose clothes first, a border's widths under its pictures)
  const pick = (id, f) => $(id).addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) { f(b.dataset.v); changed('decor'); } });
  pick('dcLevel', decorLevel); pick('dcBorders', (v) => { S.p.dc_border = v; }); pick('dcCloths', (v) => { S.p.dc_cloth = v; });
  for (const [k] of DECOR_TICKS) $('i_' + k).addEventListener('change', (e) => { S.p[k] = e.target.checked; changed('decor'); });
  for (const [id, k] of [['i_dc1', 'cloth'], ['i_dc2', 'cloth2'], ['i_dcf', 'dc_furc']]) $(id).addEventListener('change', (e) => { S.p[k] = e.target.value; changed('look'); });
}
function decorSync() {
  if (!decorOn(S.p)) return; const p = S.p; for (const [id, v] of [['dcLevel', p.dc_level], ['dcBorders', p.dc_border], ['dcCloths', p.dc_cloth]]) for (const b of $(id).children) b.classList.toggle('on', b.dataset.v === (v || ''));
  const t = S.piece === 'trousers'; $('r_dcb').hidden = t; for (const [k] of DECOR_TICKS) { $('i_' + k).checked = !!p[k]; $('r_' + k).hidden = t || (k === 'dc_buttons' && S.piece !== 'tunic') || (k === 'dc_front' && !p.dc_border); }
  $('i_dc1').value = p.cloth || '#5b4632'; $('i_dc2').value = p.cloth2 || '#8a3c30'; $('i_dcf').value = p.dc_furc || DECOR_OFF.dc_furc; $('i_dcf').hidden = $('l_dcf').hidden = t || !p.dc_fur;
}
