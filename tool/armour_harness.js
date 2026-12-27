// «Knight's harness» (2026-12-27, the user's model «armored elf 3d model.glb»: a plain full plate harness cut by Tripo
// into 30 segments, many of them wrong - the elbow cop in four, the knee cop one with the cuisse, straps loose in the
// air, a gauntlet of three fingers): the same pieces, each whole and by itself, built on any character's own body.
// Part of armour_gen_editor.html's module (armour_gen_ui.editor_page puts it in): Limb, Profile, Acc, cast... are its.
// Every plate is smooth, thick, its edges rolled; each moves whole with its bones (the lames slide over one another).
// The style is a parameter of the piece (S.p.harness = 'knight'), so the sliders, the saved pieces and the bake are the
// editor's own; the elbow cop, the knee cop and the sabaton (made by Blender scripts in the other styles) are built here.
const KN_KINDS = ['bracer', 'rerebrace', 'greave', 'cuisse', 'cuirass', 'pauldron', 'tassets', 'gorget', 'elbow', 'poleyn', 'footwear', 'glove', 'codpiece', 'helmet'];
const isKnight = (p) => knightOn(p) && KN_KINDS.includes(S.piece) && !(p.harness === 'knight' && S.piece === 'helmet');   // (the sets of armour_sets.js too)
const knRel = (a, m) => ((a - m + Math.PI) % TAU + TAU) % TAU - Math.PI;
const knDeg = THREE.MathUtils.degToRad;
const KN_EDGE = [0, .1, .28, .5, .72, .9, 1.08];   // rows across a rolled edge, in its widths

// a sheet with thickness between two grids of points, its rim closed; wound outwards whichever way the grid runs
// (mat: a slot, or (row, column) -> [slot, role] - an edge of another material)
function knSheet(acc, nR, nC, closed, inner, outer, uv, face, mat = PLATE, role = 'plate') {
  const I = [], O = [];
  for (let i = 0; i < nR; i++) { I.push([]); O.push([]); for (let j = 0; j < nC; j++) { I[i].push(inner(i, j)); O[i].push(outer(i, j)); } }
  const x = new V3(), y = new V3(), n = new V3(); let s = 0;
  for (let i = 0; i + 1 < nR; i++) for (let j = 0; j + 1 < nC; j++) {
    x.subVectors(O[i][j + 1], O[i][j]); y.subVectors(O[i + 1][j], O[i][j]); n.crossVectors(x, y);
    s += Math.sign(n.dot(x.subVectors(O[i][j], I[i][j])));
  }
  const V = [I, O].map((G) => G.map((row, i) => row.map((q, j) => acc.vert(q, ...uv(i, j), face(i, j)))));
  const of = typeof mat === 'function' ? mat : () => [mat, role], put = (q, rev, i, j) => acc.face(rev === (s > 0) ? q.reverse() : q, ...of(i, j));
  for (let i = 0; i + 1 < nR; i++) for (let j = 0; j + 1 < nC; j++) {
    put([V[1][i][j], V[1][i][j + 1], V[1][i + 1][j + 1], V[1][i + 1][j]], false, i, j);
    put([V[0][i][j], V[0][i][j + 1], V[0][i + 1][j + 1], V[0][i + 1][j]], true, i, j);
  }
  for (const i of [0, nR - 1]) for (let j = 0; j + 1 < nC; j++) put([V[0][i][j], V[0][i][j + 1], V[1][i][j + 1], V[1][i][j]], i !== 0, Math.min(i, nR - 2), j);
  if (!closed) for (const j of [0, nC - 1]) for (let i = 0; i + 1 < nR; i++) put([V[0][i][j], V[0][i + 1][j], V[1][i + 1][j], V[1][i][j]], j === 0, i, Math.min(j, nC - 2));
}
const knBead = (d, w, h) => (d < w ? h * Math.sqrt(Math.max(0, 1 - (2 * d / w - 1) ** 2)) : 0);

// a plate on a frame F {R: the length of a radian of its angle, len: of its t; r(t, a): the wall it lies on; pt(t, a, r):
// the point r out (a limb's: from its axis)}, over the arc [a0, a1, closed] between lo(a) and hi(a), or between two
// curves of [a, t] points, bot and top (a neckline and the armholes in one edge); off(t, a, x): out from the wall (x:
// 0..1 from its lower edge); th: its thickness; roll: the rolled edges' height at lo, hi and the sides, rw their width;
// lines: raised lines along an edge [{at: 'lo' | 'hi', d, w, h}]; rim: {mat, role} - its edges, rw wide, of another material
// (lo, hi, side: false - not that one); edge, dens: the rows across an edge and how fine the grid is (small plates: fewer)
function knPlate(acc, F, o) {
  const ED = o.edge || KN_EDGE, dens = o.dens ?? 1, LN = o.edge ? [-1.2, 0, 1.2] : [-1.6, -.8, 0, .8, 1.6];
  const th = o.th, rw = o.rw ?? MM(11), roll = { lo: MM(3), hi: MM(3), side: MM(3), ...(o.roll || {}) }, lines = o.lines || [], off = o.off || (() => 0);
  const wall = F.pt || ((t, a, r) => F.limb.axis(t).addScaledVector(F.limb.out(a), r)), L = F.len ?? F.limb.len, R = F.R;
  const pt = (t, a, x, d) => wall(t, a, F.r(t, a) + off(t, a, x) + d);
  const [a0, a1, closed] = o.arc || [Math.min(...o.bot.map((q) => q[0])), Math.max(...o.bot.map((q) => q[0])), false];
  // an edge: its points by length along it (0..len) or, round a limb, by the angle
  const edge = (P, x) => {
    const q = P.map(([a, t]) => pt(t, a, x, 0)), s = [0]; for (let i = 1; i < q.length; i++) s.push(s[i - 1] + q[i].distanceTo(q[i - 1]));
    const len = s.at(-1), at = (d) => { let i = 1; while (i < s.length - 1 && s[i] < d) i++; const k = (d - s[i - 1]) / Math.max(1e-9, s[i] - s[i - 1]); return [0, 1].map((c) => P[i - 1][c] + (P[i][c] - P[i - 1][c]) * k); };
    return { len, at };
  };
  let cols;
  if (o.top) {
    const B = edge(o.bot, 0), T = edge(o.top, 1), n = Math.max(dens < 1 ? 5 : 9, Math.round(dens * Math.max(B.len, T.len) / (.0075 * HEIGHT)));
    const by = (E, [w, d]) => (w === 'a' ? E.at(d) : w === 'b' ? E.at(E.len - d) : E.at(1.6 * rw + (E.len - 3.2 * rw) * d));
    cols = [...ED.map((x) => ['a', x * rw]), ...lin(0, 1, n).map((u) => ['m', u]), ...ED.map((x) => ['b', x * rw]).reverse()]
      .map((q) => ({ A: by(B, q), B: by(T, q), z: q[0] === 'm' ? 1e9 : q[1] }));
  } else {
    const ew = rw / R, one = (a, z) => ({ A: [a, o.lo(a)], B: [a, o.hi(a)], z });
    cols = closed ? lin(a0, a0 + TAU, 2 * Math.round(36 * dens) + 1).map((a) => one(a, 1e9))
      : [...ED.map((x) => one(a0 + x * ew, x * rw)), ...lin(a0 + 1.6 * ew, a1 - 1.6 * ew, Math.max(dens < 1 ? 3 : 5, Math.round(dens * 72 * (a1 - a0) / TAU))).map((a) => one(a, 1e9)), ...ED.map((x) => one(a1 - x * ew, x * rw)).reverse()];
  }
  const ext = (at) => [...ED.map((x) => x * rw), ...lines.filter((l) => l.at === at).flatMap((l) => LN.map((k) => l.d + k * l.w))].sort((x, y) => x - y);
  const eL = ext('lo'), eH = ext('hi'), dL = eL.at(-1) * 1.12, dH = eH.at(-1) * 1.12;
  const mix = (c, v) => [c.A[0] + (c.B[0] - c.A[0]) * v, c.A[1] + (c.B[1] - c.A[1]) * v], on3 = (c, v) => { const [a, t] = mix(c, v); return pt(t, a, v, 0); };
  // (an edge the column meets slanting: the rows across it as far apart as square to it)
  const nC = cols.length;
  for (const c of cols) { c.a = on3(c, 0); c.b = on3(c, 1); c.len = 0; let q = c.a; for (let i = 1; i <= 8; i++) { const x = on3(c, i / 8); c.len += x.distanceTo(q); q = x; } }
  cols.forEach((c, j) => {
    const p0 = closed ? cols[(j + nC - 2) % (nC - 1)] : cols[Math.max(0, j - 1)], p1 = closed ? cols[(j + 1) % (nC - 1)] : cols[Math.min(nC - 1, j + 1)];
    const at = (e, v) => { const T = p1[e].clone().sub(p0[e]), q = on3(c, v).sub(c[e]), g = q.length() / .04; if (T.length() < 1e-9 || g < 1e-9) return [Math.max(g, 1e-9), 1]; return [g, Math.min(5, 1 / Math.max(1e-6, T.normalize().cross(q.normalize()).length()))]; };
    [c.ga, c.sa] = at('a', .04); [c.gb, c.sb] = at('b', .96);
    c.k = Math.min(1, .92 / (dL * c.sa / c.ga + dH * c.sb / c.gb));
  });
  const nM = Math.max(3, Math.round(Math.max(...cols.map((c) => c.len)) / ((o.step ?? .014) * HEIGHT)));
  const rows = [...eL.map((d) => ['lo', d]), ...lin(0, 1, nM + 2).slice(1, -1).map((u) => ['m', u]), ...eH.map((d) => ['hi', d]).reverse()];
  const V = (i, c) => { const [w, d] = rows[i], x0 = dL * c.sa * c.k / c.ga, x1 = 1 - dH * c.sb * c.k / c.gb; return w === 'lo' ? d * c.sa * c.k / c.ga : w === 'hi' ? 1 - d * c.sb * c.k / c.gb : x0 + (x1 - x0) * d; };
  const up = (v, c) => {
    const x = v * c.ga / c.sa, y = (1 - v) * c.gb / c.sb;
    let h = Math.max(knBead(x, rw, roll.lo), knBead(y, rw, roll.hi), knBead(c.z, rw, roll.side));
    for (const l of lines) h = Math.max(h, l.h * Math.exp(-((((l.at === 'lo' ? x : y) - l.d) / (.7 * l.w)) ** 2)));
    return h - .25 * th * Math.max(0, 1 - Math.min(x, y, c.z) / (.12 * rw));
  };
  const G = rows.map((_, i) => cols.map((c) => { const v = V(i, c); return [...mix(c, v), v]; })), face = F.face || ((t, a) => F.P.faceAt(t, a));
  const Rm = o.rim, inRim = (d) => d < 1.05 * rw, main = [o.mat ?? PLATE, o.role ?? 'plate'], ring3 = Rm && [Rm.mat, Rm.role];
  const matOf = !Rm ? main[0] : (i, j) => {
    const [w, d] = rows[i], [w1, d1] = rows[i + 1];
    if (Rm.lo !== false && w === 'lo' && inRim(d) && !(w1 === 'lo' && d1 > 1.1 * rw)) return ring3;
    if (Rm.hi !== false && w1 === 'hi' && inRim(d1) && !(w === 'hi' && d > 1.1 * rw)) return ring3;
    if (!closed && Rm.side !== false && (cols[j].z < 1e8 ? cols[j + 1].z < 1e8 : false)) return ring3;
    return main;
  };
  knSheet(acc, rows.length, nC, closed, (i, j) => { const [a, t, v] = G[i][j]; return pt(t, a, v, 0); }, (i, j) => { const [a, t, v] = G[i][j]; return pt(t, a, v, th + up(v, cols[j])); },
    (i, j) => [(G[i][j][0] - a0) * R / LOOK.U, G[i][j][1] * L / LOOK.U], (i, j) => face(G[i][j][1], G[i][j][0]), matOf, main[1]);
  // what lies on it (a strap, a rivet): how far out its outside is at (t, a); null: not there
  const ring = o.top && [...o.bot, ...[...o.top].reverse()];
  const inside = (t, a) => { let s = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [xi, yi] = ring[i], [xj, yj] = ring[j]; if (yi > t !== yj > t && a < (xj - xi) * (t - yi) / (yj - yi) + xi) s = !s; } return s; };
  const at = (t, a) => {
    if (closed) return t >= o.lo(a) && t <= o.hi(a) ? a : null;
    const b = a0 + ((a - a0) % TAU + TAU) % TAU; if (b > a1) return null;
    return (o.top ? inside(t, b) : t >= o.lo(b) && t <= o.hi(b)) ? b : null;
  };
  return { on: (t, a) => at(t, a) !== null, top: (t, a) => { const b = at(t, a); if (b === null) return null; return F.r(t, b) + off(t, b, o.top ? .5 : (t - o.lo(b)) / Math.max(1e-6, o.hi(b) - o.lo(b))) + th; } };
}
// a smooth line through [a, t] points (Catmull-Rom)
function knCurve(P, n = 8) {
  const out = [];
  for (let i = 0; i + 1 < P.length; i++) {
    const [a, b, c, d] = [P[Math.max(0, i - 1)], P[i], P[i + 1], P[Math.min(P.length - 1, i + 2)]];
    for (let k = 0; k < n; k++) { const x = k / n; out.push([0, 1].map((q) => .5 * (2 * b[q] + (c[q] - a[q]) * x + (2 * a[q] - 5 * b[q] + 4 * c[q] - d[q]) * x * x + (3 * b[q] - a[q] - 3 * c[q] + d[q]) * x ** 3))); }
  }
  out.push([...P.at(-1)]); return out;
}
const knStep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
// a grid of distances as a smooth function of (row t0..t1, angle b0..b1)
function knGrid(g, t0, t1, b0, b1) {
  const n = g.length, m = g[0].length;
  return (t, b) => { const x = Math.min(n - 1.001, Math.max(0, (t - t0) / (t1 - t0) * (n - 1))), y = Math.min(m - 1.001, Math.max(0, (b - b0) / (b1 - b0) * (m - 1))), i = Math.floor(x), j = Math.floor(y), u = x - i, v = y - j;
    return (g[i][j] * (1 - v) + g[i][j + 1] * v) * (1 - u) + (g[i + 1][j] * (1 - v) + g[i + 1][j + 1] * v) * u; };
}
const knBridge = (g, it, kt = 1, ka = 1) => { for (let q = 0; q < it; q++) g = g.map((r, i) => r.map((x, j) => Math.max(x, i && i + 1 < g.length ? kt * (g[i - 1][j] + g[i + 1][j]) / 2 : 0, j && j + 1 < r.length ? ka * (r[j - 1] + r[j + 1]) / 2 : 0))); return g; };
// a leather strap round a part of the frame at t from a0 to a1, over the plates given, riveted at its ends, with a buckle
function knStrap(acc, F, plates, t, a0, a1, o = {}) {
  const { limb, P } = F, L = limb.len, w = (o.w ?? MM(11)) / L, st = MM(STRAP_T), n = Math.max(6, Math.round((a1 - a0) / knDeg(5)));
  const cols = lin(a0, a1, n), rows = [t - w, t, t + w];
  let rad = rows.map((x) => cols.map((a) => Math.max(P.rSkin(x, a) + MM(2), ...plates.map((q) => q.top(x, a) ?? 0)) + MM(1.2)));
  // (from one plate's edge to the next straight, not down the step between them)
  for (const r of rad) for (let it = 0; it < 6; it++) for (let j = 1; j < n - 1; j++) r[j] = Math.max(r[j], (r[j - 1] + r[j + 1]) / 2);
  const at = (i, j, s) => limb.axis(rows[i]).addScaledVector(limb.out(cols[j]), rad[i][j] + (s ? st : 0));
  knSheet(acc, 3, n, false, (i, j) => at(i, j, 0), (i, j) => at(i, j, 1), (i, j) => [cols[j] * F.R / LOOK.U, rows[i] * L / LOOK.U], (i, j) => P.faceAt(rows[i], cols[j]), LEATHER, 'strap');
  const sh = { dirAt: (x, a) => limb.out(a), along: () => limb.u.clone(), axis: (x) => limb.axis(x), len: L, face: (x, a) => P.faceAt(x, a) };
  if (o.rivets !== false) for (const j of [1, n - 2]) rivet(acc, at(1, j, 1), limb.out(cols[j]), MM(4.2), DETAIL, 'rivet', P.faceAt(t, cols[j]));
  if (o.buckle !== undefined && S.p.buckle !== false) { const j = Math.round((n - 1) * o.buckle); buckle(acc, sh, t, cols[j], rad[1][j] + st, w, st); }
}
// an oval plate: domed, its rim rolled, a rivet in its middle; c: its middle, N out, X and Y its axes, hx, hy half sizes
function knDisc(acc, c, N, X, Y, hx, hy, dome, th) {
  const rho = [.02, .2, .4, .58, .72, .8, .85, .89, .93, .97, 1], m = 41, w = .2;
  const at = (i, j, s) => {
    const q = rho[i], a = TAU * j / (m - 1), z = dome * (1 - q * q) + (s ? th + knBead(1 - q, w, MM(3.4)) : 0);
    return c.clone().addScaledVector(X, hx * q * Math.cos(a)).addScaledVector(Y, hy * q * Math.sin(a)).addScaledVector(N, z);
  };
  knSheet(acc, rho.length, m, true, (i, j) => at(i, j, 0), (i, j) => at(i, j, 1), (i, j) => [rho[i] * Math.cos(TAU * j / (m - 1)) * hx / LOOK.U, rho[i] * Math.sin(TAU * j / (m - 1)) * hy / LOOK.U], () => -1);
  rivet(acc, c.clone().addScaledVector(N, dome + th), N, MM(6), DETAIL, 'rivet', -1);
}
// weights: a plate whole with some bones ({name of the bone: share})
function knWhole(shares) {
  const l = Object.entries(shares).filter(([k, x]) => PB[k] && x > 0).map(([k, x]) => [boneNames.indexOf(PB[k].name), x]);
  if (!l.length) l.push([boneNames.indexOf(PB.hips.name), 1]);
  const s = l.reduce((z, x) => z + x[1], 0); while (l.length < 4) l.push([l[0][0], 0]);
  const r = [l.slice(0, 4).map((x) => x[0]), l.slice(0, 4).map((x) => x[1] / s)];
  return () => r;
}
// the wall a limb's plates lie on: its own smooth tube (Profile.tube) a gap off the skin, or off what is worn under it
function knWall(key, limb, foreign, p, tA, tB) {
  const under = [...WORN].some(([k, w]) => w.on && layerOf(w) && !isOuter(w) && !harnessKin(k));
  const P = profile(key, limb, tA, tB, { foreign, limbOnly: /^greave/.test(key) ? 2 : true, ...(under ? { over: 1.6 } : {}) });   // (a goblin's calf stands out 1.5 times the shin's middle: it is no hanging cloth)
  P.shell(p.gap, 0, true);
  if (p.auto_gap !== false && window.SF3DGap) {
    const support = P.skin.map((row, i) => row.map((r, j) => (P.measured[i][j] ? r : null)));
    P.inner = SF3DGap.solve(P.inner, support, p.gap * P.R, { times: P.ts, onConflict: () => { gapBlocked = true; }, ceiling: null });
  }
  const F = { limb, P, R: P.R, r: (t, a) => P.rIn(t, a) };
  return /^greave/.test(key) ? asLift(F, tA, tB, .02) : F;   // (a calf's bulge between the profile's rows)
}
const knAcross = (limb, v) => limb.angOf(v.clone().addScaledVector(limb.u, -v.dot(limb.u)).normalize());
// the frame over a joint (an elbow, a knee): from ka of the upper bone to kb of the lower one
function knJoint(key, side, j0, j1, j2, ka, kb, foreign, p) {
  const A = joint(`${j0}_${side}`), E = joint(`${j1}_${side}`), B = joint(`${j2}_${side}`); if (!A || !E || !B) return null;
  const limb = centred(new Limb(A.clone().lerp(E, 1 - ka), E.clone().lerp(B, kb)));
  const F = knWall(key + side, limb, foreign, { ...p, gap: (p.limb_gap ?? 7) / 100 }, 0, 1);
  F.tj = (E.clone().sub(limb.a).dot(limb.u) - (p.made_slide || 0) / 175 * HEIGHT) / limb.len;   // (cm on a man 1.75 m tall, + up the limb)
  F.turn = knDeg(p.made_twist || 0); return F;
}

// ------------------------------------------------------------------ the arm
function knBracer(side, p) {   // the forearm: a tube from the elbow down and over it a cuff flaring to the elbow, its edge slanting
  const { limb } = limbOf('bracer', side), F = knWall('bracer' + side, limb, PIECES.bracer.foreign, p, p.t0 - .1, p.t1 + .06);
  const acc = new Acc(), th = p.thickness * F.R, top = knAcross(limb, UP), mid = p.t0 + .42 * (p.t1 - p.t0);
  acc.w = weigher('limb', PB['forearm_' + side], p.rigidity);
  const c = (a) => Math.cos(knRel(a, top));
  knPlate(acc, F, { arc: [top + Math.PI, top + 3 * Math.PI, true], lo: () => p.t0, hi: () => mid + .16, th });
  knPlate(acc, F, { arc: [top + Math.PI, top + 3 * Math.PI, true], lo: (a) => mid - p.top_cut * c(a), hi: () => p.t1, th, roll: { lo: MM(4.5) }, rw: MM(12),
    off: (t, a, x) => 1.15 * th + p.flare * .32 * F.R * (1 - x) ** 2.2, lines: [{ at: 'hi', d: MM(26), w: MM(4), h: MM(1.6) }] });
  return { side, acc, R: F.R };
}
function knRerebrace(side, p) {   // the upper arm: a plate round it, a lame under it up into the pauldron (lower at the armpit), a strap inside
  const { limb } = limbOf('rerebrace', side), F = knWall('rerebrace' + side, limb, PIECES.rerebrace.foreign, p, p.t0 - .06, p.t1 + .06);
  const acc = new Acc(), th = p.thickness * F.R, top = knAcross(limb, UP), ring = [top + Math.PI, top + 3 * Math.PI, true], m = p.t0 + .42 * (p.t1 - p.t0), pit = (a) => p.t0 + (.72 * (m - p.t0) + .12) * ((1 - Math.cos(knRel(a, top))) / 2) ** 3;
  acc.w = weigher('limb', PB['arm_' + side], p.rigidity);
  const A = knPlate(acc, F, { arc: ring, lo: pit, hi: () => m + .1, th });
  const B = knPlate(acc, F, { arc: ring, lo: (a) => m - .35 * p.top_cut * Math.cos(knRel(a, top)), hi: () => p.t1, th, off: () => 1.15 * th, lines: [{ at: 'lo', d: MM(24), w: MM(4), h: MM(1.6) }] });
  if (p.straps) knStrap(acc, F, [A, B], m + .5 * (p.t1 - m), top + knDeg(110), top + knDeg(250), { buckle: .3 });
  return { side, acc, R: F.R };
}
// where a cop's point looks: v, turned by the slider towards the body's outer side (+)
function knTurned(F, v, side) {
  const a = knAcross(F.limb, v), out = knAcross(F.limb, side === 'L' || side === 'R' ? (F.limb.u.y ** 2 > .5 ? new V3(side === 'R' ? -1 : 1, 0, 0) : UP) : v);
  return a + Math.sign(knRel(out, a) || 1) * F.turn;
}
// a cop over a bent joint: a dome over its point (m: the way it points), narrowing to the sides, a lame over and under it;
// share: how much of each goes with the lower bone
function knCop(acc, F, m, o) {
  const { limb, R } = F, L = limb.len, th = o.th, D = knDeg, half = D(o.half), [up, dn] = o.bones;
  const w = (x) => knWhole({ [up]: 1 - x, [dn]: x });
  const q = (a) => Math.max(0, Math.cos(knRel(a, m) * 90 / o.half)), wide = (a) => o.len / L * (.34 + .66 * q(a) ** .8);
  const bump = (t, a) => o.dome * Math.exp(-(((t - F.tj) * L / (.62 * o.len)) ** 2)) * Math.max(0, Math.cos(knRel(a, m))) ** 1.3;
  const plates = [];
  for (const [s, x] of [[-1, .16], [1, .84]]) {   // the lames
    acc.w = w(x);
    const near = (a) => F.tj + s * .45 * wide(a), far = (a) => F.tj + s * (o.reach / L * (.8 + .2 * q(a)) + (s < 0 ? o.peakUp || 0 : o.peakDn || 0) / L * Math.max(0, 1 - Math.abs(knRel(a, m)) / D(75)));
    plates.push(knPlate(acc, F, { arc: [m - .94 * half, m + .94 * half, false], lo: s < 0 ? far : near, hi: s < 0 ? near : far, th,
      off: (t, a, u) => .55 * bump(t, a) + (o.lift || 0) * (s < 0 ? 1 - u : u) ** 2.5 * Math.max(0, Math.cos(knRel(a, m))) }));
  }
  acc.w = w(.5);
  plates.push(knPlate(acc, F, { arc: [m - half, m + half, false], lo: (a) => F.tj - wide(a), hi: (a) => F.tj + wide(a), th, roll: { lo: MM(3.6), hi: MM(3.6), side: MM(3.6) },
    off: (t, a) => 1.2 * th + bump(t, a) }));
  return plates;
}
function knElbow(side, p) {   // the elbow: a cop over its point and an oval plate each side of the joint
  const F = knJoint('kn_elbow', side, 'arm', 'forearm', 'hand', .5, .42, ['Spine', 'Hips', 'Chest', 'Neck', 'Head', 'UpLeg', 'UpperLeg', 'Shoulder'], p); if (!F) return null;
  const acc = new Acc(), th = p.thickness * F.R, m = knTurned(F, FRONT.clone().negate(), side), k = (p.made_size ?? 100) / 100;
  knCop(acc, F, m, { th, half: 112, len: .88 * F.R * k, reach: 1.32 * F.R * k, dome: .3 * F.R * k, bones: [`arm_${side}`, `forearm_${side}`] });
  if (p.wing > 0) for (const s of [-1, 1]) {
    const a = m + s * Math.PI / 2, N = F.limb.out(a), c = F.limb.axis(F.tj).addScaledVector(N, F.r(F.tj, a) + 2.6 * th), z = p.wing / 100 * F.R;
    acc.w = knWhole({ [`arm_${side}`]: .5, [`forearm_${side}`]: .5 });
    knDisc(acc, c, N, F.limb.u.clone(), new V3().crossVectors(N, F.limb.u), .74 * z, .92 * z, .2 * z, th);
  }
  return { side, acc, R: F.R };
}

// ------------------------------------------------------------------ the leg
function knCuisse(side, p) {   // the thigh: a plate in front over one behind, the top slanting down to the groin
  const { limb } = limbOf('cuisse', side), sg = side === 'R' ? -1 : 1, F = knWall('cuisse' + side, limb, PIECES.cuisse.foreign, p, p.t0 - .2, p.t1 + .06);
  const acc = new Acc(), th = p.thickness * F.R, f = knAcross(limb, FRONT), outer = knAcross(limb, new V3(sg, 0, 0)), D = knDeg;
  acc.w = weigher('limb', PB['upleg_' + side], p.rigidity);
  const inn = (a) => (1 - Math.cos(knRel(a, outer))) / 2, lo = (a) => p.t0 + p.top_cut * (1.6 * inn(a) - .5), hi = (a) => p.t1 + .3 * p.bottom_cut * Math.cos(knRel(a, f));
  // (between the thighs there is little room: closer to the skin there)
  const thin = (a) => 1 - .55 * inn(a) ** 3;
  const B = knPlate(acc, F, { arc: [f + D(82), f + D(278), false], lo: (a) => lo(a) + .05, hi: (a) => hi(a) - .02, th: th * .8, off: (t, a) => -(1 - thin(a)) * p.gap * F.R, roll: { side: 0 } });
  const A = knPlate(acc, F, { arc: [f - D(100), f + D(100), false], lo, hi, th, off: (t, a) => 1.05 * th * thin(a), roll: { lo: MM(4) }, lines: [{ at: 'lo', d: MM(34), w: MM(5), h: MM(2) }] });
  if (p.straps) for (const u of [.42, .72].slice(0, p.straps)) knStrap(acc, F, [A, B], p.t0 + u * (p.t1 - p.t0), f + D(92), f + D(268), { buckle: side === 'R' ? .25 : .75 });
  return { side, acc, R: F.R };
}
function knPoleyn(side, p) {   // the knee: a cop, a lame over it rising to a point, one under it coming down to one; straps behind
  const F = knJoint('kn_knee', side, 'upleg', 'leg', 'foot', .42, .34, ['Arm', 'Hand'], p); if (!F) return null;
  const acc = new Acc(), th = p.thickness * F.R, m = knTurned(F, FRONT, side), k = (p.made_size ?? 100) / 100, D = knDeg, B = { [`upleg_${side}`]: .5, [`leg_${side}`]: .5 };
  const plates = knCop(acc, F, m, { th, half: 108, len: .74 * F.R * k, reach: 1.06 * F.R * k, dome: .24 * F.R * k, peakUp: .16 * F.R, peakDn: .3 * F.R, lift: .1 * F.R, bones: [`upleg_${side}`, `leg_${side}`] });
  if (p.straps) for (const [s, x] of [[-1, .16], [1, .84]].slice(0, p.straps)) {
    acc.w = knWhole({ [`upleg_${side}`]: 1 - x, [`leg_${side}`]: x });
    knStrap(acc, F, plates, F.tj + s * .36 * F.R / F.limb.len, m + D(94), m + D(266), { buckle: side === 'R' ? .25 : .75 });
  }
  if (p.wing > 0) {   // (an oval plate on its outer side: the model's stood off the knee by itself - left out unless wanted)
    const a = m + knRel(knAcross(F.limb, new V3(side === 'R' ? -1 : 1, 0, 0)), m), N = F.limb.out(a), z = p.wing / 100 * F.R;
    acc.w = knWhole(B);
    knDisc(acc, F.limb.axis(F.tj).addScaledVector(N, F.r(F.tj, a) + 2.4 * th), N, F.limb.u.clone(), new V3().crossVectors(N, F.limb.u), .62 * z, .6 * z, .16 * z, th);
  }
  return { side, acc, R: F.R };
}
function knGreave(side, p) {   // the shin: a shell in front over one behind, a pointed lame on top, the ankle's edge in arches
  const { limb } = limbOf('greave', side), F = knWall('greave' + side, limb, PIECES.greave.foreign, p, p.t0 - .06, p.t1 + .1);
  const acc = new Acc(), th = p.thickness * F.R, f = knAcross(limb, FRONT), D = knDeg;
  acc.w = weigher('limb', PB['leg_' + side], p.rigidity);
  const lev = (a) => Math.max(-.06, Math.min(.06, F.r(p.t1, a) * limb.out(a).y / (-limb.u.y * limb.len)));   // (level with the floor, not square to the shin)
  const arch = (a) => { const s = Math.abs(Math.sin(knRel(a, f))); return p.t1 + lev(a) - p.bottom_cut * (1 - s) ** 1.2 + .25 * p.bottom_cut * s; };
  const flare = (t, a) => { const x = Math.max(0, 1 - (arch(a) - t) / .16); return p.flare * .3 * F.R * x * x; };
  const lo = p.t0 + .05;
  const B = knPlate(acc, F, { arc: [f + D(82), f + D(278), false], lo: () => lo, hi: arch, th, off: flare, roll: { side: 0 } });
  const A = knPlate(acc, F, { arc: [f - D(94), f + D(94), false], lo: () => lo, hi: arch, th, off: (t, a) => 1.05 * th + flare(t, a), roll: { side: MM(2) } });
  const V = (a) => p.t0 + p.top_cut * (.62 + 1.1 * Math.max(0, 1 - Math.abs(knRel(a, f)) / D(80)));
  const C = knPlate(acc, F, { arc: [f - D(104), f + D(104), false], lo: () => p.t0, hi: V, th, off: () => 2.15 * th });
  if (p.straps) for (const u of [.3, .62].slice(0, p.straps)) for (const s of [1]) knStrap(acc, F, [A, B, C], p.t0 + u * (p.t1 - p.t0), f + s * D(84), f + s * D(122), { w: MM(8), buckle: .62 });
  return { side, acc, R: F.R };
}

// ------------------------------------------------------------------ the body
// the torso's wall: the skin's hull round the body, the same both sides, over the hollows along it (more in front)
function knTorso(key, p, tA, tB, o = {}) {
  const { limb, arms } = limbOf('cuirass', 'C'), P = profile(key, limb, tA, tB, { foreign: ['Arm', 'Hand', 'Head', 'Jaw'], arms, over: 1.15, ...o }), mid = knAcross(limb, FRONT);
  let G = roundGrid(P.skin.map((row) => convexRow(medRow(row, 3))), mid, 8, 6);
  const E = knBridge(G, 60, 1, 0), k = Array.from({ length: P.NA }, (_, j) => 1 - (p.waist ?? .8) * (.95 - .75 * Math.max(0, Math.cos(knRel(j / P.NA * TAU, mid)))));
  G = blur(G.map((r, i) => r.map((x, j) => x + k[j] * (E[i][j] - x))), 2).map((r, i) => r.map((x, j) => Math.max(x, medRow(P.skin[i], 2)[j])));
  P.inner = G;
  const r = (t, a) => P.rIn(t, a) + p.gap * P.R, half = Math.abs((joint('arm_L') || joint('arm_R')).x - limb.a.x), sg = Math.sign(limb.out(mid + 1).x);
  // the angle off the middle (dir 1: from the front, -1: from the back) where the wall is x to the side
  const side = (t, x, dir) => { let q = 0; for (let b = 0; b < 2; b += .02) { const y = r(t, dir > 0 ? mid + b : mid + Math.PI - b) * Math.sin(b); if (y >= x) return b - .02 * (y - x) / Math.max(1e-9, y - q); q = y; } return 2; };
  return { limb, P, R: P.R, r, mid, half, sg, side };
}
// a leather strap over a shoulder between two points, on the skin and what is under it (x of the points: the same)
function knOver(acc, A, B, w, q = {}) {   // (q: mat, role, th - a wide band of the piece's own)
  const O = A.clone().add(B).multiplyScalar(.5), d = A.distanceTo(B); O.y = Math.min(A.y, B.y) - .45 * d;
  const ang = (q) => Math.atan2(q.z - O.z, q.y - O.y), a0 = ang(A), a1 = ang(B), n = 19, dir = (a) => new V3(0, Math.cos(a), Math.sin(a)), st = q.th ?? MM(STRAP_T);
  let rad = lin(a0, a1, n).map((a, i) => { const e = i / (n - 1), h = castSkin(O, dir(a), .5 * HEIGHT); return Math.max((h && skinOf(h, ['Head', 'Jaw']) < .3 && h.distance < 1.2 * d ? h.distance : 0) + MM(15), A.distanceTo(O) * (1 - e) + B.distanceTo(O) * e - .4 * d * Math.sin(Math.PI * e)); });
  for (let it = 0; it < 80; it++) rad = rad.map((x, i) => (i && i < n - 1 ? Math.max(x, (rad[i - 1] + rad[i + 1]) / 2) : x));
  const at = (i, j, s) => { const a = a0 + (a1 - a0) * i / (n - 1), q = O.clone().addScaledVector(dir(a), rad[i] + (s ? st : 0)); q.x = A.x + (B.x - A.x) * i / (n - 1) + (j - 1) * w; return q; };
  knSheet(acc, n, 3, false, (i, j) => at(i, j, 0), (i, j) => at(i, j, 1), (i, j) => [i * d / n / LOOK.U, j * w / LOOK.U], () => -1, q.mat ?? LEATHER, q.role ?? 'strap');
  for (const i of [1, n - 2]) rivet(acc, at(i, 1, 1), dir(a0 + (a1 - a0) * i / (n - 1)), MM(4.5), DETAIL, 'rivet', -1);
}
function knCuirass(p) {   // a globose breastplate, a pointed plackart over its lower half, a backplate in two; straps at the sides and shoulders
  const F = knTorso('kn_torso', p, p.t0 - .2, 1.04), { limb, R, mid, half, side } = F, D = knDeg, th = p.thickness * R, acc = new Acc();
  const pit = torsoPit(limb) - .15, tf = p.t1 - .07, tb = p.t1 - .02, tn = tf - .04 - p.neckline, b = (a) => Math.abs(knRel(a, mid)), back = (a) => Math.PI - b(a);
  const waist = (a) => p.t0 + .05 - (p.point + .05) * Math.max(0, Math.cos(b(a))) ** 2 - .01 * Math.max(0, Math.cos(back(a)));
  const flange = (t, a) => .1 * R * Math.max(0, 1 - (t - waist(a)) / .1) ** 2;
  const peak = (a) => p.t0 + .12 + .25 * Math.max(0, 1 - b(a) / D(80)) ** .85;
  const seam = (a) => 1.05 * th * knStep(D(55), D(80), b(a));   // (the front over the back at the sides)
  const both = (l, c) => [...l.map(([x, t]) => [c - x, t]), ...l.slice(0, -1).reverse().map(([x, t]) => [c + x, t])];
  const wF = knWhole({ spine2: .5, spine1: .5 }), wL = knWhole({ spine1: .6, spine: .4 });
  // the back: a waist lame and the backplate over it, its armholes drawn in to the neck, a line along them
  acc.w = wL;
  const W = knPlate(acc, F, { arc: [mid + D(86), mid + D(274), false], lo: waist, hi: () => p.t0 + .34, th, off: flange, roll: { lo: MM(5), side: 0 } });
  acc.w = wF;
  const lowB = (a) => p.t0 + .24, bk = (t, k) => [side(t, k * half, -1), t], up = (c, a, x) => c + (a - c) * x;
  const topB = both(knCurve([[D(93), pit], bk(up(pit, tb, .22), .74), bk(up(pit, tb, .5), .6), bk(up(pit, tb, .78), .53), bk(tb, .52), bk(tb + .01, .4), bk(tb - .005, .22), [0, tb - .045]]), mid + Math.PI);
  const K = knPlate(acc, F, { bot: lin(mid + D(87), mid + D(273), 60).map((a) => [a, lowB(a)]), top: topB, th, off: () => 1.05 * th, roll: { lo: MM(3.5), hi: MM(4), side: 0 }, rw: MM(12), lines: [{ at: 'hi', d: MM(34), w: MM(5), h: MM(2.2) }] });
  // the breast
  const fr = (t, k) => [side(t, k * half, 1), t];
  const topF = both(knCurve([[D(96), pit], fr(up(pit, tf, .22), .8), fr(up(pit, tf, .5), .68), fr(up(pit, tf, .78), .62), fr(tf, .6), fr(tf + .012, .46), fr(tf - .01, .3), fr(up(tn, tf, .3), .17), [0, tn]]), mid);
  const globe = (t, a) => .07 * R * Math.max(0, Math.cos(b(a))) * Math.exp(-(((t - p.t0 - .5) / .22) ** 2)) + p.ridge * .16 * R * Math.exp(-((b(a) / D(9)) ** 2)) * knStep(tn, tn - .2, t);
  const lowF = (a) => peak(a) - .07;
  const Br = knPlate(acc, F, { bot: lin(mid - D(96), mid + D(96), 72).map((a) => [a, lowF(a)]), top: topF, th, off: (t, a) => 1.05 * th + seam(a) + globe(t, a), roll: { lo: 0, hi: MM(4.5), side: MM(2) }, rw: MM(13), lines: [{ at: 'lo', d: .07 * limb.len + MM(22), w: MM(7), h: MM(3.5) }] });
  // the plackart
  acc.w = wL;
  const Pl = knPlate(acc, F, { arc: [mid - D(97), mid + D(97), false], lo: waist, hi: peak, th, off: (t, a) => 2.15 * th + seam(a) + globe(t, a) + flange(t, a), roll: { lo: MM(5.5), hi: MM(4) }, rw: MM(12) });
  const plates = [W, K, Br, Pl];
  if (p.straps) for (const s of [-1, 1]) {
    acc.w = wF;
    for (const t of [p.t0 + .3, p.t0 + .4].slice(0, p.straps)) { const c = mid + s * D(115); knStrap(acc, F, plates, t, c - D(31), c + D(31), { w: MM(10), buckle: s > 0 ? .3 : .7 }); }
    const f = F.r, x = .46 * half, at = (t, dir) => { const a = dir > 0 ? mid + s * side(t, x, 1) : mid + Math.PI - s * side(t, x, -1); return limb.axis(t).addScaledVector(limb.out(a), f(t, a) + (dir > 0 ? 2.1 : 2.1) * th + MM(1)); };
    knOver(acc, at(tf - .05, 1), at(tb - .05, -1), MM(13));
  }
  return [{ side: 'C', acc, R }];
}
function knGorget(p) {   // a standing collar of two lames, higher behind, on a broad rounded plate over the breast and the shoulders
  const N = joint('neck'), Hd = joint('head'); if (!N || !Hd) return [];
  const H = HEIGHT, D = knDeg, th = MM(3), gap = p.gap * .05 * H, C = new V3(N.x, N.y - .022 * H, N.z - .01 * H), NA = 73, as = lin(-Math.PI, Math.PI, NA), HEAD = ['Head', 'Jaw'];
  const flat = (a) => new V3(Math.sin(a), 0, Math.cos(a)), wrap = (r) => { const q = roundGrid([r.slice(0, NA - 1)], 0, 6, 1)[0]; return [...q, q[0]]; };   // (as[j]: the angle from the back; the row's middle is the front)
  // the plate below: distances from the neck's middle by direction (t: the elevation in radians)
  const e0 = D(-60), e1 = D(70), ne = 27, dir = (e, a) => flat(a).multiplyScalar(Math.cos(e)).setY(Math.sin(e));
  // (the skin's outermost layer: a body in underclothes has the cloth's own neck edge over the skin)
  const skinOut = (o, d) => { let r = NaN; for (const h of castAll(o, d, .3 * H)) { if (h.face.a >= SKIN_VERTS) continue; if (skinOf(h, HEAD) >= .4 || h.distance > r + .03 * H) break; r = h.distance; } return r; };
  let g = lin(e0, e1, ne).map((e) => as.map((a) => { return skinOut(C, dir(e, a)); }));
  // the neck's own girth: the narrowest the skin gets round it, the head's left out
  const es = lin(e0, e1, ne); g = fill(g.map((r) => r.slice(0, NA - 1))); const g0 = median(g.flat());
  const raw = g.map((r) => r.map((x) => Math.min(x, 2.4 * g0)));
  g = blur(roundGrid(g.map((r) => r.map((x) => Math.min(x, 1.6 * g0))), Math.PI, 4, 1), 1);
  const ring = g[0].map((_, j) => Math.min(...g.map((r, i) => (es[i] > D(-12) && es[i] < D(48) ? r[j] * Math.cos(es[i]) : 1e9)))), m0 = median(ring);
  const rc0 = wrap([...convexRow(ring.map((x) => Math.min(x, 1.3 * m0))), 0]), Rc = median(rc0), rc = (a) => { const y = (knRel(a, 0) + Math.PI) / TAU * (NA - 1), j = Math.min(NA - 2, Math.floor(y)); return rc0[j] + (rc0[j + 1] - rc0[j]) * (y - j) + gap + th; };
  // (the plate below over the breast's highest places: raised to them, then evened)
  // (the neck's narrow place left as it was: widened, the plate would meet the collar only up on the chin)
  let br = g; for (let it = 0; it < 6; it++) br = blur(br.map((r, i) => r.map((x, j) => Math.max(x, raw[i][j]))), 1);
  g = g.map((r, i) => { const k = knStep(D(-6), D(-24), es[i]); return r.map((x, j) => x + (Math.max(x, br[i][j]) - x) * k); });
  g = g.map((r) => [...r, r[0]]);
  let lift = () => 0;
  const rs = knGrid(g, e0, e1, -Math.PI, Math.PI), S = { R: 1.5 * Rc, len: 1.6 * Rc, P: { faceAt: () => -1 }, r: (e, a) => rs(e, knRel(a, 0)) + gap + .4 * th + lift(e, a), pt: (e, a, r) => C.clone().addScaledVector(dir(e, a), r) };
  const meet = as.map((a) => { for (let e = D(-45); e < e1; e += .02) if (S.r(e, a) * Math.cos(e) < rc(a) - .5 * th) return e;
    let m = 0, w = 1e9; for (let e = D(-45); e < D(35); e += .02) { const x = S.r(e, a) * Math.cos(e); if (x < w) { w = x; m = e; } } return m; });
  // where the head's own skin comes out over the collar, from outside (a ray up from inside the chin met nothing); the plate ends below it
  const headAt = (a, y) => { const h = castAll(C.clone().addScaledVector(flat(a), .4 * H).setY(y), flat(a).negate(), .4 * H).find((q) => q.face.a < SKIN_VERTS && skinOf(q, HEAD) > .4); return h ? .4 * H - h.distance : 0; };
  const headY = as.map((a) => { for (let y = C.y - .01 * H; y < C.y + .15 * H; y += .003 * H) if (headAt(a, y) > rc(a) + 1.5 * th) return y; return C.y + .15 * H; });
  let top = meet.map((x, j) => { while (x > D(-45) && C.y + S.r(x, as[j]) * Math.sin(x) > headY[j] - MM(16)) x -= .02; return x; });
  top = top.map((x, j) => Math.min(x, top[NA - 1 - j])); for (let it = 0; it < 8; it++) { const at = (j) => top[(j + NA - 1) % (NA - 1)]; top = top.map((x, j) => (it < 2 ? Math.min(at(j - 1), x, at(j + 1)) : (at(j - 1) + 2 * x + at(j + 1)) / 4)); }
  const eT = (a) => { const y = (knRel(a, 0) + Math.PI) / TAU * (NA - 1), j = Math.min(NA - 2, Math.floor(y)); return top[j] + (top[j + 1] - top[j]) * (y - j); };
  // (towards its foot over the shoulder's front too, where the evened surface went into the muscle: raised to the skin there, the collar's seat as it is)
  let up0 = g.map((r, i) => r.map((x, j) => Math.max(0, raw[i][j % (NA - 1)] - x) * knStep(eT(as[j]) - .06, eT(as[j]) - .26, es[i])).slice(0, NA - 1)); const need = up0;
  for (let it = 0; it < 5; it++) up0 = blur(up0.map((r, i) => r.map((x, j) => Math.max(x, need[i][j]))), 1);
  const ls = knGrid(up0.map((r, i) => { const q = r.map((x, j) => Math.max(x, need[i][j])); return [...q, q[0]]; }), e0, e1, -Math.PI, Math.PI); lift = (e, a) => ls(e, knRel(a, 0));
  const low = (p.gorget_low ?? 40) / 40, foot = (a) => { const c = Math.cos(a), e = c > 0 ? .3 - .98 * c ** 1.4 : .3 - .5 * (-c) ** 1.4; return Math.min(eT(a) - .22, eT(a) + (e - eT(a)) * low); }, acc = new Acc(), parts = [], chest = PB.spine2 || PB.spine1;
  acc.w = knWhole({ spine2: 1 });
  knPlate(acc, S, { arc: [-Math.PI, Math.PI, true], lo: foot, hi: eT, th, off: () => 0, roll: { lo: MM(4.5), hi: 0 }, rw: MM(13), lines: [{ at: 'lo', d: MM(24), w: MM(4), h: MM(1.6) }] });
  // the collar: a tube standing on it, up to a hand's breadth behind, in front no higher than the chin lets it
  const yB = (a) => C.y + S.r(eT(a), a) * Math.sin(eT(a)), tall = (p.gorget_high ?? 60) / 60 * .05 * H, base = Math.min(...as.map(yB)) - .01 * H, len = .1 * H;
  const free = wrap(as.map((a, j) => -Math.max(0, headY[j] - yB(a)))).map((x) => -x);   // (the least room round about)
  const room = (a) => { const y = (knRel(a, 0) + Math.PI) / TAU * (NA - 1), j = Math.min(NA - 2, Math.floor(y)); return free[j] + (free[j + 1] - free[j]) * (y - j); };
  let hs = as.map((a) => (yB(a) - base + Math.max(MM(4), Math.min(tall * (.72 - .28 * Math.cos(a)), room(a) - MM(12)))) / len);
  for (let it = 0; it < 16; it++) hs = hs.map((x, j) => Math.min(x, Math.max(x - .1, (hs[j ? j - 1 : NA - 2] + hs[j < NA - 1 ? j + 1 : 1]) / 2)));   // (no step behind the ears: the high part rounded down to it)
  const hi = (a) => { const y = (knRel(a, 0) + Math.PI) / TAU * (NA - 1), j = Math.min(NA - 2, Math.floor(y)); return hs[j] + (hs[j + 1] - hs[j]) * (y - j); }, lo = (a) => (yB(a) - base - MM(9)) / len;
  const T = { R: Rc, len, P: { faceAt: () => -1 }, r: (t, a) => rc(a) + .06 * Rc * t, pt: (t, a, r) => C.clone().setY(base + t * len).addScaledVector(flat(a), r) }, half = (a) => lo(a) + .5 * (hi(a) - lo(a));
  const up = new Acc(); up.w = knWhole({ neck: .5, spine2: .5 });
  knPlate(up, T, { arc: [-Math.PI, Math.PI, true], lo: (a) => half(a) - MM(5) / len, hi, th: .8 * th, roll: { lo: 0, hi: MM(4) }, rw: MM(9), step: .008 });
  knPlate(acc, T, { arc: [-Math.PI, Math.PI, true], lo, hi: half, th, off: () => .9 * th, roll: { lo: 0, hi: MM(2.5) }, rw: MM(8), step: .008 });
  return [{ side: 'C', acc: up, R: Rc }, { side: 'C', acc, R: Rc }];
}
function knTassets(p) {   // a lame round the hips, a plate of five lames over each thigh open in front and behind, a pointed flap behind
  const { limb } = limbOf('cuirass', 'C'), hp = [1, -1].map((x) => cast(limb.a, new V3(x, 0, 0), limb.len)).filter(Boolean), hip = Math.max(...hp.map((h) => h.distance), .2 * limb.len);
  const F = knTorso('kn_hips', { gap: p.gap, waist: 1 }, p.t0 - .08, p.t1 + .04, { foreign: ['Arm', 'Hand'], arms: [], skirt: true, over: 3, gapMax: .2 * hip }), { R, mid, sg, P } = F, D = knDeg, th = p.thickness * R, acc = new Acc();
  P.inner = P.inner.map((r) => [...r]); for (let i = P.inner.length - 2; i >= 0; i--) for (let j = 0; j < P.NA; j++) P.inner[i][j] = Math.max(P.inner[i][j], P.inner[i + 1][j]);
  const b = (a) => Math.abs(knRel(a, mid)), n = Math.max(2, Math.round(p.plates)), top = p.t1 - .05, down = (t) => Math.min(1.2, Math.max(0, (top - t) / (top - p.t0))), flare = (t) => p.flare * R * down(t) ** 1.1;
  const parts = [], whole = (x, s) => knWhole({ hips: 1 - x, [`upleg_${s}`]: x });
  acc.w = whole(0, 'L');
  const belt = (a) => p.t1 - .13 - .035 * Math.max(0, Math.cos(b(a))) ** 2 + .022 * Math.cos(6 * b(a)) * knStep(D(50), D(20), b(a));
  const B = knPlate(acc, F, { arc: [mid + Math.PI, mid + 3 * Math.PI, true], lo: belt, hi: (a) => p.t1 - .02 * Math.max(0, Math.cos(b(a))), th, off: (t) => flare(t), roll: { lo: MM(3.5), hi: MM(3) } });
  const step = (top - p.t0) / n;
  for (const s of 'LR') {
    const k0 = s === 'L' ? sg : -sg, front = (t) => D(24) + D(20) * down(t), rear = (t) => D(164) - D(18) * down(t);
    for (let k = 0; k < n; k++) {
      const hi = top - k * step + (k ? .32 * step : 0), lo = top - (k + 1) * step, f = front(lo), r = rear(lo), arc = [mid + k0 * f, mid + k0 * r].sort((x, y) => x - y);
      acc.w = whole(.8 + .2 * k / (n - 1), s);   // (nearly all the thigh's: hung from the hips, the thigh going forward came out through the upper lames)
      const corner = (a) => { const x = (b(a) - f) / D(13), y = (r - b(a)) / D(16); return .55 * step * (Math.max(0, 1 - x) ** 2 + .8 * Math.max(0, 1 - y) ** 2); };
      const L = knPlate(acc, F, { arc: [...arc, false], lo: (a) => lo + corner(a) + (k === n - 1 ? -.3 * step * Math.sin(Math.PI * Math.min(1, Math.max(0, (b(a) - f) / (r - f)))) : 0), hi: () => hi, th, off: (t, a, x) => flare(t) + (k ? 0 : 1.1 * th) + 1.15 * th * (1 - x), roll: { lo: MM(3.5), hi: 0, side: MM(3.5) }, rw: MM(10) });
      if (!k && p.straps) for (const q of [f + D(9), r - D(12)]) {   // (hung on the belt by short straps)
        const a = mid + k0 * q, w = D(5.5), t1 = belt(a) + .05, t0 = lo + .5 * step, lay = (t, y) => Math.max(B.top(t, y) ?? 0, L.top(t, y) ?? 0, F.r(t, y) + flare(t) + 1.1 * th) - F.r(t, y) + MM(1);
        knPlate(acc, F, { arc: [a - w, a + w, false], lo: () => t0, hi: () => t1, th: MM(STRAP_T), off: (t) => Math.max(lay(t, a), lay(t + .012, a), lay(t - .012, a)), roll: { lo: 0, hi: 0, side: 0 }, rw: MM(3), mat: LEATHER, role: 'strap', step: .006 });
        for (const t of [t0 + .015, t1 - .015]) rivet(acc, limb.axis(t).addScaledVector(limb.out(a), F.r(t, a) + lay(t, a) + MM(STRAP_T)), limb.out(a), MM(4.5), DETAIL, 'rivet', -1);
      }
    }
  }
  acc.w = whole(0, 'L');   // the flap behind
  const c = mid + Math.PI, t0 = top - .52 * (top - p.t0), wd = (a) => Math.abs(knRel(a, c)) / D(20);
  knPlate(acc, F, { bot: [[c - D(19), t0 + .05], [c, t0], [c + D(19), t0 + .05]].flatMap((q, i, l) => (i ? lin(0, 1, 9).slice(i > 1 ? 1 : 0).map((x) => [l[i - 1][0] + (q[0] - l[i - 1][0]) * x, l[i - 1][1] + (q[1] - l[i - 1][1]) * x]) : [])).filter((q, i, l) => !i || q[0] > l[i - 1][0] + 1e-6),
    top: lin(c - D(9), c + D(9), 17).map((a) => [a, top + .02]), th, off: (t) => flare(t) + 1.2 * th, roll: { lo: MM(3.5), hi: 0, side: MM(3.5) }, rw: MM(10) });
  return [{ side: 'C', acc, R }];
}
// the skin's outside from a point within it: the first hit and the layers lying close over it (underclothes)
const knOut = (o, d, far) => { let r = NaN; for (const h of castAll(o, d, far)) { if (h.distance > r + .02 * HEIGHT) break; r = h.distance; } return r; };
function knBrayette(p) {   // the groin: one plate from under the belt's lame down between the thighs and up behind, its leg edges rolled
  const L = joint('upleg_L'), Rj = joint('upleg_R'); if (!L || !Rj) return [];
  const { limb } = limbOf('cuirass', 'C'), H = HEIGHT, D = knDeg, k = (x) => (x ?? 100) / 100, hipW = L.distanceTo(Rj), far = .3 * H, back = FRONT.clone().negate();
  const S1 = new V3().crossVectors(UP, FRONT).normalize(), M = L.clone().add(Rj).multiplyScalar(.5), O = M.clone();
  // its middle: over the crotch, half way from the front to the back
  O.y += .055 * H - (knOut(M, UP.clone().negate(), far) || .08 * H);
  O.addScaledVector(FRONT, ((knOut(O, FRONT, far) || .06 * H) - (knOut(O, back, far) || .06 * H)) / 2);
  const dir = (a) => FRONT.clone().multiplyScalar(Math.cos(a)).addScaledVector(UP, -Math.sin(a));   // (0: the front, 90 down, 180 behind)
  const top = [limb.axis(.075).y + (p.cod_top ?? 0) / 100 * .03 * H, limb.axis(-.03).y], mid = (a) => knOut(O, dir(a), far);
  const reach = (a, s, y, end) => { while (s * (end - a) > 0 && !(O.y - Math.sin(a) * (mid(a) || 0) >= y)) a += s * D(2); return a; };
  const a0 = reach(0, -1, top[0], D(-75)), a1 = reach(Math.PI, 1, top[1], D(255));
  const wF = .39 * hipW * k(p.cod_size), wB = .85 * wF, wC = .38 * wF, NA = 49, NX = 21, as = lin(a0 - .12, a1 + .12, NA), xs = lin(-1.3 * wF, 1.3 * wF, NX);
  const w = (a) => { const c = Math.cos(a); return (wC + ((c > 0 ? wF : wB) - wC) * Math.min(1, 1.12 * Math.abs(c)) ** 1.15) * (1 - .22 * knStep(a0 + .3, a0, a) - .22 * knStep(a1 - .3, a1, a)); };
  // the wall: the skin along the middle and beside it, where a ray does not go down into a thigh; the two sides alike
  let r0 = fill([as.map(mid)])[0]; r0 = medRow(r0, 2);
  let g = as.map((a, i) => xs.map((x) => { const q = knOut(O.clone().addScaledVector(S1, x), dir(a), far), c = r0[i] + .022 * H * Math.sqrt(Math.abs(Math.cos(a))); return Number.isNaN(q) ? r0[i] : Math.min(q, c); }));
  g = g.map((r) => r.map((x, j) => Math.max(x, r[NX - 1 - j])));
  for (let q = 0; q < 5; q++) g = knBridge(blur(g, 1, false), 6);
  const rg = knGrid(g, as[0], as[NA - 1], xs[0], xs[NX - 1]), R = 1.2 * wF, th = p.thickness * R, acc = new Acc();
  const bulge = (t, a) => k(p.cod_proj) * .02 * H * Math.max(0, Math.cos(a - D(34))) ** 1.6 * knStep(a0 + .25, D(20), a) * Math.max(0, 1 - (t / (1.05 * w(a))) ** 2) ** .8;
  // (thin on the skin where it goes in under the belt's lame and the flap behind: a gap as below it, it came out through them)
  const yBelt = limb.axis(.02).y, off0 = as.map((a, i) => MM(1.5) + (p.gap * R - MM(1.5)) * knStep(yBelt + .004 * H, yBelt - .035 * H, O.y - Math.sin(a) * r0[i]));
  const under = (a) => { const x = Math.min(NA - 1.001, Math.max(0, (a - as[0]) / (as[NA - 1] - as[0]) * (NA - 1))), i = Math.floor(x); return off0[i] + (off0[i + 1] - off0[i]) * (x - i); };
  const F = { R: median(r0), len: 1, P: { faceAt: () => -1 }, r: (t, a) => rg(a, t) + under(a), pt: (t, a, r) => O.clone().addScaledVector(S1, t).addScaledVector(dir(a), r) };
  acc.w = knWhole({ hips: 1 });
  knPlate(acc, F, { arc: [a0, a1, false], lo: (a) => -w(a), hi: w, th, off: bulge, roll: { lo: MM(4), hi: MM(4), side: 0 }, rw: MM(10), step: .008 });
  return [{ side: 'C', acc, R }];
}
// the skin round the neck laid in one sheet where it is folded (a shirt's collar of the body's own modelled there: the suit
// tore on the fold). Looked at from a point on the neck's line down in the chest: what lies behind another sheet is found,
// its points slid apart over the outermost one (each to its neighbours' middle, the points round about staying)
function knNeckFlat(S, NJ, NU, NL, neckR) {
  if (S._knFlat) return S._knFlat;
  const C = NJ.clone().addScaledVector(NU, -1.2 * NL), X = new V3(1, 0, 0).addScaledVector(NU, -NU.x).normalize(), Y = NU.clone().cross(X), LIM = 1.25, n = S.pos.length, G = 110;
  const at = (v) => { const d = v.clone().sub(C), rr = d.length(), ph = Math.acos(Math.max(-1, Math.min(1, d.dot(NU) / rr))), az = Math.atan2(d.dot(Y), d.dot(X)); return [ph * Math.cos(az), ph * Math.sin(az), rr, ph]; };
  const q = S.pos.map(at), inZ = q.map((a) => a[3] < LIM && a[2] < 4.5 * NL);
  // (where the suit lies near the neck: by the share of it folded, whether to lay it flat at all - a plain neck's few turned triangles are left as they are)
  const near = S.pos.map((v, i) => { if (!inZ[i]) return false; const d = v.clone().sub(NJ), h = d.dot(NU); return h > -.8 * NL && h < (KN_COLLAR + .1) * NL && d.addScaledVector(NU, -h).length() < 1.8 * neckR; });
  // the outermost sheet: its distance over the directions
  const g = new Float64Array(G * G), cell = (x) => Math.max(0, Math.min(G - 1, Math.round((x / LIM + 1) / 2 * (G - 1))));
  for (const [a, b, c] of S.tris) {
    if (!inZ[a] && !inZ[b] && !inZ[c]) continue;
    const k = Math.min(24, 1 + Math.ceil(Math.max(...[[a, b], [b, c], [c, a]].map(([i, j]) => Math.hypot(q[i][0] - q[j][0], q[i][1] - q[j][1]))) / LIM * G));
    for (let i = 0; i <= k; i++) for (let j = 0; i + j <= k; j++) {
      const w0 = i / k, w1 = j / k, w2 = 1 - w0 - w1, v = S.pos[a].clone().multiplyScalar(w0).addScaledVector(S.pos[b], w1).addScaledVector(S.pos[c], w2), h = at(v);
      if (h[3] < LIM) { const o = cell(h[0]) * G + cell(h[1]); if (h[2] > g[o]) g[o] = h[2]; }
    }
  }
  const env = (x, y) => {
    const fx = Math.max(0, Math.min(G - 1.001, (x / LIM + 1) / 2 * (G - 1))), fy = Math.max(0, Math.min(G - 1.001, (y / LIM + 1) / 2 * (G - 1))), i = Math.floor(fx), j = Math.floor(fy); let a = 0, w = 0;
    for (const [di, dj] of [[0, 0], [1, 0], [0, 1], [1, 1]]) { const h = g[(i + di) * G + j + dj], k = (di ? fx - i : 1 - fx + i) * (dj ? fy - j : 1 - fy + j) + 1e-6; if (h > 0) { a += k * h; w += k; } }
    return w ? a / w : 0;
  };
  const nb = Array.from({ length: n }, () => new Set()); for (const [a, b, c] of S.tris) { nb[a].add(b).add(c); nb[b].add(a).add(c); nb[c].add(a).add(b); }
  // what is folded: behind the outer sheet, or in a triangle turned over against the most of them
  const turn = ([a, b, c]) => (q[b][0] - q[a][0]) * (q[c][1] - q[a][1]) - (q[b][1] - q[a][1]) * (q[c][0] - q[a][0]);
  let up = 0; for (const t of S.tris) if (t.every((i) => inZ[i])) up += turn(t);
  const bad = new Uint8Array(n); let nBad = 0;
  for (let i = 0; i < n; i++) if (inZ[i] && q[i][2] < env(q[i][0], q[i][1]) - .12 * NL) bad[i] = 1;
  for (const t of S.tris) if (t.every((i) => inZ[i]) && turn(t) * up < 0) for (const i of t) bad[i] = 1;
  let nNear = 0; for (let i = 0; i < n; i++) if (near[i]) { nNear++; nBad += bad[i]; }
  if (nBad < .3 * nNear) return (S._knFlat = S);
  for (let k = 0; k < 6; k++) { const add = []; for (let i = 0; i < n; i++) if (!bad[i] && inZ[i]) for (const j of nb[i]) if (bad[j]) { add.push(i); break; } for (const i of add) bad[i] = 1; }
  const ids = [...bad.keys()].filter((i) => bad[i] && nb[i].size && [...nb[i]].every((j) => q[j][3] < 1.5 * LIM));
  for (let k = 0; k < 400; k++) for (const i of ids) { let x = 0, y = 0; for (const j of nb[i]) { x += q[j][0]; y += q[j][1]; } q[i][0] = x / nb[i].size; q[i][1] = y / nb[i].size; }
  const pos = S.pos.slice(), mv = new Map();
  for (const i of ids) mv.set(i, env(q[i][0], q[i][1]) || q[i][2]);
  for (let k = 0; k < 8; k++) for (const i of ids) { let a = 0; for (const j of nb[i]) a += mv.get(j) ?? q[j][2]; mv.set(i, .5 * mv.get(i) + .5 * a / nb[i].size); }   // (the ledge of its rim gone too)
  for (const i of ids) { const ph = Math.hypot(q[i][0], q[i][1]), az = Math.atan2(q[i][1], q[i][0]); pos[i] = C.clone().addScaledVector(NU, Math.cos(ph) * mv.get(i)).addScaledVector(X, Math.sin(ph) * Math.cos(az) * mv.get(i)).addScaledVector(Y, Math.sin(ph) * Math.sin(az) * mv.get(i)); }
  // (a triangle still turned over lies on the others: out)
  const own = new Set(ids), tris = S.tris.filter((t) => !(t.some((i) => own.has(i)) && turn(t) * up <= 0));
  return (S._knFlat = { ...S, pos, tris, _clip: undefined, _main: undefined });
}
const KN_COLLAR = .5;   // the suit's collar: this share of the neck up from its joint
function knSuit(p) {   // what is worn under the harness: one plain close suit from a standing collar to the wrists and the ankles (no quilting)
  const { limb: tl } = limbOf('cuirass', 'C'), { NJ, HJ2, neckR } = neckLine(), sideOf = (v) => (v.x >= tl.a.x ? 'L' : 'R');
  // how far the skin's point is from the end of its limb's sleeve or leg (metres, + in)
  const END = { forearm: ['forearm_', 'hand_', FIT_CUFF], shin: ['leg_', 'foot_', .93] };
  const left = (v, part) => { const [j0, j1, e] = END[part], s = sideOf(v), A = joint(j0 + s), B = joint(j1 + s); if (!A || !B) return 1; const d = B.clone().sub(A); return e * d.length() - v.clone().sub(A).dot(d.normalize()); };
  // the collar: up the neck, square to it (lower in front under the chin) - bare skin showed between the helmet and the gorget
  const NU = NJ && HJ2 ? HJ2.clone().sub(NJ) : null, NL = NU ? NU.length() : 0; if (NU) NU.normalize();
  const collar = (v) => { if (!neckR) return 1; const q = v.clone().sub(NJ), s = q.dot(NU); return s > -.5 * NL && q.addScaledVector(NU, -s).length() < 2.2 * neckR ? KN_COLLAR * NL - s : 1; };
  const cut = (v, part) => (part === 'neck' || part === 'head' || part === 'torso' ? collar(v) : part === 'foot' ? left(v, 'shin') : END[part] ? left(v, part) : 1);
  const partOf = (i, S) => { const [bi, bw] = S.w[i]; let k = 0; for (let j = 1; j < 4; j++) if (bw[j] > bw[k]) k = j; return bodyPart(boneNames[bi[k]]); };
  const keep = (v, part) => (part === 'neck' || part === 'head' ? !!neckR && v.clone().sub(NJ).dot(NU) < (KN_COLLAR + .5) * NL : END[part] || part === 'foot' ? cut(v, part) > -MM(60) : true);
  keep.key = 'kn_suit';
  const PARTS = ['torso', 'neck', 'head', 'upper_arm', 'forearm', 'thigh', 'shin', 'foot'];
  // the sleeves' and the legs' ends on one line round (the skin's own smoothing let them wander)
  const snapRim = (q, i, S) => {
    const part = S.part[i] === 'foot' ? 'shin' : S.part[i]; if (!END[part]) return null;
    const d = left(q, part), A = joint(END[part][0] + sideOf(q)), B = joint(END[part][1] + sideOf(q));
    return Math.abs(d) < MM(30) ? q.clone().addScaledVector(B.clone().sub(A).normalize(), d) : null;
  };
  const raw = skinCloth(p, PARTS, keep, { cut, partOf, projW: true, mainOnly: true, rim: true, ownAll: true, sheets: true, thin: true, edge: CLOTH_EDGE, sinkEdge: CLOTH_SINK - 1.5, snapRim, shape: neckR ? (S) => knNeckFlat(S, NJ, NU, NL, neckR) : null });
  // (its ends only - not where the skin's own holes, under the character's briefs, are)
  if (raw[0]?.rim?.loops) { const R = raw[0].rim; R.loops = R.loops.filter((l) => l.some((i) => Math.abs(cut(R.S.pos[i], R.S.part[i])) < MM(12))); }
  const out = freeEdges(raw);
  // the skin past its ends never hidden: the mask's looks are shares of the piece's size, and it is as big as the body -
  // they reached the face, the palms and the feet, holes there
  const past = (v, part) => (part === 'head' ? true : part === 'neck' || part === 'torso' ? collar(v) < 0 : part === 'hand' || part === 'forearm' ? left(v, 'forearm') < 0 : part === 'foot' || part === 'shin' ? left(v, 'shin') < 0 : false);
  past.key = 'kn_past';
  if (out[0]) {
    const bare = bodySkin(new Set([...PARTS, 'hand']), past), free = new Set(bare.lks.flat());
    out[0].mask = new Set([...out[0].mask].filter((k) => !free.has(k))); out[0].maskFree = [...new Set([...(out[0].maskFree || []), ...free])];
  }
  return out;
}
// the wall over a shoulder: along the upper arm from ta (in at the neck) to tz, bA each way from its top, evened out
function knShoulder(side, p, ta, tz, bA) {
  if (!PB['shoulder_' + side] || !PB['arm_' + side]) return null;
  const { limb } = limbOf('rerebrace', side), D = knDeg, up = knAcross(limb, UP);
  const ts = lin(ta, tz, 19), bs = lin(-bA, bA, 53);
  let g = ts.map((t) => bs.map((b) => { const h = castSkin(limb.axis(t), limb.out(up + b), .3 * HEIGHT); return h && skinOf(h, ['Head', 'Hand', 'Jaw']) < .5 ? h.distance : NaN; }));
  const near = g.flatMap((r, i) => r.filter((x, j) => ts[i] > -.2 && ts[i] < .4 && Math.abs(bs[j]) < D(80) && !Number.isNaN(x))), R = near.length ? median(near) : .05 * HEIGHT;
  g = g.map((r) => r.map((x) => (Number.isNaN(x) ? R : Math.min(x, 1.45 * R))));
  g = knBridge(g.map((r) => r.map((_, j) => median([-2, -1, 0, 1, 2].map((q) => r[Math.min(r.length - 1, Math.max(0, j + q))])))), 70);
  g = g.map((r) => r.map((x, j) => Math.max(x, r[r.length - 1 - j] * .97)));   // (the front as the back)
  for (let q = 0; q < 6; q++) g = knBridge(blur(g, 1, false), 1);
  const rg = knGrid(g, ta, tz, -bA, bA);
  return { limb, R, up, P: { faceAt: () => -1 }, r: (t, a) => rg(t, knRel(a, up)) + p.gap * R };
}
function knPauldron(side, p) {   // one dome over the shoulder, a lobe down in front and behind, a flange standing up at the neck
  const D = knDeg, A = p.sector / 2 * Math.PI / 180, F = knShoulder(side, p, p.t0 - .1, p.t1 + .14, A + D(12)); if (!F) return null;
  const { limb, R, up } = F, th = p.thickness * R, acc = new Acc(), tm = p.t0 + .56 * (p.t1 - p.t0), hw = (p.t1 - p.t0) / 2;
  acc.w = knWhole({ [`shoulder_${side}`]: 1 - p.arm_share, [`arm_${side}`]: p.arm_share });
  const q = (a) => Math.min(1, Math.abs(knRel(a, up)) / A), dome = (t, a) => .1 * R * Math.max(0, 1 - ((t - tm) / (1.1 * hw)) ** 2) * (1 - .5 * q(a) ** 2);
  const lo = (a) => p.t0 + (tm - .42 * hw - p.t0) * q(a) ** 2.4, hi = (a) => p.t1 + .16 * hw * Math.max(0, 1 - q(a) / .32) - (p.t1 - tm - .5 * hw) * q(a) ** 2.2;
  // (rounded ends of the lobes: both edges come together there)
  const end = (a) => .8 * hw * Math.max(0, (q(a) - .86) / .14) ** 2.2 * .5;
  knPlate(acc, F, { arc: [up - A, up + A, false], lo: (a) => lo(a) + end(a), hi: (a) => hi(a) - end(a), th, off: dome, roll: { lo: MM(4), hi: MM(4.5), side: MM(4.5) }, rw: MM(14), step: .009, lines: [{ at: 'hi', d: MM(30), w: MM(4), h: MM(1.6) }] });
  if (p.flare > 0) {
    const B = D(74), h0 = p.flare * 1.05 * R, h = (a) => h0 * Math.max(.05, Math.cos(knRel(a, up) / B * Math.PI / 2)) ** .75, ex = .3;   // (its foot on the dome a little in from its edge)
    const foot = (a) => { const t = lo(a) + ex * MM(20) / limb.len; return limb.axis(t).addScaledVector(limb.out(a), F.r(t, a) + dome(t, a) + .5 * th); };
    const G = { R, len: h0, P: { faceAt: () => -1 }, r: () => 0, pt: (v, a, d) => { const o = limb.out(a), H = h(a), x = v * H; return foot(a).addScaledVector(o, .93 * x + .37 * d).addScaledVector(limb.u, -.37 * x - .16 * H * v * v + .93 * d); } };
    knPlate(acc, G, { arc: [up - B, up + B, false], lo: () => 0, hi: () => 1, th, roll: { lo: 0, hi: MM(4.5), side: MM(2) }, rw: MM(12), step: .008 });
  }
  return { side, acc, R };
}
// ------------------------------------------------------------------ the foot
function knFootSkin(side) {   // the skin that goes with the foot: its points at rest and the mask's keys of them
  const foot = PB['foot_' + side]; if (!foot) return null;
  const own = new Set(), pos = [], keys = new Set(), v = new V3(); foot.traverse((b) => { if (b.isBone) own.add(b.name); });
  for (const o of charMeshes) {
    o.updateMatrixWorld(true);
    const P = o.geometry.attributes.position, [si, sw] = ownSkin(o), R0 = o.userData.restPos; if (!si) continue;
    for (let i = 0; i < P.count; i++) {
      let on = 0, tot = 0; for (let k = 0; k < 4; k++) { const x = sw.getComponent(i, k); tot += x; if (x > 0 && own.has(o.skeleton.bones[si.getComponent(i, k)].name)) on += x; }
      if (tot <= 0 || on / tot < .5) continue;
      const q = R0 ? [R0[3 * i], R0[3 * i + 1], R0[3 * i + 2]] : [P.getX(i), P.getY(i), P.getZ(i)];
      keys.add(q.map((c) => Math.round(c * 1000)).join()); pos.push(v.set(...q).applyMatrix4(o.matrixWorld).clone());
    }
  }
  return { pos, keys };
}
// the foot's last: S (F) its upper over the sole, B its ring round the heel, the ankle and the shin up to top x the ankle's height
function knLast(side, p, top = 1.42) {
  const K = knFootSkin(side), J = joint('foot_' + side); if (!K || !J || K.pos.length < 30) return null;
  const T = joint('toe_' + side), g0 = Math.min(...K.pos.map((q) => q.y)), hA = Math.max(.02 * HEIGHT, J.y - g0), th = MM(3), D = knDeg;
  // along the foot: from the heel's skin to the toes'
  let d = T ? T.clone().sub(J).setY(0).normalize() : FRONT.clone();
  const far = (dir) => { const s = K.pos.map((q) => q.clone().sub(J).setY(0).dot(dir)), e = Math.max(...s), m = new V3(); let n = 0; K.pos.forEach((q, i) => { if (s[i] > e - .02 * HEIGHT) { m.add(q); n++; } }); return m.divideScalar(n); };
  d = far(d).sub(far(d.clone().negate())).setY(0).normalize();
  const x = new V3().crossVectors(UP, d), loc = K.pos.map((q) => { const r = q.clone().sub(J); return [r.dot(d), r.dot(x), q.y - g0]; }).filter((q) => q[2] < 1.05 * hA);
  const n = 25, gap = Math.max(MM(3), (p.foot_gap ?? 6) / 100 * .5 * hA), s0 = Math.min(...loc.map((q) => q[0])) - gap - th, s1 = Math.max(...loc.map((q) => q[0])) + gap + th, L = s1 - s0;
  const bin = Array.from({ length: n }, () => [1e9, -1e9, 0]);
  for (const [s, y, z] of loc) { const b = bin[Math.min(n - 1, Math.max(0, Math.round((s - s0) / L * (n - 1))))]; b[0] = Math.min(b[0], y); b[1] = Math.max(b[1], y); b[2] = Math.max(b[2], z); }
  const known = bin.map((b, i) => (b[1] > b[0] ? i : -1)).filter((i) => i >= 0), near = (i) => bin[known.reduce((a, b) => (Math.abs(b - i) < Math.abs(a - i) ? b : a))];
  const soft = (l, k) => { for (let q = 0; q < k; q++) l = l.map((y, i) => (l[Math.max(0, i - 1)] + 2 * y + l[Math.min(l.length - 1, i + 1)]) / 4); return l; }, line = (l) => (u) => { const y = Math.min(n - 1.001, Math.max(0, u * (n - 1))), i = Math.floor(y); return l[i] + (l[i + 1] - l[i]) * (y - i); };
  const mid = line(soft(bin.map((_, i) => (near(i)[0] + near(i)[1]) / 2), 14)), k = (p.foot_width ?? 100) / 100;
  const wide = line(soft(knBridge([soft(bin.map((_, i) => (near(i)[1] - near(i)[0]) / 2), 1)], 30)[0], 3)), tall = line(soft(bin.map((_, i) => near(i)[2]), 2));
  const round = (u, a, b) => Math.sqrt(Math.max(1e-4, 1 - Math.max(0, (u - a) / (b - a)) ** 2.3)), toe = (u) => round(u, .74, 1), heel = (u) => round(1 - u, .86, 1);
  const W = (u) => (wide(u > .74 ? .74 : u < .14 ? .14 : u) + gap + th) * k * toe(u) * heel(u), sole = MM(13), hT = Math.max(tall(.8), .3 * hA) + gap;
  const Hh = (u) => { const e = hT + (1.02 * hA - hT) * knStep(.74, .3, u) ** 1.15; return sole + (Math.max(e, u > .3 && u < .9 ? tall(u) + gap : 0) - sole) * round(u, .78, 1); };
  const spring = (u) => MM(p.foot_spring ?? 6) * knStep(.68, 1, u);
  const at = (u, y, z) => J.clone().setY(g0 + z + spring(u)).addScaledVector(d, s0 + u * L).addScaledVector(x, y), pw = (v2, e) => Math.sign(v2) * Math.abs(v2) ** e;
  const S = (u, a) => at(u, mid(u) + W(u) * pw(Math.cos(a), .8), sole + (Hh(u) - sole) * pw(Math.max(0, Math.sin(a)), .8));
  const nose = d.clone().addScaledVector(UP, .25).normalize(), N = (u, a) => { const e = .012, v = Math.min(.985, Math.max(.02, u)), b = Math.min(Math.PI - .05, Math.max(.05, a)), m = S(v + e, b).sub(S(v - e, b)).cross(S(v, b + e).sub(S(v, b - e))).normalize(); if (m.dot(S(v, b).sub(at(v, mid(v), sole))) < 0) m.negate(); return m.lerp(nose, knStep(.95, .996, u)).normalize(); };   // (all one way at the toe's tip: it closes)
  const R = W(.6), F = { R: 1.2 * R, len: L, P: { faceAt: () => -1 }, r: () => 0, pt: (u, a, r) => S(u, a).addScaledVector(N(u, a), r) };
  const foot = knWhole({ [`foot_${side}`]: 1 }), tip = knWhole(PB['toe_' + side] ? { [`toe_${side}`]: .85, [`foot_${side}`]: .15 } : { [`foot_${side}`]: 1 });
  // round the heel and the ankle: at each height the last's outline from the ankle's axis, above it the skin's
  const O = J.clone(), uJ = -s0 / L, nz = 13, na = 73, z1 = top * hA, dir = (a) => d.clone().multiplyScalar(-Math.cos(a)).addScaledVector(x, Math.sin(a));   // (a: from the heel)
  const inside = (u, y, z) => { if (u < 0 || u > 1) return false; const h = Hh(u), q = (z - sole) / Math.max(1e-6, h - sole); return q < 1 && Math.abs(y - mid(u)) < W(u) * (1 - Math.max(0, q) ** 2.5) ** .4; };
  let g = lin(sole, z1, nz).map((z) => lin(0, TAU, na).slice(0, -1).map((a) => {
    let r = 0; const c = -Math.cos(a) / L, y = Math.sin(a); for (let q = 0; q < L; q += .01 * L) if (inside(uJ + q * c, q * y, z)) r = q + .01 * L;
    const h = castSkin(O.clone().setY(g0 + Math.max(z, .95 * hA)), dir(a), 2.2 * R); const w = h && SKIN_VERTS < Infinity ? castAll(O.clone().setY(g0 + Math.max(z, .95 * hA)), dir(a), h.distance + .02 * HEIGHT).filter((q2) => q2.face.a >= SKIN_VERTS).at(-1) : null;   // (over the leggings worn under it)
    return Math.max(r, z > .6 * hA && h ? Math.min(Math.max(h.distance, w ? w.distance : 0), 1.6 * R) + gap : 0);
  }));
  g = blur(g, 2).map((r) => [...r, r[0]]);
  const rg = knGrid(g, sole, z1, 0, TAU), B = { R, len: 1, P: { faceAt: () => -1 }, r: (z, a) => rg(z, ((a % TAU) + TAU) % TAU), pt: (z, a, r) => O.clone().setY(g0 + z).addScaledVector(dir(a), r) };
  return { K, J, side, d, x, L, R, W, mid, at, sole, hA, g0, th, F, B, foot, tip, dir };
}
function knSole(acc, X, over = MM(4), high = 0) {   // (over: how far it stands out round the upper; high: thicker by so much)
  const { side, at, mid, W, sole, L, R, foot } = X;
  const su = [0, .008, .03, .06, .1, ...lin(.15, .85, 15), .9, .94, .97, .992, 1], sy = lin(-1, 1, 7);   // the sole, bending with the toes
  acc.w = (i) => (i >= 0 ? knWhole(PB['toe_' + side] ? { [`foot_${side}`]: 1 - .85 * knStep(.6, .76, su[i]), [`toe_${side}`]: .85 * knStep(.6, .76, su[i]) } : { [`foot_${side}`]: 1 })() : foot());
  const so = (i, j, z) => at(su[i], mid(su[i]) + sy[j] * (W(su[i]) + over), z);
  knSheet(acc, su.length, sy.length, false, (i, j) => so(i, j, -high), (i, j) => so(i, j, sole), (i, j) => [su[i] * L / LOOK.U, sy[j] * R / LOOK.U], (i) => i, LEATHER, 'backing');
}
function knSabaton(side, p) {   // a round toe cap, lames up the instep, the heel's plate, a lame round the ankle, on a sole
  const X = knLast(side, p); if (!X) return null;
  const { K, R, F, B, th, hA, sole, foot, tip } = X, D = knDeg, acc = new Acc();
  const arc = [.01, Math.PI - .01, false], bow = (a) => .035 * Math.sin(a);
  acc.w = tip; knPlate(acc, F, { arc, lo: (a) => .64 + bow(a), hi: () => .996, th, roll: { lo: 0, hi: 0, side: MM(2.5) }, rw: MM(10) });
  const m = Math.max(1, Math.min(6, Math.round(p.plates ?? 3))), a0 = .27, a1 = .7, step = (a1 - a0) / m;
  for (let i = 0; i < m; i++) {   // (each over the next one towards the toes)
    const u0 = a0 + i * step; acc.w = i === m - 1 && m > 1 ? knWhole({ [`foot_${side}`]: .6, ...(PB['toe_' + side] ? { [`toe_${side}`]: .4 } : {}) }) : foot;
    knPlate(acc, F, { arc, lo: (a) => u0 - (i ? .3 * step : 0) + bow(a), hi: (a) => u0 + step + bow(a), th, off: (t, a, v) => 1.15 * th * (i ? v : 1), roll: { lo: 0, hi: MM(3.5), side: MM(1.5) }, rw: MM(10) });
  }
  acc.w = foot; knPlate(acc, B, { arc: [-D(118), D(118), false], lo: () => .8 * sole, hi: (a) => hA * (.94 + .1 * Math.cos(a)), th, roll: { lo: 0, hi: MM(3), side: MM(2) }, rw: MM(9), step: .009 });
  acc.w = knWhole({ [`foot_${side}`]: .5, [`leg_${side}`]: .5 });
  knPlate(acc, B, { arc: [0, TAU, true], lo: (a) => hA * (.9 + .04 * Math.cos(a)), hi: () => 1.36 * hA, th: .8 * th, off: () => 1.1 * th, roll: { lo: MM(3), hi: 0 }, rw: MM(9), step: .008 });
  knSole(acc, X);
  return { side, acc, R, mask: K.keys };
}
// ------------------------------------------------------------------ the hand
function knHandBack(H, side) {
  // the back of the hand seen from over it: how high the glove stands at each place, evened out - the plate's bed
  const roots = ['index', 'middle', 'ring', 'pinky'].map((f) => joint(`${f}1_${side}`)).filter(Boolean);
  const { along, across, back, J } = H, uvh = H.pos.map((q) => { const v = q.clone().sub(J); return [v.dot(along), v.dot(across), v.dot(back)]; });
  if (roots.length < 2) return null;
  const kn = roots.map((q) => { const v = q.clone().sub(J); return [v.dot(along), v.dot(across)]; }), xs = kn.map((q) => q[1]), pitch = Math.abs(xs[0] - xs.at(-1)) / (xs.length - 1), x0 = Math.min(...xs) - .5 * pitch, x1 = Math.max(...xs) + .5 * pitch, sK = kn.reduce((s, q) => s + q[0], 0) / kn.length, sa = .04 * sK, len = sK - sa;
  const ns = 15, nx = 13, S = lin(sa - .1 * len, sK + .3 * len, ns), X = lin(x0, x1, nx), up = H.tris.filter(([a, b, c]) => H.n[a].dot(back) + H.n[b].dot(back) + H.n[c].dot(back) > .3);
  let g = S.map((s) => X.map((x) => {
    let h = NaN;
    for (const t of up) {
      const [A, B, C] = t.map((i) => uvh[i]), D = (B[1] - C[1]) * (A[0] - C[0]) + (C[0] - B[0]) * (A[1] - C[1]); if (Math.abs(D) < 1e-12) continue;
      const u = ((B[1] - C[1]) * (s - C[0]) + (C[0] - B[0]) * (x - C[1])) / D, v = ((C[1] - A[1]) * (s - C[0]) + (A[0] - C[0]) * (x - C[1])) / D;
      if (u >= -1e-6 && v >= -1e-6 && u + v <= 1 + 1e-6) { const z = u * A[2] + v * B[2] + (1 - u - v) * C[2]; if (!(z <= h)) h = z; }
    }
    return h;
  }));
  const known = g.flat().filter((h) => !Number.isNaN(h)), md = median(known); g = g.map((r) => { const l = r.map((h, j) => [h, j]).filter(([h]) => !Number.isNaN(h)); return r.map((h, j) => (!Number.isNaN(h) ? h : l.length ? l.reduce((m, q) => (Math.abs(q[1] - j) < Math.abs(m[1] - j) ? q : m))[0] : md)); });
  // (an even plate: never under the hand, no dents of the skin)
  let e = g; for (let q = 0; q < 6; q++) e = e.map((r, i) => r.map((_, j) => { let s = 0, w = 0; for (const [di, dj, c] of [[0, 0, 2], [1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1]]) { const y = e[Math.min(ns - 1, Math.max(0, i + di))][Math.min(nx - 1, Math.max(0, j + dj))]; s += c * y; w += c; } return s / w; }));
  e = e.map((r, i) => r.map((h, j) => Math.max(h, g[i][j]))); for (let q = 0; q < 2; q++) e = e.map((r, i) => r.map((h, j) => (r[Math.max(0, j - 1)] + 2 * h + r[Math.min(nx - 1, j + 1)] + e[Math.max(0, i - 1)][j] + e[Math.min(ns - 1, i + 1)][j]) / 6));
  // (narrower at the wrist, as the hand is)
  const R = (x1 - x0) / 2, xc = (x0 + x1) / 2, place = (t, a) => xc + (a * R - xc) * (.7 + .3 * knStep(0, .85, t)), rg = knGrid(e, -.1, 1.3, x0, x1);
  const F = { R, len, P: { faceAt: () => -1 }, r: (t, a) => rg(t, place(t, a)), pt: (t, a, r) => J.clone().addScaledVector(along, sa + t * len).addScaledVector(across, place(t, a)).addScaledVector(back, r) };
  return { F, xs, pitch, arc: [x0 / R, x1 / R, false] };
}
function knGauntlet(side, p) {   // the hand and the four fingers in fine metal, lames round every joint, a plate over the back with a scalloped edge
  const H0 = handSkin(side); if (!H0) return null;
  const Rh = .08 * H0.size, gap = p.gap * Rh, th = Math.max(.02, p.thickness) * Rh * .9, H = gloveHand(H0, 1.5 * (gap + th)), acc = new Acc(); H.side = side;
  acc.w = (q) => q.direct;
  // (under the lames the glove draws in: it came through them where a joint bends)
  const sunk = H.pos.map((q, i) => {
    const [f, k] = H.seg[i]; if (f === 'hand' || (f === 'thumb' && k === 1)) return q;
    const a = joint(`${f}${k}_${side}`), first = k === (f === 'thumb' ? 2 : 1), x = first ? q.clone().sub(a).dot(H.fingerDir(f, k)) / (1.6 * Rh) : 1;
    return q.clone().addScaledVector(H.n[i], -(k === 3 ? 3.4 : 1.6) * th * Math.min(1, Math.max(0, x)));
  });
  shellOf(acc, H, H.tris.map((_, t) => t), gap, .8 * th, PLATE, 'plate', (i) => ({ direct: H.w[i] }), (i) => sunk[i]);
  const lift = gap + .8 * th, wide = (l, q) => l[Math.max(0, Math.min(l.length - 1, Math.round(q * (l.length - 1))))];
  for (const f of FINGERS) {
   const J = [];   // (each joint's lie and its ovals, then the lames: the ovals meet at the joints)
   for (let k = f === 'thumb' ? 2 : 1; k <= 3; k++) {
    const key = `${f}${k}_${side}`; if (!PB[key]) continue;
    const mine = H.pos.map((_, i) => i).filter((i) => H.seg[i][0] === f && H.seg[i][1] === k); if (mine.length < 6) continue;
    const a = joint(key), d = H.fingerDir(f, k), nx = joint(`${f}${k + 1}_${side}`), up = H.backOf[mine[0]].clone().addScaledVector(d, -H.backOf[mine[0]].dot(d)).normalize(), sd = new V3().crossVectors(d, up);
    const loc = mine.map((i) => { const v = H.pos[i].clone().sub(a); return [v.dot(d), v.dot(sd), v.dot(up)]; }), far = Math.max(...loc.map((q) => q[0])), L = nx ? nx.clone().sub(a).dot(d) : far;
    // the finger's own oval at two places of the joint: its middle and half sizes (the web beside a knuckle left out)
    const oval = (u0, u1) => {
      let l = loc.filter((q) => q[0] > u0 * L && q[0] < u1 * L); if (l.length < 6) l = loc;
      const x = l.map((q) => q[1]).sort((m, n) => m - n), y = l.map((q) => q[2]).sort((m, n) => m - n), x0 = wide(x, .04), x1 = wide(x, .96), y0 = wide(y, .04), y1 = wide(y, .96);
      return [(x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2];
    };
    const tip = !nx, A = oval(.2, .6), B = oval(tip ? .35 : .6, tip ? .75 : 1); for (const c of [2, 3]) A[c] = Math.min(A[c], 1.2 * B[c]);
    J.push({ k, key, a, d, up, sd, far, L, tip, M: A.map((m, c) => (m + B[c]) / 2), S: A, E: B });
   }
   J.forEach((q, i) => { if (i) { const j = J[i - 1].E.map((m, c) => (m + q.S[c]) / 2); J[i - 1].E = j; q.S = j; } });
   for (const { key, a, d, up, sd, far, L, tip, S, M, E } of J) {
    const at = (s) => { const x = Math.min(1, Math.max(0, s / L)); return x < .5 ? S.map((m, c) => m + (M[c] - m) * 2 * x) : M.map((m, c) => m + (E[c] - m) * (2 * x - 1)); };
    const n = tip ? 1 : 2, end = tip ? far + lift + 1.2 * th : 1.06 * L, b0 = -.05 * L, m = 25;
    acc.w = knWhole({ [key]: 1 });
    for (let q = n - 1; q >= 0; q--) {   // (each lame over the one beyond it)
      const s0 = b0 + (end - b0) * q / n, s1 = b0 + (end - b0) * (q + 1) / n + (q < n - 1 ? .06 * L : 0), w = .16 * (s1 - s0), h = .8 * th;
      const rows = tip ? [...lin(s0, .5 * far, 3), ...lin(.55, .97, 6).map((x) => x * end), .992 * end, end] : [...lin(s0, s1 - w, 4), ...[.2, .5, .8, 1].map((x) => s1 - w + x * w)], z = (s) => lift + (tip ? 0 : 1.25 * th * Math.min(1, Math.max(0, (s - s0) / (.8 * (s1 - s0)))));   // (its end over the next one's start)
      const shut = (s) => (tip && s > .5 * end ? Math.sqrt(Math.max(1e-4, 1 - ((s - .5 * end) / (.5 * end)) ** 2.2)) : 1);
      const pt = (i, j, o) => {
        const s = rows[i], [cx, cy, hx, hy] = at(s), c = shut(s), e = z(s) + (o ? th + (tip ? 0 : knBead(s1 - s, w, h)) : 0), g = TAU * j / (m - 1);
        return a.clone().addScaledVector(d, s - (tip && !o && i > rows.length - 3 ? .5 * th : 0)).addScaledVector(sd, cx + (hx + e) * c * Math.sin(g)).addScaledVector(up, cy + (hy + e) * c * Math.cos(g));
      };
      knSheet(acc, rows.length, m, true, (i, j) => pt(i, j, 0), (i, j) => pt(i, j, 1), (i, j) => [rows[i] / LOOK.U, TAU * j / (m - 1) * M[2] / LOOK.U], () => -1);
    }
   }
  }
  const Bk = knHandBack(H, side);
  if (Bk) {
    const { F, xs, pitch, arc } = Bk, { R, len } = F;
    const arch = (a) => .3 * pitch / len * Math.sqrt(Math.max(0, 1 - (Math.min(...xs.map((x) => Math.abs(x - a * R))) / (.52 * pitch)) ** 2)), cut = [0, .3, .62, 1];
    acc.w = knWhole({ [`hand_${side}`]: 1 });
    for (let b = 0; b < 3; b++) knPlate(acc, F, { arc, lo: () => cut[b] - (b ? .06 : 0), hi: (a) => cut[b + 1] + (b === 2 ? arch(a) - .02 : 0), th, off: () => lift + (2.6 - .6 * b) * th, roll: { lo: 0, hi: .9 * th, side: .8 * th }, rw: .16 * pitch, step: .12 * pitch });
  }
  // the cuff at the wrist, its rim rolled; the bracer goes over it or into it
  const { limb } = limbOf('bracer', side), ta = 1 - Math.max(.05, p.cuff), tb = 1.08, F = knWall('kn_cuff' + side, limb, PIECES.bracer.foreign, { ...p, gap: .05 }, ta - .04, tb + .02), tc = .035 * F.R;
  acc.w = weigher('limb', PB['forearm_' + side], .3);
  knPlate(acc, F, { arc: [0, TAU, true], lo: () => ta, hi: () => tb, th: tc, off: (t, a, x) => p.flare * .4 * F.R * (1 - x) ** 2, roll: { lo: MM(3), hi: MM(2) }, rw: MM(8) });
  return { side, acc, R: F.R, mask: H0.skinKeys };
}

// ------------------------------------------------------------------ the styles and what builds each piece
const KN_BASE = { harness: 'knight', surface: 'plates', material: 'steel', trim: '', plates: 1, relief: 0, hammer: .05, wear: 0, rivets: 0, hinges: false, mail_under: false, stitch: false,
  sector: 360, buckle: true, cell: 5, gap: 7, thickness: 4, rigidity: 1 };
const KN_SET = {
  bracer: { t0: 12, t1: 96, top_cut: 14, bottom_cut: 0, flare: .9, straps: 0 },
  rerebrace: { t0: 16, t1: 88, top_cut: 8, bottom_cut: 0, flare: 0, straps: 1 },
  cuisse: { t0: 17, t1: 88, top_cut: 13, bottom_cut: 6, flare: 0, straps: 2 },
  greave: { t0: 16, t1: 96, top_cut: 10, bottom_cut: 7, flare: .7, straps: 2 },
  elbow: { elbow: 'elbow_knight', limb_gap: 7, made_slide: 0, made_twist: 0, made_size: 100, wing: 60, straps: 0, press_in: 14 },
  cuirass: { form: 'knight', t0: 12, t1: 100, neckline: 9, point: 6, waist: 1, ridge: 0, straps: 2, thickness: 2.6, gap: 6, press_in: 25, limb_keep: 0, spaulders: 0, mail_under: false, anatomy: 0 },
  gorget: { gorget_lames: 2, gorget_low: 40, gorget_high: 60, bevor: false, straps: 0, gap: 6 },
  tassets: { t0: -46, t1: 19, plates: 5, flare: .22, straps: 1, gap: 7, thickness: 2.6, splits: 0, folds: 0 },
  pauldron: { t0: -46, t1: 52, sector: 226, flare: .8, arm_share: .55, straps: 0, gap: 8, plates: 1, cap: 1 },
  footwear: { footwear: 'foot_knight', foot_gap: 6, foot_keep: 20, foot_spring: 6, foot_width: 100, plates: 3, straps: 0 },
  glove: { glove: 'plate_fingers', straps: 0, cuff: 10, flare: .2, thickness: 7, gap: 2 },
  codpiece: { codpiece: 'cod_plate', cod_size: 100, cod_proj: 100, cod_top: 0, cod_belt: false, straps: 0, gap: 7, thickness: 3.4, press_in: 30 },
  poleyn: { poleyn: 'poleyn_knight', limb_gap: 7, made_slide: 0, made_twist: 0, made_size: 100, wing: 0, straps: 2, press_in: 16 },
};
const knStyle = (k) => ({ ...KN_BASE, ...KN_SET[k] });
function knightStyles(ST) {
  Object.defineProperty(ST.limb, 'knight', { enumerable: true, get: () => knStyle(S.piece) });   // (each limb's piece its own)
  ST.elbow.elbow_knight = knStyle('elbow'); ST.poleyn.poleyn_knight = knStyle('poleyn');
  ST.footwear.foot_knight = knStyle('footwear'); ST.glove.glove_knight = knStyle('glove');
  ST.cuirass.knight = knStyle('cuirass'); ST.tassets.knight = knStyle('tassets'); ST.codpiece.knight = knStyle('codpiece');
  ST.undercloth = { cloth_arming: { cloth_style: 'arming', cloth_quilt: false, quilt_lines: false, cloth: '#3a332d', tint: '#2f2923', gap: 0, thickness: .5, relief: .15 }, ...ST.undercloth };
  ST.pauldron = { lames: { surface: 'plates', material: 'steel' }, knight: knStyle('pauldron') }; ST.gorget = { lames: { surface: 'plain', material: 'steel' }, knight: knStyle('gorget') };
}
// the sliders each piece answers to (the others mean nothing to it: not shown)
const KN_ALL = ['wear', 'hammer'], KN_LIMB = ['t0', 't1', 'gap', 'thickness', 'top_cut', 'limb_keep', 'press_in', 'rigidity'];
const KN_ROWS = {
  bracer: [...KN_LIMB, 'flare'], rerebrace: [...KN_LIMB, 'straps'], cuisse: [...KN_LIMB, 'bottom_cut', 'straps'], greave: [...KN_LIMB, 'bottom_cut', 'flare', 'straps'],
  elbow: ['limb_gap', 'made_slide', 'made_twist', 'made_size', 'wing', 'thickness', 'press_in'], poleyn: ['limb_gap', 'made_slide', 'made_twist', 'made_size', 'wing', 'thickness', 'press_in', 'straps'],
  cuirass: ['t0', 'neckline', 'point', 'waist', 'ridge', 'gap', 'thickness', 'press_in', 'straps'], gorget: ['gorget_low', 'gorget_high', 'gap', 'thickness'],
  tassets: ['t0', 't1', 'plates', 'flare', 'gap', 'thickness', 'press_in', 'straps'], pauldron: ['t0', 't1', 'sector', 'flare', 'gap', 'thickness', 'press_in', 'arm_share'],
  codpiece: ['cod_size', 'cod_proj', 'cod_top', 'gap', 'thickness', 'press_in'],
  footwear: ['foot_gap', 'foot_width', 'foot_spring', 'plates'], glove: ['cuff', 'flare', 'gap', 'thickness'], helmet: ['gap', 'thickness'],
};
function knightRows(SPEC) {   // (the panel's groups and rows, each by its own rule unless a piece of the harness is made)
  for (const g of SPEC) {
    const was = g[3]; g[3] = () => (isKnight(S.p) ? g[2].some((sp) => sp[7]()) : !was || was());
    for (const sp of g[2]) { const own = sp[7]; sp[7] = () => (isKnight(S.p) ? KN_ALL.includes(sp[0]) || KN_ROWS[S.piece].includes(sp[0]) : !own || own()); }
  }
}
function knightPanel() {   // the choices beside the sliders that are not the harness's: its surface, how it opens, the mail under it
  const on = isKnight(S.p), none = (el) => { if (el && on) el.hidden = true; };
  $('surfSeg').parentElement.hidden = on;
  for (const id of ['lowRow', 'r_stitch', 'r_auto_shoulder', 'r_mail_under', 'r_skin_weld', 'openRow', 'closeRow', 'r_hinges', 'shRow', 'r_wrap', 'r_front_panel', 'r_hem_band', 'r_bevor']) none($(id));
  const cb = $('i_cod_belt'); if (cb) cb.closest('label').hidden = on;
}
function knightPiece(kind, sides, p) {
  if (p.harness !== 'knight') return setPiece2(kind, sides, p);   // (armour_sets.js)
  const one = { bracer: knBracer, rerebrace: knRerebrace, cuisse: knCuisse, greave: knGreave, elbow: knElbow, poleyn: knPoleyn, pauldron: knPauldron, footwear: knSabaton, glove: knGauntlet }[kind];
  const all = { cuirass: knCuirass, gorget: knGorget, tassets: knTassets, codpiece: knBrayette }[kind];
  if (all) return all(p);
  return one ? sides.map((side) => one(side, p)).filter(Boolean) : null;
}
