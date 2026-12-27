// Whole sets of armour (2026-12-27, the user: «сделал так чтобы эти доспехи так же генерировались процедурно»): the ten
// kits he has in G:\Models\Armor\Hero, each piece built anew on any character's own body, not cut out of a model.
// Part of armour_gen_editor.html's module, after armour_harness.js (armour_gen_ui.editor_page puts both in): its plates,
// walls and frames (kn...) are used here. A set is a value of S.p.harness, as the knight's harness is; SETS says what it
// is made of, the builders (as...) make a base for a kind of piece and the set's own dress on it.
const SETS = {   // look: the materials; pieces: what the set is of, from the head down
  banded: { look: { material: 'steel', detail: 'steel', trim: 'leather', tint: '#4b2f1c', cloth: '#4a3626', hammer: .12, wear: .3 } },
  hide: { look: { material: 'leather', detail: 'brass', trim: 'leather', tint: '#5c3a22', cloth: '#5a4028', hammer: 0, wear: .35 } },
  plate: { look: { material: 'greysteel', detail: 'brass', trim: 'greysteel', tint: '#40261a', cloth: '#5b3a2a', hammer: .04, wear: .08 } },
  tech: { look: { material: 'composite', detail: 'iron', trim: 'composite', tint: '#23262b', cloth: '#1c1e22', hammer: 0, wear: .12, glow: '#8fe9ff' } },
  studded: { look: { material: 'leather', detail: 'brass', trim: 'leather', tint: '#4d3322', cloth: '#3f2d20', hammer: 0, wear: .3 } },
  demon: { look: { material: 'crimson', detail: 'iron', trim: 'composite', tint: '#2d1c16', cloth: '#241613', hammer: .15, wear: .3, glow: '#ff3a1e' } },
  leaf: { look: { material: 'leafbronze', detail: 'oldbronze', trim: 'oldbronze', tint: '#4a341f', cloth: '#3c3a1e', hammer: .1, wear: .45 } },
  thorn: { look: { material: 'chitin', detail: 'oldbronze', trim: 'oldbronze', tint: '#2b2118', cloth: '#23231a', hammer: .1, wear: .35 } },
  mail: { look: { material: 'iron', detail: 'steel', trim: 'leather', tint: '#4b2f1c', cloth: '#4a3a28', hammer: 0, wear: .2 } },
  future: { look: { material: 'bluesteel', detail: 'steel', trim: 'crimson', tint: '#25282d', cloth: '#202327', hammer: 0, wear: .06, glow: '#3fe8dc' } },
};
const SET_COMMON = ['helmet', 'cuirass', 'tassets', 'belt', 'pauldron', 'bracer', 'glove', 'cuisse', 'greave', 'footwear'];
for (const [k, s] of Object.entries(SETS)) s.pieces = SET_COMMON.filter((x) => k !== 'future' || !['glove', 'belt'].includes(x));
SETS.future.pieces.splice(SETS.future.pieces.indexOf('greave'), 0, 'poleyn');
// (mail is a garment: one shirt with its sleeves, a hood, leggings - not cut into shoulder and forearm pieces as on the kit's picture)
SETS.mail.pieces = ['coif', 'hauberk', 'belt', 'glove', 'trousers', 'footwear'];
SETS.knight = { pieces: ['undercloth', 'helmet', 'gorget', 'cuirass', 'tassets', 'codpiece', 'pauldron', 'rerebrace', 'elbow', 'bracer', 'glove', 'cuisse', 'poleyn', 'greave', 'footwear'] };
const setOn = (p) => !!p && p.harness !== 'knight' && Object.hasOwn(SETS, p.harness || '');

// ------------------------------------------------------------------ what the pieces are made of
const asPt = (F, t, a, x = 0) => (F.pt ? F.pt(t, a, F.r(t, a) + x) : F.limb.axis(t).addScaledVector(F.limb.out(a), F.r(t, a) + x));
function asNormal(F, t, a) {
  const e = .012, n = asPt(F, t + e, a).sub(asPt(F, t - e, a)).cross(asPt(F, t, a + e).sub(asPt(F, t, a - e))).normalize();
  return n.dot(asPt(F, t, a, MM(20)).sub(asPt(F, t, a))) < 0 ? n.negate() : n;
}
const asPoly = (P) => (s) => { let i = 1; while (i < P.length - 1 && P[i][0] < s) i++; const [x0, y0] = P[i - 1], [x1, y1] = P[i]; return y0 + (y1 - y0) * Math.min(1, Math.max(0, (s - x0) / Math.max(1e-6, x1 - x0))); };
const AS_LEAF = (s) => Math.max(.03, Math.sin(Math.PI * (.2 + .8 * s)) ** .8);
const LEATH = { mat: LEATHER, role: 'backing' }, TRIMMED = { mat: TRIM, role: 'trim' };
const asRim = (o = {}) => ({ mat: TRIM, role: 'trim', ...o });
// a blade: a leaf, a point, a panel or a strip of light, its middle line from (t0, a0) to (t1, a1), w half wide (shape:
// how wide along it, 0..1), lying lift out from the wall, domed across, curled out at its end, a vein down its middle
function asBlade(acc, F, o) {
  const sh = o.shape || AS_LEAF, n = o.n ?? 7, vs = o.flat ? [-1, -.7, .7, 1] : [-1, -.78, -.42, -.13, 0, .13, .42, .78, 1], ss = o.at || lin(0, 1, n), th = o.th, rim = o.rim, m = [o.mat ?? PLATE, o.role ?? 'plate'], last = vs.length - 2;
  const at = (i, j, out) => {
    const s = ss[i], v = vs[j], w = o.w * sh(s), t = o.t0 + (o.t1 - o.t0) * s + (o.sweep || 0) * v * v, a = o.a0 + ((o.a1 ?? o.a0) - o.a0) * s + v * w / F.R;
    const e = (o.lift || 0) + (o.curl || 0) * s * s + (o.dome || 0) * (1 - v * v) * Math.min(1, w / o.w);
    return asPt(F, t, a, e + (out ? th + (o.vein || 0) * Math.exp(-((v / .15) ** 2)) * (1 - .6 * s) + (rim && Math.abs(v) > .7 ? .5 * th : 0) - (o.flat && Math.abs(v) > .9 ? .5 * th : 0) : 0));
  };
  knSheet(acc, ss.length, vs.length, false, (i, j) => at(i, j, 0), (i, j) => at(i, j, 1), (i, j) => [vs[j] * o.w / LOOK.U, ss[i] * Math.abs(o.t1 - o.t0) * (F.len ?? F.limb.len) / LOOK.U],
    (i, j) => (F.face || ((t, a) => F.P.faceAt(t, a)))(o.t0 + (o.t1 - o.t0) * ss[i], o.a0), rim ? (i, j) => (j === 0 || j === last ? [rim.mat, rim.role] : m) : m[0], m[1]);
}
const asGlow = (acc, F, o) => asBlade(acc, F, { flat: true, shape: () => 1, th: MM(2.5), n: 5, mat: GLOW, role: 'glow', ...o });
// a horn: from base along out, bending towards up
function asSpike(acc, base, out, up, len, r, bend = .5, o = {}) {
  const n = 7, pts = lin(0, 1, n).map((s) => base.clone().addScaledVector(out, len * (s * (1 - .4 * bend * s)) - (s ? 0 : .3 * r)).addScaledVector(up, len * bend * s * s));
  tubeAlong(acc, pts, pts.map((_, i) => r * Math.max(.05, (1 - i / (n - 1)) ** .85)), o.mat ?? PLATE, o.role ?? 'plate', -1, 7);
}
function asStuds(acc, F, lay, at, r) { for (const [t, a] of at) { const x = lay(t, a); if (x !== null) rivet(acc, asPt(F, t, a, x), asNormal(F, t, a), r, DETAIL, 'rivet', -1); } }
// stitches across a seam running along t at the angle a(t)
function asStitch(acc, F, lay, ts, a, w) { for (const t of ts) { const c = a(t), h = lay(t, c) + MM(1.5); tubeAlong(acc, [-1, -.4, .4, 1].map((v) => asPt(F, t + .004 * v, c + v * w / F.R, h - (Math.abs(v) > .9 ? MM(3) : 0))), MM(1.8), DETAIL, 'buckle', -1, 5); } }
// a cord laced criss-cross down a seam
function asLace(acc, F, lay, t0, t1, a, w, n) {
  for (const s of [-1, 1]) tubeAlong(acc, lin(0, 1, 2 * n + 1).map((x, i) => asPt(F, t0 + (t1 - t0) * x, a + s * (i % 2 ? 1 : -1) * w / F.R, lay + (s * (i % 2 ? 1 : -1) > 0 ? MM(3) : MM(1.5)))), MM(1.9), LEATHER, 'strap', -1, 6);
  asStuds(acc, F, () => lay - MM(1), lin(0, 1, n + 1).flatMap((x) => [-1, 1].map((s) => [t0 + (t1 - t0) * x, a + s * w / F.R])), MM(3.2));
}
// the trunk's bones by the height on its axis
const asTrunk = (t) => { const x = Math.min(1, Math.max(0, (t - .1) / .34)), y = Math.min(1, Math.max(0, (t - .48) / .3)); return x < 1 ? { spine: 1 - x, spine1: x } : { spine1: 1 - y, spine2: y }; };

// ------------------------------------------------------------------ the limbs: a base round the limb, the set's dress in front
const AS_LIMB = { bracer: ['forearm_', UP, .1, .06], cuisse: ['upleg_', FRONT, .2, .06], greave: ['leg_', FRONT, .06, .1] };
function asLimb(kind, side, p) {
  const [bone, look, ka, kb] = AS_LIMB[kind], { limb } = limbOf(kind, side), F = knWall(kind + side, limb, PIECES[kind].foreign, p, p.t0 - ka, p.t1 + kb), acc = new Acc(), D = knDeg;
  const R = F.R, th = p.thickness * R, m = knAcross(limb, look), sg = side === 'R' ? -1 : 1, outA = kind === 'bracer' ? m : knAcross(limb, new V3(sg, 0, 0)), inn = (a) => (1 - Math.cos(knRel(a, outA))) / 2, rel = (a) => Math.abs(knRel(a, m));
  acc.w = weigher('limb', PB[bone + side], p.rigidity);
  const lev = (a) => Math.max(-.06, Math.min(.06, F.r(p.t1, a) * limb.out(a).y / (-limb.u.y * limb.len || 1)));
  const lo = kind === 'cuisse' ? (a) => p.t0 + p.top_cut * (1.6 * inn(a) - .5) : () => p.t0, hi = kind === 'greave' ? (a) => p.t1 + lev(a) : () => p.t1;
  const ring = [m + Math.PI, m + 3 * Math.PI, true], way = Math.sign(knRel(outA, m)) || sg, X = { kind, side, sg, acc, F, R, th, m, outA, way, lo, hi, limb, rel, D, L: limb.len, plates: [] };
  X.tube = (o = {}) => { const q = knPlate(acc, F, { arc: ring, lo, hi, th, rw: MM(10), roll: { lo: MM(3.5), hi: MM(3.5) }, ...o }); X.plates.push(q); return q; };
  X.front = (h, o = {}) => { const q = knPlate(acc, F, { arc: [m - D(h), m + D(h), false], lo: (a) => lo(a) + .05, hi: (a) => hi(a) - .05, th, off: () => 1.05 * th, rw: MM(9), ...o }); X.plates.push(q); return q; };
  X.lay = (t, a) => Math.max(0, ...X.plates.map((q) => (q.top(t, a) ?? 0) - F.r(t, a)));
  // straps with buckles round the back (the bracer's: under the arm), from one edge of the front to the other
  X.straps = (n, o = {}) => { const c = o.c ?? m + Math.PI, h = D(o.half ?? 46); for (const u of n === 1 ? [.5] : lin(.24, .74, n)) { const t = Math.max(lo(c), p.t0) + u * (p.t1 - Math.max(lo(c), p.t0)); knStrap(acc, F, X.plates, t, c - h, c + h, { w: MM(9), buckle: o.buckle ?? .5 }); } };
  X.at = (u, a) => lo(a) + u * (hi(a) - lo(a));
  AS_DRESS[p.harness].limb(X, p);
  return { side, acc, R };
}

// ------------------------------------------------------------------ the trunk
// a frame's wall out over the skin that stands a little over it between t0 and t1 (a fold of the side at the armpit is the
// arm's by its weights: not in the trunk's profile, it came out over the plate's edge)
function asLift(F, t0, t1, most = .024) {
  const { limb } = F, NA = 48, NT = 18, P = bodyGeo.attributes.position, G = Array.from({ length: NT }, () => new Array(NA).fill(0)), v = new V3(), d = new V3();
  const sx = Math.abs(limb.axis(.5).x - limb.axis(0).x) < .3 * HEIGHT && Math.abs(limb.axis(.5).x) > .02 * HEIGHT ? Math.sign(limb.axis(.5).x) : 0;   // (a leg's: not the other leg's skin)
  for (let i = 0; i < P.count; i++) {
    v.fromBufferAttribute(P, i); if (sx && v.x * sx < 0) continue; const t = d.copy(v).sub(limb.a).dot(limb.u) / limb.len; if (t < t0 || t > t1) continue;
    d.copy(v).sub(limb.axis(t)); d.addScaledVector(limb.u, -d.dot(limb.u)); const r = d.length(); if (r < 1e-5) continue;
    const a = limb.angOf(d.divideScalar(r)), x = r - F.r(t, a); if (x < -MM(3) || x > most * HEIGHT) continue;
    const y = (t - t0) / (t1 - t0) * (NT - 1), z = ((a / TAU) % 1 + 1) % 1 * NA;
    for (const m of [Math.floor(y), Math.ceil(y)]) for (const n of [Math.floor(z), Math.ceil(z)]) G[m][n % NA] = Math.max(G[m][n % NA], x + MM(4));
  }
  if (!G.flat().some((x) => x > 0)) return F;
  const W = blur(G.map((_, m) => G[m].map((_, n) => Math.max(...[-1, 0, 1].flatMap((i) => [-1, 0, 1].map((k) => (G[m + i] || G[m])[(n + k + NA) % NA]))))), 2).map((r) => [...r, r[0]]), rg = knGrid(W, t0, t1, 0, TAU);
  return { ...F, over: lin(t0, t1, NT).map((t, m) => [t, Math.max(...G[m])]), r: (t, a) => F.r(t, a) + (t > t0 && t < t1 ? rg(t, ((a % TAU) + TAU) % TAU) : 0) };
}
function asCuirass(p) {
  const F0 = knTorso('kn_torso', p, p.t0 - .2, 1.04), pit0 = torsoPit(F0.limb) - .15, F = asLift(F0, pit0 - .2, pit0 + .06), { limb, R, mid, half, side } = F, D = knDeg, th = p.thickness * R, acc = new Acc();
  let pit = pit0; const thick = (t) => Math.max(0, ...(F.over || []).filter(([x]) => Math.abs(x - t) < .025).map(([, y]) => y)); while (pit > pit0 - .12 && thick(pit) > MM(12)) pit -= .01;   // (a thick fold at the armpit: the armhole lower, not a wing out over it)
  const tf = p.t1 - .07, tb = p.t1 - .02, tn = tf - .04 - p.neckline, b = (a) => Math.abs(knRel(a, mid)), up = (c, a, x) => c + (a - c) * x;
  const both = (l, c) => [...l.map(([x, t]) => [c - x, t]), ...l.slice(0, -1).reverse().map(([x, t]) => [c + x, t])];
  const fr = (t, k) => [side(t, k * half, 1), t], bk = (t, k) => [side(t, k * half, -1), t];
  // the edges: under the arm, up the armhole, over the shoulder, down to the neck's middle
  const cF = knCurve([[D(96), pit], fr(up(pit, tf, .22), .82), fr(up(pit, tf, .5), .72), fr(up(pit, tf, .78), .68), fr(tf, .67), fr(tf + .012, .5), fr(tf - .01, .33), fr(up(tn, tf, .3), .19), [0, tn]]);
  const cB = knCurve([[D(93), pit], bk(up(pit, tb, .22), .78), bk(up(pit, tb, .5), .67), bk(up(pit, tb, .78), .62), bk(tb, .6), bk(tb + .01, .45), bk(tb - .005, .26), [0, tb - .045]]);
  const waist = (a) => p.t0 + .02 - (p.point || 0) * Math.max(0, Math.cos(b(a))) ** 2;
  const X = { F, acc, R, th, mid, half, side, limb, D, b, pit, tf, tb, tn, waist, plates: [], L: limb.len };
  // how far from the middle a row goes at t: to the armhole, from the neck
  const across = (c) => { const k = c.reduce((m, q, i) => (q[1] > c[m][1] ? i : m), 0), f = (l) => (t) => { let i = 1; while (i < l.length - 1 && (l[i][1] - t) * (l[0][1] - l.at(-1)[1]) > 0) i++; const [x0, y0] = l[i - 1], [x1, y1] = l[i]; return x0 + (x1 - x0) * Math.min(1, Math.max(0, (t - y0) / ((y1 - y0) || 1e-6))); }; return [f(c.slice(0, k + 1)), f(c.slice(k))]; };
  const [armF, neckF] = across(cF), [armB, neckB] = across(cB);
  X.arm = (t, d) => (t <= pit ? Math.PI / 2 : d > 0 ? armF(t) : armB(t)); X.neck = (t, d) => (t <= (d > 0 ? tn : tb - .045) ? 0 : d > 0 ? neckF(t) : neckB(t));
  // the vest: a front and a back from the waist to the shoulders, meeting under the arms
  X.vest = (o = {}) => {
    const lo = o.lo || waist, q = { th, rw: MM(12), roll: { lo: MM(4), hi: MM(4.5), side: 0 }, ...o };
    acc.w = o.soft === false ? knWhole({ spine2: .5, spine1: .5 }) : weigher('torso', PB.spine1 || PB.spine2 || PB.spine, .45);
    const B = knPlate(acc, F, { ...q, bot: lin(mid + D(87), mid + D(273), 60).map((a) => [a, lo(a)]), top: both(cB, mid + Math.PI) });
    const A = knPlate(acc, F, { ...q, bot: lin(mid - D(96), mid + D(96), 72).map((a) => [a, lo(a)]), top: both(cF, mid), off: (t, a, x) => 1.02 * th * knStep(D(60), D(84), b(a)) + (o.off ? o.off(t, a, x) : 0) });
    X.plates.push(B, A); return { A, B };
  };
  X.layOf = (l) => (t, a) => { const v = l.map((q) => q.top(t, a)).filter((x) => x !== null); return v.length ? Math.max(...v) - F.r(t, a) : null; }; X.lay = (t, a) => X.layOf(X.plates)(t, a);
  // a lame round the body between two heights, cut to the armholes and the neck: whole below the arms, else a front and a back (or their halves)
  X.lame = (t0, t1, o = {}) => {
    acc.w = o.w || knWhole(asTrunk((t0 + t1) / 2));
    const put = (q) => { X.plates.push(knPlate(acc, F, { th, dens: .7, rw: MM(8), roll: { lo: MM(3), hi: MM(1.5), side: MM(2) }, off: o.off || (() => 1.05 * th), ...(o.plate || {}), ...q })); };
    if (t1 <= pit + .01 && !o.open) return put({ arc: [mid + Math.PI, mid + 3 * Math.PI, true], lo: (a) => Math.max(t0, waist(a) - .014), hi: () => t1 });
    const eps = MM(13) / R;
    for (const d of o.only ? [o.only] : [1, -1]) {
      const c = d > 0 ? mid : mid + Math.PI, a0 = Math.min(X.arm(t0, d), D(94)) - eps, a1 = Math.min(X.arm(t1, d), D(94)) - eps, n0 = X.neck(t0, d), n1 = X.neck(t1, d);
      if (o.open || n1 > 0) { const e = Math.max(o.open || 0, n1 ? n1 + eps : 0), e0 = Math.max(o.open || 0, n0 ? n0 + eps : 0); if (a1 - e > D(7)) for (const s of [-1, 1]) { const row = (x, y, t) => lin(x, y, 9).map((q) => [c + s * q, t]); put({ bot: s > 0 ? row(e0, a0, t0) : row(a0, e0, t0), top: s > 0 ? row(e, a1, t1) : row(a1, e, t1) }); } } else put({ bot: lin(c - a0, c + a0, 21).map((a) => [a, t0]), top: lin(c - a1, c + a1, 21).map((a) => [a, t1]) });
    }
  };
  // the shoulders: a wide band from the front's edge over to the back's
  X.shoulders = (w = .15, o = {}) => {
    acc.w = knWhole({ spine2: .8, spine1: .2 });
    for (const s of [-1, 1]) {
      const x = .5 * half, at = (t, dir) => { const a = dir > 0 ? mid + s * side(t, x, 1) : mid + Math.PI - s * side(t, x, -1); return limb.axis(t).addScaledVector(limb.out(a), F.r(t, a) + (X.lay(t, a) ?? th) + MM(1)); };
      knOver(acc, at(tf - .035, 1), at(tb - .035, -1), w * half, { mat: o.mat, role: o.role, th: o.th ?? th });
    }
  };
  X.buckles = (n, o = {}) => { acc.w = knWhole({ spine1: 1 }); for (const s of [-1, 1]) for (const t of n === 1 ? [p.t0 + .22] : lin(p.t0 + .13, Math.max(p.t0 + .2, pit - .07), n)) { const c = mid + s * D(98); knStrap(acc, F, X.plates, t, c - D(21), c + D(21), { w: MM(11), buckle: .5, ...o }); } };
  X.collar = (h, o = {}) => {   // a yoke on the slope of the shoulders, standing up round the neck, higher behind; open in front
    const N = joint('neck'); if (!N) return;
    const c0 = new V3(N.x, N.y - .012 * HEIGHT, N.z), S1 = new V3().crossVectors(UP, FRONT), out = (a) => FRONT.clone().multiplyScalar(-Math.cos(a)).addScaledVector(S1, Math.sin(a)), as = lin(0, TAU, 49).slice(0, -1);
    const row = (y) => fill([as.map((a) => { const q = castSkin(c0.clone().setY(c0.y + y * HEIGHT), out(a), .2 * HEIGHT); return q ? q.distance : NaN; })])[0], up = [0, .012, .024].map(row), neck = as.map((_, k) => Math.min(...up.map((r) => r[k]))), md = median(neck);
    const ys = [-.034, -.026, -.018, -.009, 0], g = ys.map((y) => (y < 0 ? row(y).map((x, k) => Math.max(neck[k], Math.min(x, 1.95 * md))) : neck.map((x) => Math.min(x, 1.35 * md))));
    for (let k = ys.length - 2; k >= 0; k--) g[k] = g[k].map((x, q) => Math.max(x, g[k + 1][q]));
    const w = blur(g.map(convexRow), 1).map((r) => [...r, r[0]]), rg = knGrid(w, ys[0], 0, 0, TAU);
    const G = { R: md, len: HEIGHT, P: { faceAt: () => -1 }, r: (t, a) => rg(Math.max(ys[0], Math.min(0, t)), ((a % TAU) + TAU) % TAU) + MM(12) + .3 * Math.max(0, t) * HEIGHT, pt: (t, a, r) => c0.clone().addScaledVector(UP, t * HEIGHT).addScaledVector(out(a), r) };
    acc.w = knWhole({ spine2: .7, neck: .3 }); const oa = D(o.open ?? 24); knPlate(acc, G, { arc: [-Math.PI + oa, Math.PI - oa, false], lo: () => ys[0], hi: (a) => .6 * h * (.72 + .28 * Math.cos(a)), th, rw: MM(8), step: .008, ...o });
  };
  X.band = (t0, t1, o = {}) => { acc.w = knWhole(asTrunk((t0 + t1) / 2)); const lay = X.layOf([...X.plates]), q = knPlate(acc, F, { arc: [mid + Math.PI, mid + 3 * Math.PI, true], lo: () => t0, hi: () => t1, th, rw: MM(8), off: (t, a) => Math.max(0, lay(t, a) ?? 0) + MM(1), ...o }); X.plates.push(q); return q; };
  AS_DRESS[p.harness].body(X, p);
  return [{ side: 'C', acc, R }];
}

// ------------------------------------------------------------------ the skirt: rows hung from the hips
function asSkirt(p) {
  const { limb } = limbOf('cuirass', 'C'), hp = [1, -1].map((x) => cast(limb.a, new V3(x, 0, 0), limb.len)).filter(Boolean), hip = Math.max(...hp.map((h) => h.distance), .2 * limb.len);
  const F = knTorso('kn_hips', { gap: p.gap, waist: 1 }, p.t0 - .08, p.t1 + .04, { foreign: ['Arm', 'Hand'], arms: [], skirt: true, over: 3, gapMax: .2 * hip }), { R, mid, sg, P } = F, D = knDeg, th = p.thickness * R, acc = new Acc();
  P.inner = P.inner.map((r) => [...r]); for (let i = P.inner.length - 2; i >= 0; i--) for (let j = 0; j < P.NA; j++) P.inner[i][j] = Math.max(P.inner[i][j], P.inner[i + 1][j]);
  const b = (a) => Math.abs(knRel(a, mid)), top = p.t1 - .05, down = (t) => Math.min(1.25, Math.max(0, (top - t) / (top - p.t0))), fl = (t) => p.flare * R * down(t) ** 1.1;
  const G = { ...F, r: (t, a) => F.r(t, a) + fl(t) }, X = { F: G, acc, R, th, mid, D, b, top, limb, L: limb.len, down, span: top - p.t0, plates: [] };
  // (at the angle a: which thigh it goes with, how much of it: least right in front and behind)
  X.hang = (a, x) => { const q = knRel(a, mid) * sg, s = Math.abs(Math.sin(q)) ** .8; return knWhole({ hips: 1 - x * s, [q > 0 ? 'upleg_L' : 'upleg_R']: x * s }); };
  X.waist = (o = {}) => { acc.w = knWhole({ hips: 1 }); const q = knPlate(acc, G, { arc: [mid + Math.PI, mid + 3 * Math.PI, true], lo: () => p.t1 - .13, hi: () => p.t1 - (SETS[p.harness].pieces.includes('belt') ? .035 : 0), th, rw: MM(9), off: () => (o.lift ?? (SETS[p.harness].pieces.includes('belt') ? 2.6 : 4.4)) * th, ...LEATH, ...o }); X.plates.push(q); return q; };
  // rows of lames each side from f to r degrees off the front's middle; edge(u, k): the lower edge up by so much of a row (u: 0..1 from the front)
  X.rows = (n, o) => {
    const step = X.span / n;
    for (const [sd, k0] of [['L', sg], ['R', -sg]]) for (let k = 0; k < n; k++) {
      const hi = top - k * step + (k ? .3 * step : 0), lo = top - (k + 1) * step, [f, r] = o.arc(k / Math.max(1, n - 1)).map(D), arc = [mid + k0 * f, mid + k0 * r].sort((x, y) => x - y), u = (a) => (b(a) - f) / (r - f);
      acc.w = knWhole({ hips: .25 - .2 * k / Math.max(1, n - 1), [`upleg_${sd}`]: .75 + .2 * k / Math.max(1, n - 1) });
      X.plates.push(knPlate(acc, G, { arc: [...arc, false], lo: (a) => lo + step * (o.edge ? o.edge(u(a), k, n) : 0), hi: () => hi, th, dens: .75, rw: MM(9), roll: { lo: MM(3.5), hi: 0, side: MM(3) }, off: (t, a, x) => (o.lift || 0) + 1.15 * th * (1 - x), ...(o.plate || {}) }));
      if (o.studs) asStuds(acc, G, (t, a) => (o.lift || 0) + 1.6 * th, lin(f + D(5), r - D(5), o.studs).map((q) => [lo + .55 * step, mid + k0 * q]), MM(o.studR || 4));
    }
  };
  // a flap down the middle: d 1 in front, -1 behind; h half its width in degrees, len: how far down (1: the skirt's own length)
  X.flap = (d, h, len, o = {}) => { acc.w = knWhole({ hips: 1 }); asBlade(acc, G, { a0: d > 0 ? mid : mid + Math.PI, t0: top + .02, t1: top - len * X.span, w: D(h) * R, th, lift: .6 * th, n: 9, shape: asPoly([[0, .8], [.7, 1], [1, .05]]), ...o }); };
  X.leaves = (rows, o) => rows.forEach(({ n, t, len, w, ph = 0, lift = 0 }) => { for (let i = 0; i < n; i++) { const a = mid + (i + ph) / n * TAU; acc.w = X.hang(a, o.leg ?? .75); asBlade(acc, G, { t0: t, t1: t - len, a0: a, w: w * R, th, lift: lift * th, curl: .06 * R, dome: .03 * R, vein: .9 * th, rim: asRim(), ...(o.blade || {}) }); } });
  AS_DRESS[p.harness].skirt(X, p);
  return [{ side: 'C', acc, R }];
}

// ------------------------------------------------------------------ the belt: over the breastplate's lower edge and the skirt's band
function asBelt(p) {
  const F = knTorso('kn_belt', { gap: p.gap, waist: .5 }, -.02, .4), { limb, R, mid } = F, D = knDeg, th = p.thickness * R, acc = new Acc(), L = limb.len, at = (p.bl_at ?? 17) / 100, h = MM(27) * (p.bl_width ?? 100) / 100 / L;
  acc.w = knWhole({ hips: .65, spine: .35 });
  const B = knPlate(acc, F, { arc: [mid + Math.PI, mid + 3 * Math.PI, true], lo: () => at - h, hi: () => at + h, th, rw: MM(7), roll: { lo: MM(2.5), hi: MM(2.5) }, ...LEATH, ...(['leaf', 'thorn', 'demon'].includes(p.harness) ? { rim: asRim() } : {}) });
  const C = asPt(F, at, mid, (B.top(at, mid) ?? F.r(at, mid) + th) - F.r(at, mid) + MM(1)), N = limb.out(mid), U = limb.u.clone(), E = new V3().crossVectors(U, N).normalize(), w = h * L, bt = MM(3.6);
  const X = { acc, F, R, D, mid, th, at, h, C, N, U, E, w, L, lay: (t, a) => (B.top(t, a) ?? F.r(t, a) + th) - F.r(t, a) };
  X.bar = (x, y, sx, sy, z = 1, m = DETAIL, role = 'buckle') => box(acc, C.clone().addScaledVector(E, x).addScaledVector(U, y).addScaledVector(N, z * bt), [E, U, N], sx, sy, bt, m, role, -1);
  X.frame = (hx, hy, x = 0) => { for (const k of [-1, 1]) { X.bar(x + k * hx, 0, bt, hy + bt); X.bar(x, k * hy, hx, bt); } };
  X.ring = (r, x, y = 0, z = 1.4, m = DETAIL, role = 'buckle') => tubeAlong(acc, lin(0, TAU, 29).slice(0, -1).map((a) => C.clone().addScaledVector(E, x + r * Math.cos(a)).addScaledVector(U, y + r * Math.sin(a)).addScaledVector(N, z * bt)), bt * .9, m, role, -1, 6, true);
  X.petals = (n, r, o = {}) => { for (let i = 0; i < n; i++) { const f = i / n * TAU + Math.PI / 2, d = E.clone().multiplyScalar(Math.cos(f)).addScaledVector(U, Math.sin(f)), q = new V3().crossVectors(N, d); asBlade(acc, { R: 1, len: 1, P: { faceAt: () => -1 }, r: () => 0, pt: (t, a, y) => C.clone().addScaledVector(d, t).addScaledVector(q, a).addScaledVector(N, y) }, { a0: 0, t0: .08 * r, t1: r, w: .42 * r, th: MM(3), vein: MM(2.5), lift: MM(2 + (i % 2) * 2.5), rim: asRim(), n: 6, ...o }); } };
  X.studs = (n, k = 0) => asStuds(acc, F, X.lay, lin(D(24), TAU - D(24), n).map((a) => [at + k * h, mid + a]), MM(3.6));
  (AS_DRESS[p.harness].belt || AS_BUCKLE)(X, p);
  return [{ side: 'C', acc, R }];
}
const AS_BUCKLE = (X) => { X.frame(X.w * 1.05, X.w * 1.12); X.bar(X.w * .5, 0, X.w * .55, MM(2.4), 2); for (let i = 1; i < 6; i++) rivet(X.acc, asPt(X.F, X.at, X.mid + X.D(14 + 7 * i), X.lay(X.at, X.mid + X.D(14 + 7 * i))), X.F.limb.out(X.mid + X.D(14 + 7 * i)), MM(3), DETAIL, 'rivet', -1); };

// ------------------------------------------------------------------ the shoulder: a cap and lames down the arm
function asPauldron(side, p) {
  const D = knDeg, A = p.sector / 2 * Math.PI / 180, F = knShoulder(side, p, p.t0 - .1, p.t1 + .14, A + D(12)); if (!F) return null;
  const { limb, R, up } = F, th = p.thickness * R, acc = new Acc(), X = { F, acc, R, th, up, A, D, limb, side, plates: [], L: limb.len, sg: side === 'R' ? -1 : 1 };
  // (how much of the arm's turn each takes: little by the neck, nearly all at the lowest: raised, the lames open like a fan)
  X.share = (x) => knWhole({ [`shoulder_${side}`]: 1 - (.42 + .5 * x), [`arm_${side}`]: .42 + .5 * x });
  X.lames = (n, o = {}) => {
    const span = p.t1 - p.t0, cap = o.cap ?? .46, e = [p.t0, ...lin(p.t0 + cap * span, p.t1, Math.max(1, n))];
    for (let k = n - 1; k >= 0; k--) {
      const q = (a) => Math.min(1, Math.abs(knRel(a, up)) / A), half = A * (o.half ? o.half(k / Math.max(1, n - 1)) : 1 - .16 * k / Math.max(1, n - 1)), lo = e[k] - (k ? .4 * (e[k + 1] - e[k]) : 0), hi = e[k + 1];
      acc.w = X.share(k / Math.max(1, n - 1));
      const x = knPlate(acc, F, { arc: [up - half, up + half, false], lo: (a) => lo + (k ? .1 : .34) * span * q(a) ** 2.2, hi: (a) => hi - .1 * span * q(a) ** 2.4 + (o.edge ? o.edge(knRel(a, up) / half, k) * span : 0), th, rw: MM(10), roll: { lo: k ? 0 : MM(3.5), hi: MM(4), side: MM(3) },
        off: (t, a, v) => (n - 1 - k) * .75 * th + .55 * th * v + (k ? 0 : (o.dome ?? .1) * R * Math.sin(Math.PI * Math.min(1, Math.max(0, v))) * (1 - .5 * q(a) ** 2)) + (o.off ? o.off(t, a, v, k) : 0), ...(o.plate || {}) });
      X.plates.push(x);
      if (o.studs) asStuds(acc, F, (t, a) => { const y = x.top(t, a); return y === null ? null : y - F.r(t, a); }, lin(-half + D(8), half - D(8), o.studs).map((a) => [hi - .12 * span * Math.abs(a / half) ** 2.4 - .055 * span, up + a]), MM(o.studR || 4));
    }
    return e;
  };
  X.lay = (t, a) => Math.max(0, ...X.plates.map((q) => (q.top(t, a) ?? 0) - F.r(t, a)));
  AS_DRESS[p.harness].shoulder(X, p);
  return { side, acc, R };
}

// ------------------------------------------------------------------ the helmet: a dome on the skull, open in front
function asHead() {   // the skull's wall by direction (its elevation e, its angle a from the front): the ears left out
  const J = joint('head'), eyes = ['eye_L', 'eye_R'].map(joint).filter(Boolean), H = HEIGHT, E = eyes.length ? eyes.reduce((x, y) => x.add(y), new V3()).multiplyScalar(1 / eyes.length) : J.clone().addScaledVector(UP, .06 * H).addScaledVector(FRONT, .05 * H);
  const S1 = new V3().crossVectors(UP, FRONT).normalize(), HEAD = ['Head', 'Jaw', 'Eye', 'eye', 'head', 'jaw'], far = .4 * H, own = (h) => h.face.a < SKIN_VERTS && skinOf(h, HEAD) > .35;
  const out = (o, d) => { const h = castAll(o.clone().addScaledVector(d, far), d.clone().negate(), far).find(own); return h ? far - h.distance : NaN; };
  const O = new V3(J.x, E.y + .028 * H, J.z), f = out(O, FRONT) || .06 * H, k = out(O, FRONT.clone().negate()) || .06 * H, C = new V3(J.x, E.y + .012 * H, J.z).addScaledVector(FRONT, (f - k) / 2);
  const dir = (e, a) => FRONT.clone().multiplyScalar(Math.cos(e) * Math.cos(a)).addScaledVector(S1, Math.cos(e) * Math.sin(a)).addScaledVector(UP, Math.sin(e)), D = knDeg;
  const e0 = D(-62), e1 = D(90), ne = 32, NA = 72, es = lin(e0, e1, ne), as = lin(0, TAU, NA + 1).slice(0, -1);
  let g = es.map((e) => as.map((a) => out(C, dir(e, a))));
  const wide = Math.max(...es.flatMap((e, i) => (e > D(32) ? g[i].map((r, j) => (Number.isNaN(r) ? 0 : r * Math.cos(e) * Math.abs(Math.sin(as[j])))) : [0])), .04 * H) * 1.05, md = median(g.flatMap((r, i) => (es[i] > D(10) ? r.filter((x) => !Number.isNaN(x)) : [])));
  g = fill(g.map((r, i) => r.map((x, j) => Math.min(x, wide / Math.max(1e-3, Math.cos(es[i]) * Math.abs(Math.sin(as[j]))), 1.45 * md))));
  g = g.map((r) => r.map((x, j) => Math.max(x, r[(NA - j) % NA])));   // (the two sides alike)
  let s = g; for (let q = 0; q < 6; q++) s = blur(s.map((r, i) => r.map((x, j) => Math.max(x, es[i] > D(-8) ? g[i][j] : .96 * g[i][j]))), 1);
  const pole = s.at(-1).reduce((x, y) => x + y, 0) / NA; s = s.map((r, i) => { const q = knStep(D(66), D(88), es[i]); return r.map((x) => x + (pole - x) * q); });
  const rg = knGrid(s.map((r) => [...r, r[0]]), e0, e1, 0, TAU), R = median(s.flat());
  const eyeUp = Math.asin(Math.min(.9, (E.y + .02 * H - C.y) / md));
  return { C, R, dir, E, S1, HEAD, D, eyeUp, rd: (e, a) => rg(e, ((a % TAU) + TAU) % TAU) };
}
function asHelmet(p) {
  const Q = asHead(), { C, R, dir, D, S1, HEAD } = Q, th = p.thickness * R, gap = p.gap * R, acc = new Acc(); acc.w = knWhole({ head: 1 });
  const F = { R, len: R, P: { faceAt: () => -1 }, r: (e, a) => Q.rd(e, a) + gap, pt: (e, a, r) => C.clone().addScaledVector(dir(e, a), r) };
  // along the crown: a from the brow (0) over the top to the nape, t across (radians of the skull)
  const M = { R, len: R, P: F.P, dirOf: (t, a) => FRONT.clone().multiplyScalar(Math.cos(a)).addScaledVector(UP, Math.sin(a)).multiplyScalar(Math.cos(t)).addScaledVector(S1, Math.sin(t)), pt: (t, a, r) => C.clone().addScaledVector(M.dirOf(t, a), r) };
  M.r = (t, a) => { const v = M.dirOf(t, a); return F.r(Math.asin(Math.max(-1, Math.min(1, v.y))), Math.atan2(v.dot(S1), v.dot(FRONT))); };
  const abs = (a) => Math.abs(knRel(a, 0)), X = { F, M, acc, R, th, D, C, brow: Q.eyeUp + D(6), plates: [], abs, Q };
  // the open face: the brow's edge in front, down beside the cheeks, the nape's behind
  X.face = (o = {}) => { const w = D(o.w ?? 52), c = D(o.cheek ?? -36), n = D(o.nape ?? -34), y = o.brow ?? X.brow; return (a) => { const q = abs(a); return y + (c - y) * knStep(w, w + D(17), q) + (n - c) * knStep(D(95), D(150), q); }; };
  X.dome = (lo, o = {}) => { X.lo = X.lo || lo; const q = knPlate(acc, F, { arc: [Math.PI, 3 * Math.PI, true], lo, hi: () => D(88.5), th, rw: MM(10), roll: { lo: MM(4), hi: 0 }, step: .008, ...o }); X.plates.push(q); return q; };
  X.lay = (e, a) => Math.max(0, ...X.plates.map((q) => (q.top(e, a) ?? 0) - F.r(e, a)));
  X.cheeks = (h, e1, e0, o = {}) => { for (const s2 of [-1, 1]) { const c = s2 * D(84); knPlate(acc, F, { arc: [c - D(h), c + D(h), false], lo: (a) => D(e0) + D(16) * Math.max(0, (X.abs(a) - D(84)) / D(h)), hi: (a) => D(e1) + D(10) * Math.max(0, (X.abs(a) - D(84)) / D(h)), th, off: () => 1.1 * th, rw: MM(7), step: .008, ...o }); } };
  X.crown = (h, a0, a1, o = {}) => knPlate(acc, M, { arc: [a0, a1, false], lo: () => -h / R, hi: () => h / R, th, rw: MM(6), off: () => 1.05 * th, step: .008, ...o });   // (a strip over the head from front to back)
  AS_DRESS[p.harness].head(X, p);
  // the skin the dome covers (and the ears, wherever they stand out): hidden; the face stays
  const mask = new Set(), v = new V3(), lo = X.lo;
  for (const o of charMeshes) {
    o.updateMatrixWorld(true); const P = o.geometry.attributes.position, [si, sw] = ownSkin(o), R0 = o.userData.restPos; if (!si) continue;
    for (let i = 0; i < P.count; i++) {
      let on = 0, tot = 0; for (let k = 0; k < 4; k++) { const x = sw.getComponent(i, k); tot += x; if (x > 0 && HEAD.some((w) => o.skeleton.bones[si.getComponent(i, k)].name.includes(w))) on += x; }
      if (tot <= 0 || on / tot < .5) continue;
      const q = R0 ? [R0[3 * i], R0[3 * i + 1], R0[3 * i + 2]] : [P.getX(i), P.getY(i), P.getZ(i)]; v.set(...q).applyMatrix4(o.matrixWorld).sub(C);
      const r = v.length(), e = Math.asin(Math.max(-1, Math.min(1, v.y / r))), a = Math.atan2(v.dot(S1), v.dot(FRONT));
      if (e > lo(a) + D(5) && (abs(a) > D(40) || r < F.r(e, a) + th)) mask.add(q.map((c) => Math.round(c * 1000)).join());
    }
  }
  return [{ side: 'C', acc, R, mask }];
}

// ------------------------------------------------------------------ the hand and the foot
function asGlove(side, p) {   // a leather glove on the hand, a cuff on the forearm, the set's plate on its back
  const H0 = handSkin(side); if (!H0) return null;
  const Rh = .08 * H0.size, gap = p.gap * Rh, th = Math.max(.02, p.thickness) * Rh * .9, H = gloveHand(H0, 1.5 * (gap + th)), acc = new Acc(), D = knDeg; H.side = side;
  acc.w = (q) => (q && q.direct) || knWhole({ [`hand_${side}`]: 1 })();
  shellOf(acc, H, H.tris.map((_, t) => t), gap, th, LEATHER, 'backing', (i) => ({ direct: H.w[i] }));
  const { limb } = limbOf('bracer', side), ta = 1 - Math.max(.05, p.cuff), W = knWall('kn_cuff' + side, limb, PIECES.bracer.foreign, { ...p, gap: .06 }, ta - .06, 1.1), tc = .035 * W.R, Bk = knHandBack(H, side), X = { side, acc, H, W, D, th, lift: gap + th, ta, tc, top: knAcross(limb, UP), Rh };
  if (Bk) { X.F = Bk.F; X.Bk = Bk; X.arc = Bk.arc; }
  X.hand = () => { acc.w = knWhole({ [`hand_${side}`]: 1 }); }; X.fore = () => { acc.w = weigher('limb', PB['forearm_' + side], .5); };
  X.cuff = (o = {}) => { X.fore(); return knPlate(acc, W, { arc: [0, TAU, true], lo: () => ta, hi: () => 1.06, th: tc, off: (t, a, x) => p.flare * .4 * W.R * (1 - x) ** 2, roll: { lo: MM(3), hi: MM(1.5) }, rw: MM(8), ...LEATH, rim: asRim({ hi: false }), ...o }); };
  X.back = (o = {}) => { if (!X.F) return null; X.hand(); return knPlate(acc, X.F, { arc: X.arc, lo: () => .06, hi: () => .92, th, dens: .7, off: () => X.lift + .4 * th, roll: { lo: MM(2), hi: MM(2), side: MM(2) }, rw: .14 * X.Bk.pitch, step: .16 * X.Bk.pitch, ...o }); };
  X.knuckles = (r, mat = PLATE, role = 'plate') => { if (X.F) { X.hand(); for (const x of X.Bk.xs) asSpike(acc, X.F.pt(1, x / X.F.R, X.F.r(1, x / X.F.R) + X.lift), H.back, H.along, 1.4 * r, r, .3, { mat, role }); } };
  AS_DRESS[p.harness].hand(X, p);
  return { side, acc, R: W.R, mask: H0.skinKeys };
}
function asBoot(side, p) {   // a boot: its upper over the last, bending at the toes, a shaft up the shin, a sole; the set's dress
  const top = p.boot_top ?? 2.2, Y = knLast(side, p, top + .1); if (!Y) return null;
  const { K, R, F, B, hA, sole, L } = Y, D = knDeg, acc = new Acc(), th = Y.th, toe = PB['toe_' + side] ? `toe_${side}` : `foot_${side}`;
  const mix = (l) => { const m = {}; for (const [k, x] of l) m[k] = (m[k] || 0) + x; return knWhole(m)(); };
  acc.w = (q) => { if (q >= 20) { const x = knStep(.9 * hA, 1.5 * hA, (q - 20) * HEIGHT); return mix([[`foot_${side}`, 1 - .92 * x], [`leg_${side}`, .92 * x]]); } const x = .85 * knStep(.6, .76, q); return mix(q >= 0 ? [[`foot_${side}`, 1 - x], [toe, x]] : [[`foot_${side}`, 1]]); };
  F.face = (u) => u; B.face = (z) => 20 + z / HEIGHT;   // (the weights by the place: along the foot, up the shin)
  const X = { ...Y, side, acc, F, B, D, th, L, top: top * hA, plates: [], sg: side === 'R' ? -1 : 1 };
  X.upper = (o = {}) => knPlate(acc, F, { arc: [.01, Math.PI - .01, false], lo: () => .2, hi: () => .996, th, roll: { lo: 0, hi: 0, side: MM(2) }, rw: MM(8), ...LEATH, ...o });
  X.shaft = (o = {}) => knPlate(acc, B, { arc: [0, TAU, true], lo: () => .7 * sole, hi: () => X.top, th, rw: MM(10), roll: { lo: 0, hi: MM(4) }, off: () => .6 * th, ...LEATH, rim: asRim({ lo: false }), ...o });
  X.cap = (u, o = {}) => knPlate(acc, F, { arc: [.01, Math.PI - .01, false], lo: (a) => u + .04 * Math.sin(a), hi: () => .998, th, off: () => 1.05 * th, roll: { lo: MM(3), hi: 0, side: MM(2) }, rw: MM(9), ...o });
  // a strap round the ankle or over the instep, with a buckle on the outer side
  X.strap = (z, w = MM(12)) => { const lay = 1.75 * th; knPlate(acc, B, { arc: [0, TAU, true], lo: () => z - w, hi: () => z + w, th: MM(STRAP_T), off: () => lay, roll: { lo: 0, hi: 0 }, rw: MM(3), mat: LEATHER, role: 'strap' });
    const a = Math.sign(Y.x.x * X.sg) > 0 ? D(100) : -D(100), sh = { dirAt: (t, q) => Y.dir(q), along: () => UP.clone(), axis: (t) => Y.J.clone().setY(Y.g0 + t), len: 1, face: (t) => B.face(t) }; buckle(acc, sh, z, a, B.r(z, a) + lay + MM(STRAP_T), .8 * w, MM(STRAP_T)); };
  X.shin = (h, z0, z1, o = {}) => knPlate(acc, B, { arc: [Math.PI - D(h), Math.PI + D(h), false], lo: () => z0, hi: () => z1, th, off: () => 1.7 * th, rw: MM(9), step: .009, ...o });
  AS_DRESS[p.harness].foot(X, p);
  knSole(acc, X, MM(5), 0);
  return { side, acc, R, mask: K.keys };
}

// ------------------------------------------------------------------ each set's dress
const AS_DRESS = {};
const asDark = (o = {}) => ({ ...LEATH, rim: asRim(), ...o });
AS_DRESS.banded = {   // bands of steel on leather, leather edges
  limb(X, p) {
    const { acc, F, th, m, D, lo, hi, way } = X, n = X.kind === 'greave' ? 5 : 4; X.tube(asDark());
    const edge = [];
    for (let k = n - 1; k >= 0; k--) { const f = (a, u) => lo(a) + .07 + u * (hi(a) - lo(a) - .14), q = knPlate(acc, F, { arc: [m - D(102), m + D(102), false], lo: (a) => f(a, k / n) - (k ? .035 : 0), hi: (a) => f(a, (k + 1) / n), th, dens: .8, rw: MM(7), roll: { lo: MM(1), hi: MM(3), side: MM(2) }, off: (t, a, x) => (1.1 + .75 * x) * th }); X.plates.push(q); edge.push(...[-94, 94].map((d) => { const a = m + D(d); return [f(a, (k + .55) / n), a]; })); }
    asStuds(acc, F, X.lay, edge, MM(4)); X.straps(2, { c: m + way * D(118), half: 34 });
  },
  body(X, p) {
    const { th, pit, tf } = X; X.vest(asDark()); const n = 9, a = p.t0, s = (tf - .05 - a) / n;
    for (let k = 0; k < n; k++) X.lame(a + k * s, a + (k + 1.18) * s, { off: (t, q, x) => (1.15 + .7 * (1 - x)) * th });
    X.shoulders(.15, TRIMMED); X.acc.w = knWhole({ spine1: 1 }); asLace(X.acc, X.F, 2.9 * th, p.t0 + .06, X.tn - .03, X.mid, MM(17), 7); X.buckles(2);
  },
  skirt(X) { X.waist({ rim: asRim() }); X.rows(5, { arc: (x) => [7 + 5 * x, 172 - 5 * x], plate: { rim: asRim({ lo: false, hi: false }) }, studs: 4 }); },
  shoulder(X) { X.lames(5, { plate: { rim: asRim({ lo: false, hi: false }) }, studs: 3 }); },
  head(X) { const { th, D } = X; X.dome(X.face(), { ...LEATH, rim: asRim() }); const lo = X.lo; for (let k = 0; k < 4; k++) { const e = lin(0, 1, 5); knPlate(X.acc, X.F, { arc: [Math.PI, 3 * Math.PI, true], lo: (a) => { const l = Math.max(lo(a) + D(6), X.brow + D(6) - D(26) * knStep(D(60), D(80), X.abs(a))); return l + e[k] * (D(84) - l) - (k ? D(2.5) : 0); }, hi: (a) => { const l = Math.max(lo(a) + D(6), X.brow + D(6) - D(26) * knStep(D(60), D(80), X.abs(a))); return l + e[k + 1] * (D(84) - l); }, th, off: (t, a, x) => (1.1 + .7 * (1 - x)) * th, rw: MM(7), roll: { lo: MM(3), hi: 0 }, step: .009 }); }
    X.crown(MM(17), X.brow - D(1), D(192), { ...TRIMMED, off: () => 2.6 * th }); asStuds(X.acc, X.M, () => 3.6 * th, lin(X.brow + D(6), D(184), 9).map((a) => [0, a]), MM(4.5)); },
  hand(X) { X.cuff(); X.back({ ...TRIMMED }); },
  foot(X) { X.upper(); X.shaft(); X.cap(.76, TRIMMED); X.strap(.92 * X.hA); X.strap(1.6 * X.hA); },
};
AS_DRESS.hide = {   // plain thick leather: raised edges, side buckles, riveted panels
  limb(X) { const { acc, F, m, D } = X; X.tube({ rim: asRim() }); X.front(48, { rim: asRim(), off: () => 1.02 * X.th }); asStuds(acc, F, X.lay, [-1, 1].flatMap((s) => lin(.16, .84, 5).map((u) => { const a = m + s * D(43); return [X.at(u, a), a]; })), MM(4)); X.straps(2); },
  body(X, p) { const { th, D, mid } = X; X.vest({ rim: asRim() }); X.shoulders(.15, { mat: PLATE, role: 'plate' }); X.buckles(2); },
  skirt(X) { X.waist({ rim: asRim() }); for (const [f, r, d] of [[9, 92, 0], [78, 171, 1]]) X.rows(1, { arc: () => [f, r], lift: (1.2 - d) * X.th, edge: (u) => .1 * Math.abs(2 * u - 1) ** 3, plate: { rim: asRim({ hi: false }), dens: 1 }, studs: 5 }); },
  shoulder(X) { X.lames(3, { plate: { rim: asRim({ lo: false }) }, studs: 4 }); },
  head(X) { const { D, th } = X; X.dome(X.face(), { rim: asRim() }); knPlate(X.acc, X.F, { arc: [Math.PI, 3 * Math.PI, true], lo: (a) => Math.max(X.lo(a), X.brow) , hi: () => X.brow + D(15), th, off: () => 1.05 * th, rw: MM(6), ...TRIMMED }); X.crown(MM(16), X.brow + D(12), D(170), TRIMMED); rivet(X.acc, asPt(X.F, X.brow + D(8), 0, 2.1 * th), X.Q.dir(X.brow, 0), MM(11), DETAIL, 'rivet', -1); asStuds(X.acc, X.F, () => 2.1 * th, lin(20, 340, 13).map((a) => [X.brow + D(7.5), D(a)]), MM(3.6)); },
  hand(X) { X.cuff(); X.back({ mat: PLATE, role: 'plate' }); },
  foot(X) { X.upper(); X.shaft(); X.cap(.74, { mat: PLATE, role: 'plate' }); X.strap(1.05 * X.hA); X.strap(1.7 * X.hA); },
};
AS_DRESS.plate = {   // polished plates with a keel and flutes, brass buckles
  limb(X) { const { D, th, rel, m } = X; X.tube(); X.front(82, { off: (t, a) => 1.05 * th + 1.7 * th * Math.exp(-((rel(a) / D(7)) ** 2)) + .55 * th * Math.exp(-(((rel(a) - D(34)) / D(6)) ** 2)) + .55 * th * Math.exp(-(((rel(a) - D(56)) / D(6)) ** 2)), lo: (a) => X.lo(a) + .03 + .05 * rel(a) / D(82), lines: [{ at: 'lo', d: MM(26), w: MM(4), h: MM(1.8) }] }); X.straps(2, { half: 40 }); },
  body(X, p) { const { th, D, b, R } = X; X.vest({ soft: false, off: (t, a) => (.05 * R + 1.6 * th * Math.exp(-((b(a) / D(5)) ** 2))) * Math.max(0, Math.cos(b(a))) * knStep(X.tn, X.tn - .15, t), lines: [{ at: 'hi', d: MM(32), w: MM(5), h: MM(2.2) }] }); X.shoulders(.1, { mat: LEATHER, role: 'strap', th: MM(3) }); X.buckles(2); },
  skirt(X, p) { const { D, acc, F, mid, th, R, top, span } = X; X.waist(); for (const d of [1, -1]) X.flap(d, 15, .85, { ...LEATH, shape: asPoly([[0, 1], [1, 1]]), lift: 0, flat: true, th: .5 * th }); X.rows(4, { arc: (x) => [13 + 9 * x, 166 - 9 * x], lift: .4 * th, edge: (u, k, n) => (k === n - 1 ? .75 : .2) * (Math.max(0, 1 - u / .22) ** 2 + Math.max(0, 1 - (1 - u) / .22) ** 2), studs: 3 }); },
  shoulder(X) { X.lames(4, { dome: .14, plate: { lines: [{ at: 'hi', d: MM(20), w: MM(3), h: MM(1.4) }] } }); },
  head(X) { const { D, th, abs } = X; X.dome(X.face({ cheek: -44 }), { off: (e, a) => 1.5 * th * Math.exp(-((Math.min(abs(a), Math.PI - abs(a)) * Math.cos(e) / D(4)) ** 2)) }); knPlate(X.acc, X.F, { arc: [-D(76), D(76), false], lo: (a) => X.brow - D(2) - D(5) * (1 - abs(a) / D(76)), hi: (a) => X.brow + D(11), th, off: () => 1.4 * th, rw: MM(7) }); X.crown(MM(7), X.brow + D(14), D(186), { off: () => 1.6 * th }); asStuds(X.acc, X.F, () => 2.5 * th, [-70, 70].map((a) => [X.brow + D(4), D(a)]), MM(5)); },
  hand: null,   // (the knight's gauntlet)
  foot: null,   // (the knight's sabaton)
};
AS_DRESS.tech = {   // black composite panels over a dark suit, strips of light
  limb(X) { const { acc, F, D, m, th, R, sg, kind, way } = X; X.tube(LEATH); X.front(70, { lo: (a) => X.lo(a) + .03 + .14 * Math.max(0, X.rel(a) / D(70) - .4), hi: (a) => X.hi(a) - .04 - .16 * Math.max(0, X.rel(a) / D(70) - .35), off: (t, a) => 1.05 * th + .05 * R * Math.max(0, 1 - X.rel(a) / D(30)) }); X.front(34, { lo: (a) => X.at(.24, a) + .05 * X.rel(a) / D(34), hi: (a) => X.at(.78, a) - .08 * X.rel(a) / D(34), off: () => 2.2 * th + .05 * R });
    for (const s of [-1, 1]) asGlow(acc, F, { a0: m + s * D(48), a1: m + s * D(42), t0: X.at(.3, m), t1: X.at(.62, m), w: MM(3.2), lift: 2.2 * th }); for (const u of kind === 'greave' ? [.2, .4, .6, .8] : [.3, .66]) X.plates.push(knPlate(acc, F, { arc: [m + D(98), m + D(262), false], lo: (a) => X.at(u - .07, a), hi: (a) => X.at(u + .07, a), th, off: () => 1.05 * th, rw: MM(7), dens: .7 })); },
  body(X, p) { const { acc, F, D, mid, th, R, pit, tf, tn } = X, chest = knWhole({ spine2: .6, spine1: .4 }); X.vest(LEATH); X.shoulders(.14, LEATH); acc.w = chest;
    for (const s of [-1, 1]) { const row = (l) => (s > 0 ? l : [...l].reverse()).map(([a, t]) => [mid + s * D(a), t]), seg = (A, B) => lin(0, 1, 13).map((x) => [A[0] + (B[0] - A[0]) * x, A[1] + (B[1] - A[1]) * x]);
      X.plates.push(knPlate(acc, F, { bot: row([...seg([4, pit - .2], [40, pit - .06]), ...seg([40, pit - .06], [78, pit - .04]).slice(1)]), top: row(seg([4, tn - .05], [180 / Math.PI * X.arm(tf - .1, 1) - 6, tf - .1])), th: 1.2 * th, off: (t, a) => 1.1 * th + .05 * R * Math.exp(-(((t - pit) / .1) ** 2)), rw: MM(9) }));
      acc.w = knWhole({ spine1: .6, spine: .4 }); for (const [k, u] of [0, .1].entries()) X.plates.push(knPlate(acc, F, { arc: [mid + s * D(s > 0 ? 24 : 92), mid + s * D(s > 0 ? 92 : 24), false], lo: () => p.t0 + .03 + u, hi: (a) => p.t0 + .115 + u + .02 * X.b(a), th, off: () => (1.1 + .4 * k) * th, dens: .7, rw: MM(8) })); acc.w = chest;
      asGlow(acc, F, { a0: mid + s * D(52), a1: mid + s * D(24), t0: pit - .085, t1: pit - .16, w: MM(3.4), lift: 1.1 * th }); }
    acc.w = knWhole({ spine1: .7, spine: .3 }); asBlade(acc, F, { a0: mid, t0: pit - .1, t1: p.t0 - .04, w: D(18) * R, th: 1.2 * th, lift: 1.9 * th, dome: .03 * R, n: 11, rim: asRim(), shape: asPoly([[0, .55], [.1, .95], [.45, 1], [.9, .45], [1, .3]]) });
    for (const [k, t] of lin(p.t0 + .06, tf - .16, 5).entries()) X.lame(t, t + .13, { only: -1, open: D(5), off: (y, a, x) => (1.1 + .5 * (1 - x)) * th }); acc.w = knWhole({ spine2: 1 }); asGlow(acc, F, { a0: mid + Math.PI, t0: p.t0 + .1, t1: tf - .1, w: MM(3.4), lift: 1.1 * th }); X.collar(.05); X.buckles(1); },
  skirt(X) { const { th, D, acc, F, mid, top, span } = X; X.waist({ mat: PLATE, role: 'plate' }); X.rows(2, { arc: (x) => [30 + 6 * x, 150 - 6 * x], lift: .4 * th, edge: (u, k) => (k ? .55 : .15) * Math.abs(2 * u - .7) }); X.flap(1, 17, .95, { shape: asPoly([[0, .9], [.35, 1], [1, .3]]), lift: 1.2 * th, dome: .02 * X.R }); X.flap(-1, 16, .7, { shape: asPoly([[0, 1], [.5, .9], [1, .35]]) }); acc.w = knWhole({ hips: 1 }); asGlow(acc, F, { a0: mid, t0: top - .3 * span, t1: top - .62 * span, w: MM(3.4), lift: 2.4 * th + .02 * X.R }); },
  shoulder(X) { const { acc, F, th, D, up } = X; X.lames(2, { cap: .62, dome: .07, edge: (x, k) => -.12 * Math.abs(x) + (k ? 0 : .05) }); acc.w = X.share(0); for (const s of [-1, 1]) asGlow(acc, F, { a0: up + s * D(30), a1: up + s * D(52), t0: -.02, t1: .04, w: MM(3.2), lift: X.lay(.01, up + s * D(40)) - .3 * th }); },
  head(X) { const { acc, F, th, D, brow } = X; X.dome(X.face({ w: 50, cheek: -46 })); X.crown(MM(26), brow + D(4), D(176), { off: () => 1.6 * th }); X.crown(MM(12), brow + D(12), D(150), { off: () => 2.7 * th }); knPlate(acc, F, { arc: [-D(80), D(80), false], lo: (a) => brow - D(3) + D(7) * X.abs(a) / D(80), hi: () => brow + D(12), th, off: () => 1.9 * th, rw: MM(7) }); X.cheeks(19, -8, -44, {}); for (const s of [-1, 1]) asGlow(acc, F, { a0: s * D(30), a1: s * D(30), t0: brow + D(3), t1: brow + D(6.5), w: MM(17), lift: 2.7 * th }); },
  hand(X) { X.cuff({ mat: PLATE, role: 'plate', rim: null }); X.back(); X.back({ lo: () => .3, hi: () => .72, off: () => X.lift + 1.6 * X.th }); X.knuckles(MM(5)); },
  foot(X) { X.upper(); X.shaft({ rim: null }); X.cap(.7, {}); X.shin(62, 1.25 * X.hA, .98 * X.top); X.shin(34, 1.45 * X.hA, .86 * X.top, { off: () => 2.8 * X.th }); X.strap(1.08 * X.hA); asShinGlow(X); },
};
const asShinGlow = (X) => asGlow(X.acc, X.B, { a0: Math.PI, t0: 1.55 * X.hA, t1: .8 * X.top, w: MM(3), lift: 3.8 * X.th });
AS_DRESS.studded = {   // dark leather sown with studs, riveted bands along the edges
  limb(X) { const { acc, F, m, D } = X; X.tube({ rim: asRim() }); for (const [c, h] of [[0, 13], [-46, 10], [46, 10]]) X.plates.push(knPlate(acc, F, { arc: [m + D(c - h), m + D(c + h), false], lo: (a) => X.at(.1, a), hi: (a) => X.at(.9, a), th: .8 * X.th, off: () => 1.02 * X.th, rw: MM(5), ...TRIMMED })); asStuds(acc, F, X.lay, [0, -46, 46].flatMap((c) => lin(.17, .83, 6).map((u) => { const a = m + D(c); return [X.at(u, a), a]; })), MM(4.6)); X.straps(2); },
  body(X, p) { const { acc, F, D, mid, th, tn, tf, tb, pit } = X; X.vest({ rim: asRim(), rw: MM(20) }); X.shoulders(.15, TRIMMED); acc.w = weigher('torso', PB.spine1 || PB.spine2 || PB.spine, .45); const at = [];
    for (const d of [1, -1]) { const c = d > 0 ? mid : mid + Math.PI; for (let k = 0, t = p.t0 + .16; t < (d > 0 ? tf : tb) - .05; k++, t += .078) for (let q = k % 2 ? 7.5 : 15; q < 80; q += 15) for (const s of [-1, 1]) if (D(q) < X.arm(t, d) - D(9) && D(q) > X.neck(t, d) + D(X.neck(t, d) ? 9 : 0)) at.push([t, c + s * D(q)]); }
    asStuds(acc, F, X.lay, at, MM(5)); X.buckles(2); },
  skirt(X) { X.waist({ rim: asRim() }); X.flap(1, 12, .8, { rim: asRim(), shape: asPoly([[0, 1], [1, .95]]), lift: -.2 * X.th }); X.rows(4, { arc: (x) => [13 + 5 * x, 173], plate: { rim: asRim({ hi: false }) }, studs: 6, studR: 4.4 }); },
  shoulder(X) { X.lames(4, { plate: { rim: asRim({ lo: false }) }, studs: 6, studR: 4.6 }); },
  head(X) { const { D, th, acc, F, brow } = X; X.dome(X.face(), { rim: asRim(), rw: MM(15) }); X.crown(MM(15), brow + D(2), D(186), TRIMMED); asStuds(acc, X.M, () => 2.1 * th, lin(brow + D(8), D(180), 10).map((a) => [0, a]), MM(4.6)); asStuds(acc, F, () => 1.05 * th, [30, 50].flatMap((e) => lin(0, 360, e === 30 ? 15 : 11).slice(1, -1).filter((a) => Math.abs(a - 180) > 12).map((a) => [brow + D(e - 12), D(a)])), MM(4.4)); },
  hand(X) { X.cuff(); const q = X.back(TRIMMED); if (q) asStuds(X.acc, X.F, () => X.lift + 1.4 * X.th, lin(X.arc[0], X.arc[1], 6).slice(1, -1).flatMap((a) => [.35, .65].map((t) => [t, a])), MM(3)); },
  foot(X) { X.upper(); X.shaft(); X.cap(.76, TRIMMED); X.strap(1 * X.hA); X.strap(1.65 * X.hA); asStuds(X.acc, X.B, () => 1.6 * X.th, lin(-150, 150, 11).map((a) => [X.top - MM(20), X.D(a)]), MM(4)); },
};
AS_DRESS.demon = {   // dark red plates like ribs, seams stitched with steel, horns, a glow in the slits
  limb(X) { const { acc, F, D, m, th, R, L, limb, way, kind } = X, pk = kind === 'cuisse' ? .02 : .1; X.tube(LEATH);
    for (const s of [-1, 1]) X.plates.push(knPlate(acc, F, { arc: s > 0 ? [m + D(5), m + D(88), false] : [m - D(88), m - D(5), false], lo: (a) => X.at(.1, a) - pk * Math.max(0, 1 - Math.abs(X.rel(a) - D(52)) / D(30)) ** 1.2, hi: (a) => X.at(.93, a) - .2 * (X.rel(a) / D(88)) ** 2, th: 1.15 * th, off: (t, a) => 1.05 * th + .06 * R * Math.exp(-(((X.rel(a) - D(40)) / D(22)) ** 2)), rw: MM(9) }));
    if (kind === 'cuisse') asStitch(acc, F, X.lay, lin(X.at(.2, m), X.at(.85, m), 7), () => m, MM(13)); else { asGlow(acc, F, { a0: m, t0: X.at(.25, m), t1: X.at(.8, m), w: MM(4.5), lift: 1.05 * th }); asStitch(acc, F, X.lay, lin(X.at(.3, m), X.at(.85, m), 4), () => m, MM(13)); }
    if (kind === 'bracer') for (const u of [.3, .55]) asSpike(acc, asPt(F, X.at(u, m), m + D(38), X.lay(X.at(u, m), m + D(38))), limb.out(m + D(38)), limb.u.clone().negate(), .42 * R, .1 * R, .6); X.straps(2); },
  body(X, p) { const { acc, F, D, mid, th, R, tn, tf, pit, half } = X; X.vest(LEATH); X.shoulders(.14, LEATH); const n = 5, a0 = p.t0 + .16, st = (tf - .08 - a0) / n;
    for (const d of [1, -1]) { const c = d > 0 ? mid : mid + Math.PI; for (let k = 0; k < n; k++) { const t = a0 + k * st, w = Math.min(X.arm(t + st, d), D(86)) - D(9), i = Math.max(D(4), X.neck(t + st, d) + (X.neck(t + st, d) ? D(8) : 0)); if (w - i < D(9)) continue; acc.w = knWhole(asTrunk(t + .5 * st)); for (const s of [-1, 1]) { const u = (a) => Math.min(1, Math.max(0, (Math.abs(knRel(a, c)) - i) / (w - i))); X.plates.push(knPlate(acc, F, { arc: [c + s * (s > 0 ? i : w), c + s * (s > 0 ? w : i), false], lo: (a) => t - .1 * st + .5 * st * u(a) ** 1.3, hi: (a) => t + st * (.98 - .12 * u(a) + .2 * u(a) ** 1.3), th, dens: .8, rw: MM(8), off: (y, a, x) => 1.1 * th + .045 * R * Math.sin(Math.PI * Math.min(1, Math.max(0, x))) })); } } acc.w = knWhole({ spine1: 1 }); asStitch(acc, F, (t, a) => X.lay(t, a) ?? th, lin(a0 + .03, (d > 0 ? tn : tf) - .06, 9), () => c, MM(15)); }
    X.band(p.t0 + .02, p.t0 + .12, {}); X.collar(.045); X.buckles(1); },
  skirt(X) { const { th, D, R } = X; X.waist(); X.rows(3, { arc: (x) => [17 + 5 * x, 163 - 5 * x], lift: .3 * th, edge: (u, k, n) => -(k === n - 1 ? .55 : .25) * Math.abs(((u * 3) % 1) * 2 - 1) + .3 }); X.flap(1, 15, 1.25, { th: 1.2 * th, vein: 1.2 * th, dome: .03 * R, curl: .05 * R, shape: asPoly([[0, .85], [.35, 1], [1, .04]]), lift: th }); X.flap(-1, 17, 1.05, { th: 1.2 * th, vein: 1.2 * th, dome: .03 * R, shape: asPoly([[0, .9], [.45, 1], [1, .04]]), lift: th }); },
  shoulder(X, p) { const { acc, F, D, up, R, limb, th } = X; X.lames(3, { dome: .14, edge: (x, k) => .1 * Math.max(0, 1 - Math.abs(x) / .4) + .05 * Math.max(0, 1 - Math.abs(Math.abs(x) - .62) / .2) }); acc.w = X.share(0); const t = p.t0 + .22 * (p.t1 - p.t0); for (const [a, l] of [[-46, .62], [-22, .85], [2, 1], [27, .85], [50, .6]]) asSpike(acc, asPt(F, t, up + D(a), X.lay(t, up + D(a)) - .4 * th), limb.out(up + D(a)), limb.u.clone().negate(), 1.35 * R * l, .17 * R * (.7 + .3 * l), .45); },
  head(X) { const { acc, F, M, D, brow, R, th } = X; X.dome(X.face({ w: 50, cheek: -46 })); knPlate(acc, F, { arc: [-D(84), D(84), false], lo: (a) => brow - D(3) - D(7) * Math.max(0, 1 - X.abs(a) / D(16)), hi: (a) => brow + D(9) + D(13) * Math.max(0, 1 - Math.abs(X.abs(a) - D(44)) / D(18)), th, off: () => 1.3 * th, rw: MM(7) }); X.cheeks(19, -4, -46, {}); X.crown(MM(9), brow + D(8), D(178), { off: () => 1.5 * th }); for (const [a, l] of [[64, .55], [92, .75], [120, .55]]) asSpike(acc, M.pt(0, D(a), M.r(0, D(a)) + 1.6 * th), M.dirOf(0, D(a)), M.dirOf(0, D(a) + Math.PI / 2), .8 * R * l, .1 * R, .5); for (const s of [-1, 1]) asSpike(acc, asPt(F, brow + D(20), s * D(48), th), X.Q.dir(brow + D(35), s * D(62)), UP, .62 * R, .11 * R, .7); },
  hand(X) { X.cuff(); X.back(); X.back({ lo: () => .1, hi: () => .5, off: () => X.lift + 1.6 * X.th }); X.knuckles(MM(6)); },
  foot(X) { X.upper(); X.shaft({ rim: null }); X.cap(.7, {}); knPlate(X.acc, X.F, { arc: [.3, Math.PI - .3, false], lo: () => .42, hi: (a) => .7 + .04 * Math.sin(a), th: X.th, off: () => 1.6 * X.th, rw: MM(8) }); X.shin(58, 1.3 * X.hA, X.top, { hi: (a) => X.top * (.9 + .16 * Math.max(0, 1 - Math.abs(knRel(a, Math.PI)) / X.D(40))) }); X.strap(1.02 * X.hA); X.strap(1.35 * X.hA); },
};
// leaves: rows of them laid like tiles; thorn: the same on dark plates, with spikes
const asLeafDress = (spikes) => ({
  limb(X) { const { acc, F, D, m, th, R, limb, kind, outA, way } = X, bl = { th, dome: .05 * R, vein: .9 * th, rim: asRim(), curl: .05 * R }; X.tube(LEATH);
    if (kind === 'cuisse') { for (const s of [-1, 1]) asBlade(acc, F, { ...bl, a0: m + s * D(62), a1: m + s * D(48), t0: X.at(.08, m), t1: X.at(.86, m), w: .62 * R, lift: 1.05 * th }); asBlade(acc, F, { ...bl, a0: m, t0: X.at(.03, m), t1: X.at(1, m), w: .92 * R, lift: 2.2 * th, vein: 1.6 * th, n: 11 }); } else for (let k = 3; k >= 0; k--) for (const c of k % 2 ? [-66, -22, 22, 66] : [-88, -44, 0, 44, 88]) asBlade(acc, F, { ...bl, a0: m + D(c), t0: X.at(.02 + .2 * k, m + D(c)), t1: X.at(Math.min(1, .4 + .2 * k), m + D(c)), w: .46 * R, lift: (1.05 + .5 * (3 - k)) * th });
    if (spikes) for (const [u, l] of [[.2, .8], [.45, 1], [.7, .75]].slice(kind === 'cuisse' ? 1 : 0)) { const a = kind === 'bracer' ? m : m + way * D(66), t = X.at(u, a); asSpike(acc, asPt(F, t, a, 2.4 * th), limb.out(a), limb.u.clone().negate(), .62 * R * l, .1 * R, .6); } X.straps(2, { half: 38 }); },
  body(X, p) { const { acc, F, D, mid, th, R, tf, tb, pit } = X; X.vest({ ...LEATH, rim: asRim() }); X.shoulders(.15, LEATH); const st = .15;
    for (const d of [1, -1]) { const c = d > 0 ? mid : mid + Math.PI, ts = []; for (let t = p.t0 + .15; t < (d > 0 ? tf : tb) + .03; t += st) ts.push(t);
      ts.forEach((t, i) => { acc.w = knWhole(asTrunk(t - .06)); const fits = (q, t2) => { const lim = t2 <= pit ? D(102) : X.arm(Math.min(t2, tf), d) - D(3), nk = X.neck(t2 - .03, d); return D(q) <= lim && D(q) >= nk + (nk ? D(9) : 0); };
        for (const [q, w] of [[96, .4], [66, .42], [34, .44], [0, .5]]) for (const s of q ? [-1, 1] : [1]) { if (!fits(q, t)) continue; const sh = i + 1 < ts.length && fits(q, ts[i + 1]) ? AS_LEAF : asPoly([[0, .06], [.22, .75], [.5, 1], [.8, .55], [1, .03]]);
          asBlade(acc, F, { a0: c + s * D(q), a1: c + s * D(q ? q + 9 : 0), t0: t, t1: t - (q ? 1.7 : 1.95) * st, w: w * R, th, lift: (q ? 1.05 : 1.9) * th, curl: .05 * R, dome: .03 * R, vein: (q ? 1 : 1.8) * th, rim: asRim(), shape: sh }); } }); } X.buckles(1); },
  skirt(X) { const { top, span } = X, l = spikes ? 1.15 : 1; X.leaves([{ n: 9, ph: .5, t: top - .34 * span, len: .7 * span * l, w: .42 }, { n: 9, t: top - .1 * span, len: .62 * span * l, w: .42, lift: 1.1 }, { n: 10, ph: .5, t: top + .04 * span, len: .46 * span, w: .38, lift: 2.2 }], {}); for (const d of [1, -1]) X.flap(d, 24, 1.12 * l, { shape: AS_LEAF, n: 9, lift: 3.4 * X.th, vein: 1.8 * X.th, dome: .04 * X.R, curl: .05 * X.R, rim: asRim() }); X.waist({ rim: asRim(), lift: 5.2 }); },
  shoulder(X, p) { const { acc, F, D, up, R, th, limb } = X, span = p.t1 - p.t0; X.lames(2, { cap: .6, plate: LEATH }); [[.62, 6, .9], [.4, 5, .6], [.18, 6, .3], [-.02, 5, 0]].forEach(([u, n, x], k) => { acc.w = X.share(x); for (const c of lin(n > 5 ? -92 : -74, n > 5 ? 92 : 74, n)) { const a = up + D(c), t = p.t0 + u * span; asBlade(acc, F, { a0: a, t0: t, t1: t + .5 * span, w: .42 * R, th, lift: X.lay(t + .2 * span, a) + (.35 + .55 * k) * th, dome: .04 * R, curl: .03 * R, vein: .9 * th, rim: asRim() }); } });
    if (spikes) { acc.w = X.share(.1); for (const [c, l] of [[-34, .75], [0, 1], [34, .75]]) { const a = up + D(c), t = p.t0 + .3 * span; asSpike(acc, asPt(F, t, a, X.lay(t, a) + th), limb.out(a), limb.u.clone().negate(), 1.75 * R * l, .2 * R, .5); } } },
  head(X) { const { acc, F, M, D, brow, R, th, abs } = X, bl = { th, dome: .05 * R, vein: .9 * th, rim: asRim() }; X.dome(X.face({ cheek: -42 }), { rim: asRim() });
    for (const [e, len, n, l] of [[30, 58, 7, 0], [56, 46, 6, .9]]) for (let i = 0; i < n; i++) { const a = Math.PI + (i - (n - 1) / 2) * D(e === 30 ? 34 : 44); if (abs(a) < D(60)) continue; asBlade(acc, F, { ...bl, a0: a, t0: brow + D(e - 6), t1: brow + D(e - 6 - len), w: .42 * R, lift: (1.05 + l) * th, curl: .06 * R }); }
    asBlade(acc, F, { ...bl, a0: 0, t0: brow + D(52), t1: brow - D(12), w: .36 * R, lift: 1.1 * th, vein: 1.6 * th }); for (const s of [-1, 1]) asBlade(acc, F, { ...bl, a0: s * D(50), a1: s * D(26), t0: brow + D(46), t1: brow - D(3), w: .3 * R, lift: 1.05 * th });
    if (spikes) for (const c of [-60, -36, -13, 13, 36, 60]) asSpike(acc, asPt(F, brow + D(22), D(c), 1.6 * th), X.Q.dir(brow + D(48), D(c)), UP, .62 * R * (1 - .3 * Math.abs(c) / 60), .085 * R, .7); },
  hand(X) { X.cuff(); if (!X.F) return; X.hand(); for (const [t, l] of [[.42, 0], [.02, 1]]) for (const c of l ? [0] : [-.5, .5]) asBlade(X.acc, X.F, { a0: c * X.arc[1], t0: t, t1: t + .62, w: .5 * X.F.R, th: X.th, lift: X.lift + l * 1.1 * X.th, vein: .8 * X.th, rim: asRim(), n: 6 }); if (spikes) X.knuckles(MM(5)); },
  foot(X) { const { acc, F, B, D, hA, th } = X; X.upper(); X.shaft(); for (const [u, l] of [[.5, 0], [.32, 1]]) asBlade(acc, F, { a0: Math.PI / 2, t0: u, t1: u + .42, w: .62 * X.R, th, lift: (1.1 + l) * th, vein: th, dome: .04 * X.R, rim: asRim() }); for (const c of [-52, 0, 52]) asBlade(acc, B, { a0: Math.PI + D(c), t0: X.top, t1: 1.1 * hA, w: .5 * X.R, th, lift: (c ? 1.7 : 2.7) * th, vein: th, rim: asRim() }); X.strap(.98 * hA); if (spikes) for (const s of [-1, 1]) asSpike(acc, asPt(B, .8 * X.top, s * D(95), 1.6 * th), X.dir(s * D(95)), UP, .5 * X.R, .07 * X.R, .7); },
});
AS_DRESS.leaf = asLeafDress(false); AS_DRESS.thorn = asLeafDress(true);
AS_DRESS.leaf.belt = (X) => { knDisc(X.acc, X.C, X.N, X.E, X.U, 1.25 * X.w, 1.25 * X.w, MM(3), MM(3)); X.petals(8, 1.12 * X.w); };
AS_DRESS.thorn.belt = (X) => { X.petals(6, 1.9 * X.w, { w: .5 * X.w }); for (const s of [-1, 1]) asSpike(X.acc, X.C.clone().addScaledVector(X.E, s * X.w * .9), X.E.clone().multiplyScalar(s), X.N, 1.1 * X.w, .24 * X.w, .3); };
AS_DRESS.demon.belt = (X) => { const w = X.w; X.ring(.85 * w, -.75 * w); X.ring(.85 * w, .75 * w); X.petals(4, .95 * w, { lift: MM(5), w: .34 * w }); for (const s of [-1, 1]) X.bar(s * 2.5 * w, 0, .45 * w, .95 * w, .8, PLATE, 'plate'); X.studs(12); };
AS_DRESS.studded.belt = (X) => { AS_BUCKLE(X); X.studs(18, .5); X.studs(18, -.5); };
AS_DRESS.tech.belt = (X) => { const w = X.w; X.bar(0, 0, 1.25 * w, 1.05 * w, 1, PLATE, 'plate'); X.frame(1.25 * w, 1.05 * w); X.bar(0, 0, .8 * w, .2 * w, 2, GLOW, 'glow'); for (const a of [40, 70, 290, 320]) { const c = X.mid + X.D(a), t = X.at; box(X.acc, asPt(X.F, t, c, X.lay(t, c) + MM(7)), [new V3().crossVectors(X.U, X.F.limb.out(c)).normalize(), X.U, X.F.limb.out(c)], .75 * w, .85 * w, MM(8), PLATE, 'plate', -1); } };
AS_DRESS.mail = { hand(X) { X.cuff(); }, foot(X) { X.upper(); X.shaft(); X.cap(.78, TRIMMED); X.strap(1.02 * X.hA); } };
AS_DRESS.future = {   // polished shells, dark joints between them, small lights
  limb(X) { const { acc, F, D, m, th, R, kind, outA, way, rel } = X, dip = (a, c, w) => Math.exp(-(((a - D(c)) / D(w)) ** 2)); X.tube(LEATH);
    const tall = kind === 'cuisse' ? (a) => X.lo(a) + .02 + .34 * Math.max(0, Math.cos(knRel(a, outA) + Math.PI)) ** 1.5 : (a) => X.at(.04, a);
    X.front(kind === 'bracer' ? 128 : 116, { lo: tall, hi: (a) => X.at(.97, a) + (kind === 'greave' ? .035 * Math.max(0, 1 - rel(a) / D(40)) : 0), off: (t, a) => 1.05 * th + .05 * R * Math.cos(Math.min(D(90), rel(a))) - .8 * th * (dip(rel(a), 38, 3.4) + dip(rel(a), 78, 3)), rw: MM(9) });
    if (kind !== 'bracer') X.front(30, { lo: (a) => X.at(.14, a) + .07 * rel(a) / D(30), hi: (a) => X.at(.8, a) - .22 * rel(a) / D(30), off: () => 2.1 * th + .05 * R }); for (const [s, c] of kind === 'bracer' ? [[1, 26]] : [[-1, 54], [1, 54]]) asGlow(acc, F, { a0: m + s * D(c), t0: X.at(.42, m), t1: X.at(.6, m), w: MM(3.6), lift: 2.1 * th + .03 * R }); X.straps(1, { half: 60 }); },
  body(X, p) { const { acc, F, D, mid, th, R, pit, tf, tn, b } = X; X.vest(LEATH); X.shoulders(.14, { mat: PLATE, role: 'plate' }); acc.w = knWhole({ spine2: .6, spine1: .4 }); const g = (t, a) => .13 * R * Math.max(0, Math.cos(b(a))) ** .8 * Math.sin(Math.PI * Math.min(1, Math.max(0, (t - pit + .2) / (tf - pit + .26))));
    const eps = MM(6) / R, low = pit - .16, ar = (t) => Math.min(X.arm(t, 1), D(94)) - eps, s0 = lin(0, 1, 11), arm = s0.map((x) => { const t = low + .02 + x * (tf - .03 - low); return [ar(t), t]; }), neck = s0.map((x) => { const t = tf - .03 - x * (tf - .03 - tn); return [X.neck(t, 1) + (x < 1 ? eps : 0), t]; }), half0 = [...arm, ...neck.slice(1)];
    X.plates.push(knPlate(acc, F, { bot: lin(mid - ar(low), mid + ar(low), 60).map((a) => [a, low - .05 * Math.max(0, Math.cos(b(a))) ** 2]), top: [...half0.map(([x, t]) => [mid - x, t]), ...half0.slice(0, -1).reverse().map(([x, t]) => [mid + x, t])], th: 1.2 * th, off: (t, a) => 1.2 * th + g(t, a), roll: { lo: MM(4), hi: MM(4), side: 0 }, rw: MM(12) }));
    for (let k = 3; k >= 0; k--) { const st = (low - .02 - p.t0) / 4, t = p.t0 + .01 + k * st; X.lame(t, t + 1.2 * st, { off: (y, a, x) => (1.1 + .5 * (1 - x)) * th, plate: { rw: MM(7) } }); }
    for (const t of lin(low - .05, X.tb - .2, 4)) X.lame(t, t + 1.25 * (X.tb - .15 - low) / 3, { only: -1, off: (y, a, x) => (1.1 + .6 * (1 - x)) * th }); acc.w = knWhole({ spine2: .6, spine1: .4 }); asBlade(acc, F, { a0: mid, t0: tn - .04, t1: low - .01, w: MM(9), flat: true, shape: () => 1, th: MM(3), lift: 0, mat: TRIM, role: 'trim', n: 9, ...{ dome: 0 } });
    for (const s of [-1, 1]) { asGlow(acc, F, { a0: mid + s * D(30), a1: mid + s * D(44), t0: pit + .06, t1: pit + .075, w: MM(9), lift: 2.5 * th + g(pit + .07, mid + s * D(37)) }); acc.w = knWhole({ spine: .6, spine1: .4 }); for (const u of [.09, .2]) asGlow(acc, F, { a0: mid + s * D(17), t0: p.t0 + u + .028, t1: p.t0 + u, w: MM(11), shape: asPoly([[0, .6], [.5, 1], [1, .6]]), lift: 2 * th }); acc.w = knWhole({ spine2: .6, spine1: .4 }); } X.collar(.075, { mat: PLATE, role: 'plate' }); },
  skirt(X) { const { acc, F, D, mid, th, R, top, span } = X; X.waist({ mat: PLATE, role: 'plate' }); X.rows(2, { arc: (x) => [38 + 8 * x, 142 - 8 * x], lift: .4 * th, edge: (u, k) => (k ? .8 : .2) * Math.abs(2 * u - 1) ** 1.6 }); X.flap(1, 21, 1.05, { shape: asPoly([[0, 1], [.25, 1], [1, .3]]), lift: 1.2 * th, dome: .04 * R, n: 11 }); X.flap(-1, 19, .8, { shape: asPoly([[0, 1], [1, .35]]), lift: .8 * th, dome: .03 * R }); acc.w = knWhole({ hips: 1 }); for (const u of [.24, .52]) asGlow(acc, F, { a0: mid, t0: top - u * span, t1: top - (u + .06) * span, w: MM(16), lift: 2.3 * th + .04 * R, shape: asPoly([[0, 1], [1, .7]]) }); },
  shoulder(X, p) { const { acc, F, D, up, th, R } = X; X.lames(2, { cap: .72, dome: .16, off: (t, a, v, k) => (k ? 0 : -1.1 * th * Math.exp(-(((v - .74) / .05) ** 2))) }); acc.w = X.share(0); for (const c of [-16, 16]) { const t = p.t0 + .42 * (p.t1 - p.t0); asGlow(acc, F, { a0: up + D(c), t0: t, t1: t + .03, w: MM(8), lift: X.lay(t, up + D(c)) - .5 * th }); } },
  head(X) { const { acc, F, D, brow, th, R, abs } = X; X.dome(X.face({ w: 58, cheek: -48, nape: -44 })); X.crown(MM(20), brow + D(10), D(170), { off: () => 1.5 * th }); X.crown(MM(9), brow + D(16), D(120), { ...TRIMMED, off: () => 2.6 * th }); knPlate(acc, F, { arc: [-D(86), D(86), false], lo: (a) => brow - D(4) + D(5) * abs(a) / D(86), hi: () => brow + D(11), th, off: () => 1.8 * th, rw: MM(7) }); X.cheeks(19, -14, -50, {});
    for (const s of [-1, 1]) { const N = X.Q.dir(-D(8), s * Math.PI / 2), c = asPt(F, -D(8), s * Math.PI / 2, 1.2 * th); knDisc(acc, c, N, UP.clone(), new V3().crossVectors(N, UP), .36 * R, .36 * R, .08 * R, th); } asGlow(acc, F, { a0: 0, t0: brow + D(1), t1: brow + D(5), w: .5 * R, lift: 2.6 * th, n: 3 }); },
  hand(X) { AS_DRESS.tech.hand(X); },
  foot(X) { X.upper({ mat: PLATE, role: 'plate' }); X.shaft({ rim: null }); X.cap(.68, {}); X.shin(80, 1.2 * X.hA, X.top); X.shin(36, 1.4 * X.hA, .9 * X.top, { off: () => 2.8 * X.th }); X.strap(1.02 * X.hA, MM(16)); asShinGlow(X); },
};

// ------------------------------------------------------------------ mail: a garment (the user: «кольчуга тут цельная кираса+руки»)
function asChausses(p) {   // leggings of mail on the legs, from the waist down to the ankles, a leather garter under each knee
  const { limb: tl } = limbOf('cuirass', 'C'), fr = angAt(tl, FRONT), Un = (p.cell || 5) / 1000 * HEIGHT * 8, axis = {};
  for (const s of 'LR') if (joint('upleg_' + s) && joint('foot_' + s)) axis[s] = new Limb(joint('upleg_' + s), joint('foot_' + s));
  const keep = (v, part) => part !== 'torso' || torsoT(v) < .13; keep.key = 'as_chausses';
  const uvAt = (q, w, chart) => { let k = 0; if (w) for (let j = 1; j < 4; j++) if (w[1][j] > w[1][k]) k = j; const sd = chart || (w && bodyPart(boneNames[w[0][k]]) !== 'torso' ? (q.x >= tl.a.x ? 'L' : 'R') : 'C'), leg = axis[sd], al = leg || tl;
    const d = q.clone().sub(al.a), t = d.dot(al.u); d.addScaledVector(al.u, -t); const a = al.angOf(d.normalize()), back = leg ? al.angOf(FRONT.clone().negate().addScaledVector(al.u, FRONT.dot(al.u)).normalize()) : fr + Math.PI; const r = (leg ? .042 : .1) * HEIGHT / Un; return [((a - back + 2 * TAU) % TAU) * r, t / Un, sd, TAU * r]; };
  const out = skinCloth({ ...p, relief: .2 }, ['torso', 'thigh', 'shin'], keep, { mat: MAIL, role: 'mail', uv: (q, n, i, Q) => uvAt(q, Q.w[i], null), over: true, rim: true });
  if (out[0]) { const acc = out[0].acc; splitSeams(acc, uvAt, MAIL); const on = asOn(acc); for (const s of 'LR') if (axis[s] && joint('leg_' + s)) { const al = axis[s], t = joint('leg_' + s).sub(al.a).dot(al.u) / al.len + .07; asBand(acc, lin(0, TAU, 41).map((a) => [-1, 0, 1].map((v) => on(al.axis(t + v * MM(8) / al.len).addScaledVector(al.out(a), .12 * HEIGHT), al.out(a).negate(), .12 * HEIGHT))), MM(3.5), LEATHER, 'strap'); } }
  return out;
}
// what a line meets of a piece from outside: the place, the way out, the weights there
function asOn(acc) {
  const g = accGeo([acc]), I = g.index.array;
  return (o, d, far) => { const h = castOn(g, o, d, far); if (!h) return null; const N = h.face.normal.clone(); if (N.dot(d) > 0) N.negate(); const i = h.face ? h.face.a : I[3 * h.faceIndex]; return { P: h.point.clone(), N, direct: [acc.bi.slice(4 * i, 4 * i + 4), acc.bw.slice(4 * i, 4 * i + 4)] }; };
}
// a band of leather over such places: rows along it, the places across it
function asBand(acc, rows, th, mat, role) {
  rows = rows.filter((r) => r.every(Boolean)); if (rows.length < 3) return;
  const was = acc.w, m = rows[0].length, len = [0]; for (let i = 1; i < rows.length; i++) len.push(len[i - 1] + rows[i][m >> 1].P.distanceTo(rows[i - 1][m >> 1].P));
  const wide = rows[0][0].P.distanceTo(rows[0][m - 1].P); acc.w = (q) => q.direct;
  const at = (i, j, s) => rows[i][j].P.clone().addScaledVector(rows[i][j].N, s ? th * (j && j < m - 1 ? 1 : .8) : MM(.3));
  const flip = rows[1][m >> 1].P.clone().sub(rows[0][m >> 1].P).cross(rows[0][m - 1].P.clone().sub(rows[0][0].P)).dot(rows[0][m >> 1].N) > 0, J = (j) => (flip ? m - 1 - j : j);
  knSheet(acc, rows.length, m, false, (i, j) => at(i, J(j), 0), (i, j) => at(i, J(j), 1), (i, j) => [j / (m - 1) * wide / LOOK.U, len[i] / LOOK.U], (i, j) => ({ direct: rows[i][J(j)].direct }), mat, role);
  acc.w = was;
}
// leather sewn over the edges of a mail shirt (loops of [outer, inner] vertices), w wide
function asMailEdge(acc, loops, w) {
  const at = (i) => new V3(acc.v[3 * i], acc.v[3 * i + 1], acc.v[3 * i + 2]), on = asOn(acc);
  for (const l of loops) {
    let M = l.map(([o, n]) => ({ P: at(o), N: at(o).sub(at(n)), T: at(o).distanceTo(at(n)), direct: [acc.bi.slice(4 * o, 4 * o + 4), acc.bw.slice(4 * o, 4 * o + 4)] }));
    M = M.filter((q, i) => q.P.distanceTo(M[(i + 1) % M.length].P) > MM(1.2)); const n = M.length; if (n < 8) continue;
    for (let it = 0; it < 4; it++) { const P = M.map((q, i) => q.P.clone().multiplyScalar(.5).addScaledVector(M[(i + n - 1) % n].P, .25).addScaledVector(M[(i + 1) % n].P, .25)), N = M.map((q, i) => q.N.clone().addScaledVector(M[(i + n - 1) % n].N, .5).addScaledVector(M[(i + 1) % n].N, .5)); M.forEach((q, i) => { q.P = P[i]; q.N = N[i]; }); }
    for (let it = 0; it < 3; it++) { for (const q of M) { const c = clearanceAt(bodyGeo, q.P); if (c && c.d < q.T + MM(2)) q.P.addScaledVector(c.n, q.T + MM(2) - c.d); } if (it < 2) { const P = M.map((q, i) => q.P.clone().multiplyScalar(.5).addScaledVector(M[(i + n - 1) % n].P, .25).addScaledVector(M[(i + 1) % n].P, .25)); M.forEach((q, i) => { q.P = P[i]; }); } }   // (off the skin: a brow came out through a hood's)
    const way = [1, -1].map((s) => { let k = 0; for (let i = 0; i < n; i += Math.max(1, n >> 4)) { const q = M[i], N = q.N.clone().normalize(), B = M[(i + 1) % n].P.clone().sub(M[(i + n - 1) % n].P).cross(N).normalize().multiplyScalar(s); if (on(q.P.clone().addScaledVector(B, w).addScaledVector(N, MM(12)), N.clone().negate(), MM(26))) k++; } return k; }), s = way[0] >= way[1] ? 1 : -1;
    const rows = [...M, M[0]].map((q, i0) => { const i = i0 % n, N = q.N.clone().normalize(), B = M[(i + 1) % n].P.clone().sub(M[(i + n - 1) % n].P).cross(N).normalize().multiplyScalar(s), pick = (x) => { const h = on(q.P.clone().addScaledVector(B, x).addScaledVector(N, MM(12)), N.clone().negate(), MM(26)); return { P: h ? h.P : q.P.clone().addScaledVector(B, x), N, direct: h ? h.direct : q.direct }; };
      const E = { P: q.P.clone().addScaledVector(B, -MM(2)).addScaledVector(N, -.5 * q.T), N: B.clone().negate(), direct: q.direct }, I = { P: q.P.clone().addScaledVector(N, -q.T).addScaledVector(B, .35 * w), N: N.clone().negate(), direct: q.direct };
      return [pick(w), pick(.5 * w), { P: q.P, N: N.clone().addScaledVector(B, -.5).normalize(), direct: q.direct }, E, I]; });
    asBand(acc, rows, MM(2.6), LEATHER, 'strap');
  }
}
// a mail shirt open in front: leather down both sides of the opening, straps with buckles across it
function asMailFront(acc, limb, t0, t1, n) {
  const on = asOn(acc), fr = limb.angOf(FRONT.clone().addScaledVector(limb.u, -FRONT.dot(limb.u)).normalize()), X = new V3().crossVectors(limb.u, limb.out(fr)).normalize(), at = (t, x) => on(limb.axis(t).addScaledVector(limb.out(fr), .3 * HEIGHT).addScaledVector(X, x), limb.out(fr).negate(), .3 * HEIGHT);
  for (const s of [-1, 1]) asBand(acc, lin(t0, t1, 40).map((t) => [2, 10, 18].map((x) => at(t, s * MM(x)))), MM(3), LEATHER, 'strap');
  const on2 = asOn(acc), at2 = (t, x) => on2(limb.axis(t).addScaledVector(limb.out(fr), .3 * HEIGHT).addScaledVector(X, x), limb.out(fr).negate(), .3 * HEIGHT);
  for (const t of lin(t0 + .5 * (t1 - t0) / n, t1 - .5 * (t1 - t0) / n, n)) {
    asBand(acc, lin(-46, 46, 15).map((x) => [-7, 0, 7].map((y) => at2(t + MM(y) / limb.len, MM(x)))), MM(3), LEATHER, 'strap'); const h = at2(t, MM(10)); if (!h) continue;
    const was = acc.w; acc.w = () => h.direct; const sh = { dirAt: () => h.N, along: () => limb.u.clone(), axis: () => h.P, len: limb.len, face: () => -1 }; buckle(acc, sh, t, 0, MM(3), MM(9) / limb.len, MM(3)); for (const x of [-40, 40]) { const q = at2(t, MM(x)); if (q) rivet(acc, q.P.clone().addScaledVector(q.N, MM(3)), q.N, MM(3.4), DETAIL, 'rivet', -1); } acc.w = was;
  }
}

// ------------------------------------------------------------------ the styles
const SET_FORM = {
  helmet: { gap: 7, thickness: 3.2 }, cuirass: { form: 'set', t0: 14, t1: 100, neckline: 8, point: 0, waist: .6, ridge: 0, straps: 2, thickness: 2.6, gap: 6, press_in: 25, limb_keep: 0, spaulders: 0, mail_under: false, anatomy: 0 },
  tassets: { t0: -44, t1: 21, plates: 4, flare: .3, straps: 0, gap: 7, thickness: 2.6, splits: 0, folds: 0 }, pauldron: { t0: -40, t1: 62, sector: 220, flare: 0, arm_share: .55, straps: 0, gap: 9, plates: 1, cap: 1 },
  bracer: { t0: 14, t1: 92, top_cut: 0, bottom_cut: 0, flare: 0, straps: 2 }, cuisse: { t0: 22, t1: 84, top_cut: 12, bottom_cut: 0, flare: 0, straps: 2 }, greave: { t0: 14, t1: 88, top_cut: 0, bottom_cut: 0, flare: 0, straps: 2 },
  poleyn: { ...KN_SET.poleyn }, glove: { glove: 'plate_fingers', straps: 0, cuff: 16, flare: .3, thickness: 6, gap: 2 }, footwear: { ...KN_SET.footwear, footwear: 'foot_knight' },
  belt: { belt: 'belt_buckle', bl_at: 17, bl_width: 100, gap: 24, thickness: 3.2, bl_pouch: false, bl_purse: false, bl_satchel: false, bl_rag: false, bl_coil: false, cloth2: '#c9b48e' },
};
const SET_OWN = {   // a set's own measures
  mail: { hauberk: { hauberk: 'haubergeon', hb_hem: 55, hb_sleeve: 48, hb_slits: 40, hb_ease: 6, hb_edge: true, hb_front: false, surface: 'mail', gap: 4, thickness: 6, straps: 0, rigidity: 1, cell: 5 }, coif: { coif: 'coif_short', coif_cape: 6, hb_edge: true, surface: 'mail', gap: 4, thickness: 6, straps: 0, rigidity: 1, cell: 5 },
    trousers: { surface: 'mail', gap: 3, thickness: 5, relief: .2, straps: 0, stitch: false, thigh: 'none', knee: 'none', cuffs: false, t1: 100, loose: 0, folds: 0, cell: 5 } },
  future: { cuisse: { t0: 16, t1: 86 }, poleyn: { made_size: 88 }, cuirass: { neckline: 3 } }, demon: { pauldron: { t0: -36 }, cuirass: { neckline: 3 } }, tech: { cuirass: { neckline: 3 } },
  leaf: { cuirass: { neckline: 4 } }, thorn: { cuirass: { neckline: 4 } }, hide: { cuirass: { neckline: 5 } }, studded: { cuirass: { neckline: 5 } }, plate: { cuirass: { neckline: 5 }, greave: { t0: 14, t1: 96 } },
};
function setStyle(set, piece) {
  const s = SETS[set]; if (!s || !s.look || !s.pieces.includes(piece)) return null;
  const mail = set === 'mail', garment = mail && ['hauberk', 'coif', 'trousers', 'belt'].includes(piece), soft = garment && piece === 'belt' ? { material: 'leather', trim: '', gap: 3, thickness: 5, bl_at: 22, bl_width: 110 } : {};
  return { ...(garment ? {} : KN_BASE), ...(garment && piece !== 'belt' ? {} : SET_FORM[piece]), ...s.look, ...((SET_OWN[set] || {})[piece] || {}), ...soft, harness: set };
}
function setStyles(ST) {
  const seen = [...new Set(Object.values(SETS).flatMap((s) => s.pieces))];
  for (const set of Object.keys(SETS)) if (SETS[set].look) for (const k of seen) {
    if (!SETS[set].pieces.includes(k)) continue;
    if (['bracer', 'cuisse', 'greave'].includes(k)) { if (!Object.hasOwn(ST.limb, set)) Object.defineProperty(ST.limb, set, { enumerable: true, get: () => setStyle(set, S.piece) || setStyle(set, 'bracer') }); } else (ST[k] ||= {})[`${set}`] = setStyle(set, k);
  }
}
function setPiece2(kind, sides, p) {   // (null: a piece of the set that the editor's own builder makes - a belt, a mail shirt)
  const D = AS_DRESS[p.harness], one = { bracer: (s) => asLimb('bracer', s, p), cuisse: (s) => asLimb('cuisse', s, p), greave: (s) => asLimb('greave', s, p), pauldron: (s) => asPauldron(s, p), poleyn: (s) => knPoleyn(s, p),
    glove: (s) => (D.hand ? asGlove(s, p) : knGauntlet(s, p)), footwear: (s) => (D.foot ? asBoot(s, p) : knSabaton(s, p)) }[kind], all = { cuirass: asCuirass, tassets: asSkirt, helmet: asHelmet, ...(p.harness === 'mail' ? { trousers: asChausses } : { belt: asBelt }) }[kind];
  if (all) return all(p);
  return one ? sides.map(one).filter(Boolean) : null;
}
