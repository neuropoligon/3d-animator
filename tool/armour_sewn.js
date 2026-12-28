// Sewn clothes: a shirt, a tunic, a dress, a skirt cut as cloth is cut - a loose smooth bag with sleeves round the body,
// open at the neck, the cuffs and the hem - and let fall onto it (cloth_settle.js). The skin's own form is not in it: a
// garment blown up from the skin showed every muscle, had no spare cloth and stood like a shell.
// Part of armour_gen_editor.html (its scope: THREE, bodyGeo, joint, limbOf, Acc, MM, ...), put in at /*@@SEWN@@*/.
const SEWN_CELL = 13, SEWN_NODE = 10, SEWN_COARSE = 26;   // mm: the cloth's triangles; the body's distance; the bag's field

// what the cloth falls on: the skin and the outsides only of what is worn on it (a worn piece is a thin shell, its inside
// wall facing the skin: a point between the two walls was pushed on in, a shirt's skirt went in under the trousers' belt)
let fallGeo = null, fallFor = null;
function fallBody(G) {
  if (fallFor === G) return fallGeo;
  const ix = G.index.array, PA = G.attributes.position, sk = [], worn = [], A = new V3(), B = new V3(), C = new V3(), Q = { point: new V3(), distance: 0, faceIndex: -1 };
  for (let f = 0; f < ix.length; f += 3) (ix[f] < SKIN_VERTS ? sk : worn).push(ix[f], ix[f + 1], ix[f + 2]);
  const make = (idx) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', PA); g.setIndex(idx); g.computeBoundsTree(); return g; };
  if (!worn.length) { fallFor = G; return (fallGeo = G); }
  const S = make(sk), keep = [];
  for (let f = 0; f < worn.length; f += 3) {
    A.fromBufferAttribute(PA, worn[f]); B.fromBufferAttribute(PA, worn[f + 1]); C.fromBufferAttribute(PA, worn[f + 2]);
    const M = A.clone().add(B).add(C).multiplyScalar(1 / 3), N = B.sub(A).cross(C.sub(A)), c = S.boundsTree.closestPointToPoint(M, Q);
    if (!c || M.sub(c.point).dot(N) > 0) keep.push(worn[f], worn[f + 1], worn[f + 2]);
  }
  fallFor = G; fallGeo = make(sk.concat(keep)); return fallGeo;
}
// pleats round a waist: how far out the cloth is at an angle (0..1), n of them, no two alike
const pleat = (a, n, ph = 0) => { const x = n * a + .55 * Math.sin(3 * a + 1.3 + ph) + .4 * Math.sin(7 * a + .4 + ph); return .5 + .5 * Math.cos(x); };

// how far a place is from the body and what is worn on it (the way out too), read from a grid filled where it is asked
let gridOf = null, gridFor = null;
function bodyGrid() {
  const G = fallBody(bodyGeo); if (gridFor === G) return gridOf;
  const h = MM(SEWN_NODE), m = .2 * HEIGHT, bb = new THREE.Box3().setFromBufferAttribute(G.attributes.position), o = bb.min.clone().subScalar(m), sz = bb.max.clone().addScalar(m).sub(o);
  const nx = Math.ceil(sz.x / h) + 1, ny = Math.ceil(sz.y / h) + 1, nz = Math.ceil(sz.z / h) + 1, D = new Float32Array(nx * ny * nz).fill(NaN);
  const ix = G.index.array, PA = G.attributes.position, Q = { point: new V3(), distance: 0, faceIndex: -1 }, P = new V3(), A = new V3(), B = new V3(), C = new V3();
  const exact = (x, y, z) => {
    P.set(x, y, z); const c = G.boundsTree.closestPointToPoint(P, Q), f = 3 * c.faceIndex;
    A.fromBufferAttribute(PA, ix[f]); B.fromBufferAttribute(PA, ix[f + 1]).sub(A); C.fromBufferAttribute(PA, ix[f + 2]).sub(A); B.cross(C).normalize();
    const dot = (x - c.point.x) * B.x + (y - c.point.y) * B.y + (z - c.point.z) * B.z;
    return dot < 0 && -dot >= .55 * c.distance ? -c.distance : c.distance;
  };
  const less = (x, y, z) => { const s = exact(x, y, z); return s - over(); };
  const over = () => (ix[3 * Q.faceIndex] >= SKIN_VERTS ? MM(8) : 0);   // (a worn piece a little thicker: a buckle's corner came through)
  const node = (i, j, k) => { const q = (k * ny + j) * nx + i, d = D[q]; return d === d ? d : (D[q] = less(o.x + i * h, o.y + j * h, o.z + k * h)); };
  // out = [nearest point, way out, distance]; false far outside the grid
  const at = (x, y, z, out) => {
    const u = (x - o.x) / h, v = (y - o.y) / h, w = (z - o.z) / h, i = Math.floor(u), j = Math.floor(v), k = Math.floor(w);
    if (i < 0 || j < 0 || k < 0 || i >= nx - 1 || j >= ny - 1 || k >= nz - 1) return false;
    const a = u - i, b = v - j, c = w - k, d000 = node(i, j, k), d100 = node(i + 1, j, k), d010 = node(i, j + 1, k), d110 = node(i + 1, j + 1, k), d001 = node(i, j, k + 1), d101 = node(i + 1, j, k + 1), d011 = node(i, j + 1, k + 1), d111 = node(i + 1, j + 1, k + 1);
    const e00 = d000 + (d100 - d000) * a, e10 = d010 + (d110 - d010) * a, e01 = d001 + (d101 - d001) * a, e11 = d011 + (d111 - d011) * a, f0 = e00 + (e10 - e00) * b, f1 = e01 + (e11 - e01) * b, d = f0 + (f1 - f0) * c;
    const gx = ((d100 - d000) * (1 - b) + (d110 - d010) * b) * (1 - c) + ((d101 - d001) * (1 - b) + (d111 - d011) * b) * c, gy = (e10 - e00) * (1 - c) + (e11 - e01) * c, gz = f1 - f0, l = Math.sqrt(gx * gx + gy * gy + gz * gz);
    if (l < 1e-9) return false;
    out[3] = gx / l; out[4] = gy / l; out[5] = gz / l; out[6] = d; out[0] = x - d * out[3]; out[1] = y - d * out[4]; out[2] = z - d * out[5];
    return true;
  };
  const dist = (x, y, z) => { const i = Math.round((x - o.x) / h), j = Math.round((y - o.y) / h), k = Math.round((z - o.z) / h); return i < 0 || j < 0 || k < 0 || i >= nx || j >= ny || k >= nz ? .2 * HEIGHT : node(i, j, k); };
  const near = (x, y, z, out) => {   // (the nearest place itself, not from the grid)
    const s = exact(x, y, z), c = Q.point, d = Math.abs(s), k = s < 0 ? -1 : 1; out[0] = c.x; out[1] = c.y; out[2] = c.z; out[6] = s;
    if (d > 1e-7) { out[3] = k * (x - c.x) / d; out[4] = k * (y - c.y) / d; out[5] = k * (z - c.z) / d; } else { out[3] = B.x; out[4] = B.y; out[5] = B.z; }
    const w = over(); if (w) { out[0] += w * out[3]; out[1] += w * out[4]; out[2] += w * out[5]; out[6] -= w; } return true;
  };
  gridFor = G; return (gridOf = { at, dist, exact, near });
}

// ---- the bag's mesh: {P: [V3], T: [[a, b, c]]}
// where a field (< 0 inside) crosses zero, one point a cell (surface nets): even triangles, no slivers
function netsOf(f, lo, dims, h) {
  const [nx, ny, nz] = dims, F = new Float32Array(nx * ny * nz), id = new Int32Array(nx * ny * nz).fill(-1), at = (i, j, k) => (k * ny + j) * nx + i, P = [], T = [];
  for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) F[at(i, j, k)] = f(lo.x + i * h, lo.y + j * h, lo.z + k * h);
  const co = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]], ed = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]];
  for (let k = 0; k < nz - 1; k++) for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    let x = 0, y = 0, z = 0, n = 0;
    for (const [a, b] of ed) {
      const A = co[a], B = co[b], fa = F[at(i + A[0], j + A[1], k + A[2])], fb = F[at(i + B[0], j + B[1], k + B[2])]; if ((fa < 0) === (fb < 0)) continue;
      const s = fa / (fa - fb); x += A[0] + (B[0] - A[0]) * s; y += A[1] + (B[1] - A[1]) * s; z += A[2] + (B[2] - A[2]) * s; n++;
    }
    if (n) { id[at(i, j, k)] = P.length; P.push(new V3(lo.x + (i + x / n) * h, lo.y + (j + y / n) * h, lo.z + (k + z / n) * h)); }
  }
  const quad = (a, b, c, d, flip) => { if (a < 0 || b < 0 || c < 0 || d < 0) return; const q = flip ? [a, d, c, b] : [a, b, c, d];
    if (P[q[0]].distanceToSquared(P[q[2]]) <= P[q[1]].distanceToSquared(P[q[3]])) T.push([q[0], q[1], q[2]], [q[0], q[2], q[3]]); else T.push([q[1], q[2], q[3]], [q[1], q[3], q[0]]); };
  for (let k = 1; k < nz - 1; k++) for (let j = 1; j < ny - 1; j++) for (let i = 1; i < nx - 1; i++) {
    const a = F[at(i, j, k)] < 0;
    if (a !== F[at(i + 1, j, k)] < 0) quad(id[at(i, j - 1, k - 1)], id[at(i, j, k - 1)], id[at(i, j, k)], id[at(i, j - 1, k)], !a);
    if (a !== F[at(i, j + 1, k)] < 0) quad(id[at(i - 1, j, k - 1)], id[at(i - 1, j, k)], id[at(i, j, k)], id[at(i, j, k - 1)], !a);
    if (a !== F[at(i, j, k + 1)] < 0) quad(id[at(i - 1, j - 1, k)], id[at(i, j - 1, k)], id[at(i, j, k)], id[at(i - 1, j, k)], !a);
  }
  return { P, T };
}
// the triangles cut along g = 0 (a point near the line moved onto it: no slivers); within(P): only there
function cutAlong(M, g, within = null) {
  const { P, T } = M, G = P.map(g), near = new Map(), key = (a, b) => (a < b ? a * 4194304 + b : b * 4194304 + a);
  const zero = (a, b) => G[a] / (G[a] - G[b]);
  for (const t of T) for (let q = 0; q < 3; q++) {
    const a = t[q], b = t[(q + 1) % 3]; if (!(G[a] * G[b] < 0)) continue;
    const s = zero(a, b), X = P[a].clone().lerp(P[b], s); if (within && !within(X)) continue;
    const [v, d] = s < .5 ? [a, s] : [b, 1 - s]; if (d < .24 && (!near.has(v) || near.get(v)[0] > d)) near.set(v, [d, X]);
  }
  for (const [v, [, X]] of near) { P[v].copy(X); G[v] = 0; }
  const mid = new Map(), on = new Set(near.keys());
  P.forEach((_, i) => { if (Math.abs(G[i]) < 1e-9 && (!within || within(P[i]))) { G[i] = 0; on.add(i); } });
  const at = (a, b) => {
    if (!(G[a] * G[b] < 0)) return -1; const k = key(a, b); if (mid.has(k)) return mid.get(k);
    const X = P[a].clone().lerp(P[b], zero(a, b)); let i = -1; if (!within || within(X)) { i = P.length; P.push(X); G.push(0); on.add(i); if (M.copy) M.copy(a, b, zero(a, b)); }
    mid.set(k, i); return i;
  };
  const out = [], tag = M.tag ? [] : null;
  T.forEach((t, k) => {
    const m = [0, 1, 2].map((q) => at(t[q], t[(q + 1) % 3])), n = m.filter((x) => x >= 0).length, add = (...x) => { out.push(x); if (tag) tag.push(M.tag[k]); };
    if (!n) { add(...t); return; }
    if (n === 1) { const q = m.findIndex((x) => x >= 0), a = t[q], b = t[(q + 1) % 3], c = t[(q + 2) % 3]; add(a, m[q], c); add(m[q], b, c); return; }
    const q = m.findIndex((x) => x < 0), a = t[(q + 2) % 3], b = t[q], c = t[(q + 1) % 3], ma = m[(q + 1) % 3], mb = m[(q + 2) % 3];   // (a alone; ma on c-a, mb on a-b)
    add(a, mb, ma); if (P[mb].distanceToSquared(P[c]) < P[b].distanceToSquared(P[ma])) { add(mb, b, c); add(mb, c, ma); } else { add(mb, b, ma); add(b, c, ma); }
  });
  M.T = out; if (tag) M.tag = tag; return { G, on };
}
// the side g < 0 off
function trimOff(M, g) {
  const { G } = cutAlong(M, g), P = M.P, keep = (t) => { const s = t.reduce((x, i) => (Math.abs(G[i]) > Math.abs(x) ? G[i] : x), 0); return s > 0; };
  const T = [], tag = M.tag ? [] : null; M.T.forEach((t, k) => { if (keep(t)) { T.push(t); if (tag) tag.push(M.tag[k]); } }); M.T = T; if (tag) M.tag = tag; packMesh(M); return P;
}
function packMesh(M) {   // (the points no triangle has: away)
  const id = new Int32Array(M.P.length).fill(-1), P = []; for (const t of M.T) for (const i of t) if (id[i] < 0) { id[i] = P.length; P.push(M.P[i]); }
  M.T = M.T.map((t) => t.map((i) => id[i])); M.P = P; return id;
}
function biggest(M) {   // its biggest piece alone (a hollow in the body has a skin of its own)
  const up = M.P.map((_, i) => i), root = (i) => { while (up[i] !== i) i = up[i] = up[up[i]]; return i; };
  for (const [a, b, c] of M.T) { up[root(a)] = root(b); up[root(b)] = root(c); }
  const n = new Map(); for (const t of M.T) { const r = root(t[0]); n.set(r, (n.get(r) || 0) + 1); }
  const top = [...n.entries()].sort((a, b) => b[1] - a[1])[0]; if (!top) return M; M.T = M.T.filter((t) => root(t[0]) === top[0]); packMesh(M); return M;
}
// a slit: the cloth parted along g = 0 where within(P); its end stays whole
function slitAlong(M, g, within) {
  const { G, on } = cutAlong(M, g, within), P = M.P, cnt = new Map(), ec = new Map(), key = (a, b) => (a < b ? a + ',' + b : b + ',' + a);
  for (const t of M.T) for (let q = 0; q < 3; q++) { const k = key(t[q], t[(q + 1) % 3]); ec.set(k, (ec.get(k) || 0) + 1); }
  const edgeP = new Set(); for (const [k, c] of ec) { const [a, b] = k.split(',').map(Number); if (c === 1) { edgeP.add(a); edgeP.add(b); } if (on.has(a) && on.has(b)) { cnt.set(a, (cnt.get(a) || 0) + 1); cnt.set(b, (cnt.get(b) || 0) + 1); } }
  const two = new Map(), sideN = new V3();
  for (const i of on) if (cnt.get(i) >= 2 || (cnt.get(i) === 1 && edgeP.has(i))) { two.set(i, P.length); P.push(P[i].clone()); G.push(0); }
  M.T = M.T.map((t) => { const s = t.reduce((x, i) => (Math.abs(G[i]) > Math.abs(x) ? G[i] : x), 0); return s > 0 ? t.map((i) => two.get(i) ?? i) : t; });
  // (a hair apart: at one place the two edges would be sewn again)
  const e = MM(1.2); for (const [a, b] of two) { const X = P[a], g0 = g(X); sideN.set(g(X.clone().add(new V3(e, 0, 0))) - g0, g(X.clone().add(new V3(0, e, 0))) - g0, g(X.clone().add(new V3(0, 0, e))) - g0).normalize(); P[a].addScaledVector(sideN, -MM(.6)); P[b].addScaledVector(sideN, MM(.6)); }
  return two;
}
function edgeLoops(T) {   // the open edges, each a closed line of points in the triangles' own way round
  const ec = new Map(); for (const t of T) for (let q = 0; q < 3; q++) { const a = t[q], b = t[(q + 1) % 3]; if (!ec.delete(b * 4194304 + a)) ec.set(a * 4194304 + b, [a, b]); }
  const nx = new Map(); for (const [a, b] of ec.values()) (nx.get(a) || nx.set(a, []).get(a)).push(b);
  const out = []; for (const s of nx.keys()) while (nx.get(s).length) { const l = [s]; let c = nx.get(s).pop(), g = 0; while (c !== s && nx.get(c) && nx.get(c).length && g++ < 1e5) { l.push(c); c = nx.get(c).pop(); } if (l.length > 2) out.push(l); }
  return out;
}

// ---- the measure of a body for a garment: rows round the torso and the hips, the arms, the neck
let sewnFor = null, sewnM = null;
function limbMid(O, u, far) {
  const e1 = new V3().crossVectors(u, Math.abs(u.y) < .9 ? UP : FRONT).normalize(), e2 = new V3().crossVectors(u, e1), n = 24, C = O.clone(), G = fallBody(bodyGeo), dirs = Array.from({ length: n }, (_, j) => e1.clone().multiplyScalar(Math.cos(j / n * TAU)).addScaledVector(e2, Math.sin(j / n * TAU)));
  for (let it = 0; it < 3; it++) { const r = dirs.map((d) => castOn(G, C, d, far)?.distance ?? 0); if (r.filter((x) => x).length < .8 * n) break; const md = [...r].sort((x, y) => x - y)[n >> 1], q = r.map((x) => Math.min(x || md, Math.max(3 * md, .04 * HEIGHT)));
    let A = 0, x = 0, y = 0; for (let j = 0; j < n; j++) { const k = (j + 1) % n, a = j / n * TAU, b = k / n * TAU, x1 = q[j] * Math.cos(a), y1 = q[j] * Math.sin(a), x2 = q[k] * Math.cos(b), y2 = q[k] * Math.sin(b), c = x1 * y2 - x2 * y1; A += c / 2; x += (x1 + x2) * c / 6; y += (y1 + y2) * c / 6; } C.addScaledVector(e1, x / A).addScaledVector(e2, y / A); }
  return C;
}
function sewnMeasure() {
  if (sewnFor === bodyGeo) return sewnM;
  const { limb: tl } = limbOf('cuirass', 'C'), H = HEIGHT, fr = angAt(tl, FRONT), NA = 72, far = .6 * H;
  const arms = {}, legs = {}; for (const [set, ka, ke, kw, ref, share] of [[arms, 'arm_', 'forearm_', 'hand_', UP.clone().negate(), .75], [legs, 'upleg_', 'leg_', 'foot_', FRONT.clone(), .85]]) for (const s of 'LR') {
    let A = joint(ka + s), E = joint(ke + s), W = joint(kw + s); if (!A || !E || !W) continue;
    if (set === legs) {   // (a leg by the middle of its flesh: a shin's bone lies near its front)
      const l1 = A.distanceTo(E), l2 = E.distanceTo(W), v1 = E.clone().sub(A).normalize(), v2 = W.clone().sub(E).normalize(), near = (P, C) => { const d = C.sub(P); return P.clone().add(d.clampLength(0, .035 * H)); }, a = .4 * l1, b = .86 * l2;
      const T1 = A.clone().addScaledVector(v1, a), T2 = E.clone().addScaledVector(v2, b), E1 = near(E, limbMid(E, v1.clone().add(v2).normalize(), .12 * H)), C1 = near(T1, limbMid(T1, v1, .14 * H)), C2 = near(T2, limbMid(T2, v2, .1 * H));
      A = E1.clone().add(C1.sub(E1).multiplyScalar(l1 / (l1 - a))); W = E1.clone().add(C2.sub(E1).multiplyScalar(l2 / b)); E = E1; }
    const L1 = A.distanceTo(E), L2 = E.distanceTo(W), L = L1 + L2, u1 = E.clone().sub(A).normalize(), u2 = W.clone().sub(E).normalize();
    const place = (P, out) => {   // out: [how far down the arm 0..1 (past its ends beyond), how far off its line]
      const d1 = P.clone().sub(A), a1 = d1.dot(u1), d2 = P.clone().sub(E), a2 = d2.dot(u2);
      if (a1 < L1 && (a2 < 0 || a1 < 0)) { out[0] = a1 / L; out[1] = Math.sqrt(Math.max(0, d1.lengthSq() - a1 * a1)); } else { out[0] = (L1 + Math.max(0, a2)) / L; out[1] = a2 < 0 ? d2.length() : Math.sqrt(Math.max(0, d2.lengthSq() - a2 * a2)); }
      return out;
    };
    const um = u1.clone().add(u2).normalize(), along = (P) => { const s = P.clone().sub(E).dot(um), w = smooth(-.5 * L1, .5 * L1, s); return ((1 - w) * P.clone().sub(A).dot(u1) + w * (L1 + P.clone().sub(E).dot(u2))) / L; };
    const axis = (l) => (l * L < L1 ? A.clone().addScaledVector(u1, l * L) : E.clone().addScaledVector(u2, l * L - L1)), way = (l) => (l * L < L1 ? u1 : u2);
    const radius = (l) => { const u = way(l), e1 = new V3().crossVectors(u, Math.abs(u.y) < .9 ? UP : FRONT).normalize(), e2 = new V3().crossVectors(u, e1), O = axis(l), r = [];
      for (let j = 0; j < 16; j++) { const h = castOn(fallBody(bodyGeo), O, e1.clone().multiplyScalar(Math.cos(j / 16 * TAU)).addScaledVector(e2, Math.sin(j / 16 * TAU)), .12 * H); if (h) r.push(h.distance); } r.sort((x, y) => x - y); return r.length ? r[Math.floor(r.length * share)] : .03 * H; };
    const ring = (l, off = limbMid(axis(l), way(l), .12 * H).sub(axis(l))) => { const u = way(l), e1 = ref.clone().addScaledVector(u, -ref.dot(u)).normalize(), e2 = new V3().crossVectors(u, e1), O = axis(l).add(off); let r = Array.from({ length: 36 }, (_, j) => { const h = castOn(fallBody(bodyGeo), O, e1.clone().multiplyScalar(Math.cos(j / 36 * TAU)).addScaledVector(e2, Math.sin(j / 36 * TAU)), .12 * H); return h ? h.distance : 0; }); const md = [...r].sort((x, y) => x - y)[18]; r = convexRow(r.map((x) => Math.min(x || md, 1.8 * md))); const at = (a) => { const y = ((a / TAU) % 1 + 1) % 1 * 36, j = Math.floor(y) % 36, f = y - Math.floor(y); return r[j] * (1 - f) + r[(j + 1) % 36] * f; }; at.off = off; return at; };
    set[s] = { A, E, W, L, L1, place, along, ring, axis, way, radius, e: (l) => { const u = way(l), dn = ref.clone().addScaledVector(u, -ref.dot(u)).normalize(); return [dn, new V3().crossVectors(u, dn)]; } };
  }
  const tNeck = joint('neck') ? torsoT(joint('neck')) : 1, tArm = Object.values(arms).length ? Math.min(...Object.values(arms).map((a) => torsoT(a.A))) : tNeck - .1, tCr = crotchT(tl);
  const inner = (t, a) => { const h = layerHit(tl.axis(t), tl.out(a), far, ['Arm', 'Hand', 'Head']); return h ? h.r : 0; };
  const outer = (t, a) => { const d = tl.out(a), h = castOn(bodyGeo, tl.axis(t).addScaledVector(d, far), d.clone().negate(), far); return h ? far - h.distance : 0; };
  const rowC = new Map(), row = (t) => {   // the outline there (skin and what is worn), the arms aside; hull: a tape pulled round it
    const k = Math.round(t * 200); if (rowC.has(k)) return rowC.get(k); const tt = k / 200;
    let r = Array.from({ length: NA }, (_, j) => { const a = j / NA * TAU; return tt < tCr + .25 ? Math.max(inner(tt, a), outer(tt, a)) : inner(tt, a); });
    const md = [...r].sort((x, y) => x - y)[NA >> 1]; r = r.map((x) => Math.min(x, tt < tCr + .1 ? 3 * md + .1 * H : 1.7 * md)); const v = { r, hull: convexRow(r) }; rowC.set(k, v); return v;
  };
  const read = (r, a) => { const y = ((a / TAU) % 1 + 1) % 1 * NA, j = Math.floor(y) % NA, g = y - Math.floor(y); return r[j] * (1 - g) + r[(j + 1) % NA] * g; };
  // the pit: the highest row whose sides are not yet the arms' roots
  const tPit = tArm - .13, sum = (r) => r.reduce((x, y) => x + y, 0);
  let tWaist = tCr + .3, tBust = tPit, bw = Infinity, bb = 0;
  for (let t = tCr + .16; t < tPit - .08; t += .02) { const s = sum(row(t).hull); if (s < bw) { bw = s; tWaist = t; } }
  for (let t = tWaist + .06; t <= tPit; t += .02) { const s = sum(row(t).hull); if (s > bb) { bb = s; tBust = t; } }
  const th = ['L', 'R'].filter((s) => PB['upleg_' + s] && PB['leg_' + s] && PB['foot_' + s]).map((s) => [joint('upleg_' + s).distanceTo(joint('leg_' + s)), torsoT(joint('leg_' + s)), torsoT(joint('foot_' + s))]);
  const avg = (k, d) => (th.length ? th.reduce((x, y) => x + y[k], 0) / th.length : d);
  sewnFor = bodyGeo; return (sewnM = { tl, fr, H, arms, legs, row, read, NA, tNeck, tArm, tPit, tWaist, tBust, tCr, thigh: avg(0, .25 * H) / tl.len, tKnee: avg(1, tCr - .5), tFoot: avg(2, tCr - 1),
    at: (P) => { const d = P.clone().sub(tl.a), t = d.dot(tl.u); d.addScaledVector(tl.u, -t); const r = d.length(); let a = tl.angOf(d) - fr; a = ((a + 3 * Math.PI) % TAU) - Math.PI; return [t / tl.len, a, r]; }, neck: neckLine() });
}

/** sewn(g) -> the pattern's mesh cut and marked, before it falls
 * g.top: 'neck' | 'waist' (from the waist down); g.sleeve 0..1; g.t0: the hem's height (torsoT); g.hemAt(a): more at an angle
 * g.ease, g.fit ('loose' falls from the chest, 'fitted' close to the waist), g.flare: mm more at the hem; g.sleeveEase, g.cuffEase
 * g.neckK, g.scoop (mm lower in front), g.slit (neck, mm), g.slits [[deg, share of the skirt]], g.bands {neck, cuff, hem, front: mm}
 */
function sewnPattern(g) {
  const M = sewnMeasure(), { tl, H, row, read, NA, neck } = M, arms = g.legs ? M.legs : M.arms, limbed = g.legs || g.top !== 'waist', len = tl.len, D = bodyGrid(), sl = Math.max(0, Math.min(1, g.sleeve ?? 0)), up = g.top !== 'waist';
  const tTop = up ? M.tPit : (g.tTop ?? M.tWaist), h = MM(g.cell ?? SEWN_CELL), hc = MM(SEWN_COARSE), t0 = g.t0, tHang = g.fit === 'fitted' ? M.tWaist : M.tBust, tB = g.belt ? (g.belt.t ?? M.tWaist) : null;
  // the bag's rows, from the top down: each never in under the one above it from where it hangs
  const NR = Math.max(8, Math.ceil((tTop - t0) * len / MM(20))), R = []; let run = null, past = false;
  for (let i = 0; i <= NR; i++) {
    const t = tTop + (t0 - .03 - tTop) * i / NR, hl = row(t).hull, below = Math.max(0, M.tWaist - t) / Math.max(.05, M.tWaist - t0);
    const e = g.fit === 'fitted' && t > M.tWaist - .02 ? MM(g.ease ?? 10) : MM((g.ease ?? 30) * (up ? .6 + .4 * smooth(tTop, tTop - .2, t) : 1)), fl = MM(g.flare ?? 40) * below ** (g.flareP ?? 1);
    let r = hl.map((x) => x + e + fl); if (tB !== null && t > tB && run) { const k = g.taper ?? .8, y = k * smooth(tB + .34, tB + .02, t); run = run.map((x, j) => Math.max(r[j], x)); r = r.map((x, j) => run[j] + (x - run[j]) * y); }   // (belted: in towards the waist, not straight down from the chest and back)
    else if (t <= tHang) { if (tB !== null && t <= tB && !past) { run = null; past = true; } r = run ? r.map((x, j) => Math.max(x, run[j])) : r; run = r; }
    R.push(r);
  }
  const sm = R.map((r, i) => r.map((_, j) => { let s = 0, n = 0; for (let a = -2; a <= 2; a++) for (let b = -2; b <= 2; b++) { const q = R[Math.max(0, Math.min(NR, i + a))]; s += q[(j + b + NA) % NA]; n++; } return Math.max(s / n, r[j] - MM(6)); }));
  const Rat = (t, a) => { const x = Math.max(0, Math.min(NR - .001, (tTop - t) / (tTop - t0 + .03) * NR)), i = Math.floor(x), f = x - i; return read(sm[i], a) * (1 - f) + read(sm[i + 1], a) * f; };
  // the sleeves: straight tapered tubes, wide at the arm's root
  const lc = sl > 0 ? (g.cuffAt ?? .97) * sl : 0, SL = {};
  if (limbed && sl > 0) for (const s of Object.keys(arms)) {
    const A = arms[s], se = MM(g.sleeveEase ?? 12), ls = lin(.16, .95, 9), rs = ls.map((x) => A.radius(x)), rc = A.radius(Math.min(.95, lc)) + MM(g.cuffEase ?? 14);
    for (let i = ls.length - 2; i >= 0; i--) rs[i] = Math.max(rs[i], rs[i + 1] * .98);   // (never wider down the arm: the elbow, the forearm's muscle)
    const at = (l) => { const x = Math.max(0, Math.min(7.999, (l - .16) / .79 * 8)), i = Math.floor(x); return rs[i] + (rs[i + 1] - rs[i]) * (x - i) + se; };
    SL[s] = (l) => (g.puff ? Math.max(rc, A.radius(Math.max(.12, Math.min(.95, l)))) + MM(g.puff) * Math.sin(Math.PI * Math.min(1, Math.max(0, l / lc))) ** .5 : at(l) + MM(g.pit ?? 12) * (1 - smooth(0, .25, l)) + (rc - at(lc)) * smooth(Math.max(.1, lc - .45), lc, l));
  }
  const near = MM(5), pl = [0, 0], tmp = new V3();
  const raw = (x, y, z) => {
    tmp.set(x, y, z); const [t, a, r] = M.at(tmp); let f = D.dist(x, y, z) - near;
    f = Math.min(f, Math.max(r - Rat(t, a + M.fr), (t - tTop) * len, g.legs ? (M.tCr - t) * len - MM(g.legs.drop ?? 12) : -1e9));
    for (const s in SL) { arms[s].place(tmp, pl); if (pl[0] > -.12) f = Math.min(f, pl[1] - SL[s](Math.max(0, Math.min(1.2, pl[0]))) + Math.max(0, -pl[0]) * arms[s].L); }
    return f;
  };
  // where the bag is: from the hem to the neck, out to the cuffs
  const box = new THREE.Box3(), a0 = tl.axis(t0), rmax = Math.max(...sm.flat()) + MM(40);
  for (const q of [a0, tl.axis(up ? M.tNeck + .04 : tTop)]) { box.expandByPoint(q.clone().addScalar(rmax)); box.expandByPoint(q.clone().addScalar(-rmax)); }
  box.min.y = Math.min(a0.y, a0.y) - MM(40); box.max.y = (up ? Math.max(tl.axis(M.tNeck).y, ...Object.values(arms).map((A) => A.A.y)) + .09 * H : tl.axis(tTop).y + MM(50));
  if (g.legs) for (const s in arms) for (const l of [0, .5, Math.min(1.02, lc + .05)]) { const E = arms[s].axis(l); for (const q of [-1, 1]) box.expandByPoint(E.clone().add(new V3(q, q, q).multiplyScalar(.12 * H))); }
  if (up) for (const s in arms) { const E = arms[s].axis(sl > 0 ? Math.min(1.02, lc + .06) : .12); for (const q of [-1, 1]) box.expandByPoint(E.clone().add(new V3(q, q, q).multiplyScalar(.075 * H))); }
  const lo = box.min.clone(), sz = box.max.clone().sub(lo), cd = [Math.ceil(sz.x / hc) + 2, Math.ceil(sz.y / hc) + 2, Math.ceil(sz.z / hc) + 2], n = cd[0] * cd[1] * cd[2];
  let F = new Float32Array(n), Bd = new Float32Array(n); const ci = (i, j, k) => (k * cd[1] + j) * cd[0] + i;
  for (let k = 0; k < cd[2]; k++) for (let j = 0; j < cd[1]; j++) for (let i = 0; i < cd[0]; i++) { const x = lo.x + i * hc, y = lo.y + j * hc, z = lo.z + k * hc; F[ci(i, j, k)] = raw(x, y, z); Bd[ci(i, j, k)] = D.dist(x, y, z); }
  for (let p = 0; p < (g.blur ?? 2); p++) for (const [q, st] of [[0, 1], [1, cd[0]], [2, cd[0] * cd[1]]]) {   // (smoothed: the body's small forms, the seams of its parts gone)
    const O = F.slice(); for (let k = 0; k < cd[2]; k++) for (let j = 0; j < cd[1]; j++) for (let i = 0; i < cd[0]; i++) { const c = [i, j, k][q]; if (c > 0 && c < cd[q] - 1) { const m = ci(i, j, k); F[m] = .25 * O[m - st] + .5 * O[m] + .25 * O[m + st]; } }
  }
  for (let m = 0; m < n; m++) F[m] = Math.min(F[m], Bd[m] - near);
  const field = (x, y, z) => { const u = (x - lo.x) / hc, v = (y - lo.y) / hc, w = (z - lo.z) / hc, i = Math.max(0, Math.min(cd[0] - 2, Math.floor(u))), j = Math.max(0, Math.min(cd[1] - 2, Math.floor(v))), k = Math.max(0, Math.min(cd[2] - 2, Math.floor(w))), a = u - i, b = v - j, c = w - k, m = ci(i, j, k), sy = cd[0], sz2 = cd[0] * cd[1];
    const p = (q) => (F[q] * (1 - a) + F[q + 1] * a), y0 = p(m) * (1 - b) + p(m + sy) * b, y1 = p(m + sz2) * (1 - b) + p(m + sz2 + sy) * b; return y0 * (1 - c) + y1 * c; };
  const fd = [Math.floor(sz.x / h) + 1, Math.floor(sz.y / h) + 1, Math.floor(sz.z / h) + 1], S = biggest(netsOf(field, lo, fd, h));
  { // evened out along itself (the nets' grid still in it)
    const nb = S.P.map(() => new Set()); for (const [a, b, c] of S.T) { nb[a].add(b).add(c); nb[b].add(a).add(c); nb[c].add(a).add(b); }
    for (let it = 0; it < 6; it++) { const q = S.P.map((v, i) => { const m = new V3(); for (const j of nb[i]) m.add(S.P[j]); return v.clone().lerp(m.multiplyScalar(1 / Math.max(1, nb[i].size)), it % 2 ? -.45 : .5); }); q.forEach((v, i) => S.P[i].copy(v)); }
  }
  // its openings
  const { NJ, HJ2, neckR } = neck, nu = NJ && HJ2 ? HJ2.clone().sub(NJ).normalize() : UP, k0 = g.neckK ?? 1.22;
  const nf = (P) => {   // from the neck's edge out (metres); lower in front by the scoop
    const d = P.clone().sub(NJ), s = d.dot(nu), q = d.clone().addScaledVector(nu, -s), f = q.lengthSq() > 1e-12 ? q.normalize().dot(FRONT) : 0, r = s > 0 ? Math.sqrt(Math.max(0, d.lengthSq() - s * s)) : d.length();
    const w = Math.abs(f) > .999 ? 0 : Math.sqrt(1 - f * f);
    return r - (k0 * neckR + MM(g.scoop ?? 12) * Math.max(0, f) ** (g.scoopP ?? 1.6) + MM(g.scoopBack ?? 12) * Math.max(0, -f) + MM(g.boat ?? 0) * w ** 2);
  };
  const holeR = {}; if (up && !(sl > 0)) for (const s in arms) holeR[s] = arms[s].radius(.14) * 1.18 + MM(g.holeEase ?? 10);
  const cf = (s) => (P) => { arms[s].place(P, pl); const f = ((sl > 0 ? lc : (g.armhole ?? -.015)) - pl[0]) * arms[s].L; return sl > 0 ? (pl[1] > .13 * H ? MM(400) : f) : Math.max(f, pl[1] - holeR[s] * (1 + (g.holeLow ?? .45) * Math.max(0, tl.a && P.clone().sub(arms[s].axis(Math.max(0, pl[0]))).normalize().dot(tl.u) * -1) ** 2)); };
  const hf = (P) => { const [t, a] = M.at(P); return (t - t0 - (g.hemAt ? g.hemAt(a) : 0)) * len; }, wf = (P) => (tTop - M.at(P)[0]) * len;
  if (up) { trimOff(S, (P) => { const d = P.clone().sub(NJ), s0 = d.dot(nu), r = Math.sqrt(Math.max(0, d.lengthSq() - s0 * s0)), b = r > 1e-9 ? -d.clone().addScaledVector(nu, -s0).dot(FRONT) / r : 0, s = s0 + Math.max(0, d.y - s0 + .012 * H) * smooth(-.1, .5, b); return Math.min(nf(P), Math.max(.028 * H - s, r - .095 * H)); });   // (nothing above the neck's foot: the bag goes on round the jaw)
  if (up) for (const s in arms) trimOff(S, cf(s)); } else { trimOff(S, wf); if (g.legs) for (const s in arms) trimOff(S, cf(s)); }
  for (const [deg, w] of g.open || []) { const o = MM(w), tS = M.tPit + .06; trimOff(S, (P) => { const [t, a, r] = M.at(P), d = a - D_(deg); return Math.cos(d) < .2 || t > tS ? MM(100) : Math.max(Math.abs(Math.sin(d) * r) - o, (t - tS) * len); }); }
  if (!g.legs) trimOff(S, hf); biggest(S);
  const edges = [up ? ['neck', nf] : ['waist', wf], ...(g.legs ? [] : [['hem', hf]]), ...(limbed ? Object.keys(arms).map((s) => ['cuff' + s, cf(s)]) : [])];
  // slits: at the neck in front, up from the hem
  const rel = (deg) => (P) => { const [, a, r] = M.at(P), d = ((a - D_(deg) + 3 * Math.PI) % TAU) - Math.PI; return Math.sin(d) * r; }, facing = (deg) => (P) => { const [, a] = M.at(P); return Math.cos(a - D_(deg)) > .3; };
  const slits = [];
  if (up && g.slit > 0) { const on = facing(0); slits.push(['neck', slitAlong(S, rel(0), (P) => on(P) && nf(P) < MM(g.slit) && M.at(P)[0] > M.tPit - .1)]); }
  for (const [deg, dep] of g.slits || []) { const on = facing(deg), tS = t0 + dep * (Math.min(M.tWaist, tTop) - t0); slits.push(['hem', slitAlong(S, rel(deg), (P) => on(P) && M.at(P)[0] < tS)]); }
  // the borders: the cloth itself cut along their lines, its own faces theirs
  S.tag = S.T.map(() => 0); const B = g.bands || {}, bandOf = [];
  // (round the neck and down either side of its slit: how far from the slit where that is nearer than the neck)
  const slitD = up && g.slit > 0 ? (P) => { const n = nf(P); if (n > MM(g.slit) + MM(140) || !facing(0)(P)) return Infinity; return Math.hypot(rel(0)(P), Math.max(0, n - MM(g.slit))); } : null, neckD = slitD ? (P) => Math.min(nf(P), slitD(P)) : nf;
  for (const [name, f0] of edges) {
    const w = MM(B[name.replace(/[LR]$/, '')] || 0), f = name === 'neck' ? neckD : f0; if (!(w > 0)) continue;
    cutAlong(S, (P) => f(P) - w, (P) => f(P) < w + MM(30)); bandOf.push([name, f, w]);
    const id = bandOf.length; S.T.forEach((t, k) => { if (!S.tag[k] && t.every((i) => f(S.P[i]) <= w + MM(.4))) S.tag[k] = id; });
  }
  if (B.front > 0 && up) { const w = MM(B.front) / 2, f = rel(0), on = facing(0); for (const s of [-1, 1]) cutAlong(S, (P) => f(P) - s * w, on); bandOf.push(['front', f, w]); const id = bandOf.length; S.T.forEach((t, k) => { if (!S.tag[k] && t.every((i) => Math.abs(f(S.P[i])) <= w + MM(.4) && on(S.P[i]))) S.tag[k] = id; }); }
  if (g.parts) for (const [name, f] of g.parts(M)) { cutAlong(S, f); bandOf.push([name, f, 0]); const id = bandOf.length; S.T.forEach((t, k) => { if (!S.tag[k] && t.reduce((x, i) => x + f(S.P[i]), 0) > 0) S.tag[k] = id; }); }
  packMesh(S);
  return { ...S, M, g, edges: Object.fromEntries(edges), bandOf, slitD, tTop, lc, up, limbed, limbs: arms, Rat, h, SL };
}

// folds round an angle, n of them, no two alike: fold(a, k 0..1 down) -> [how far out 0..1, how deep this one is]
function foldsOf(n, seed) {
  let sd = seed; const rnd = () => ((sd = (sd * 16807) % 2147483647) / 2147483647), wd = Array.from({ length: n }, () => .72 + .56 * rnd()), sum = wd.reduce((x, y) => x + y, 0), deep = wd.map((w) => (.6 + .4 * w) * (.75 + .5 * rnd())), from = [0]; for (const w of wd) from.push(from.at(-1) + w / sum * TAU);
  const lean = Array.from({ length: n }, () => .05 * (rnd() - .5));
  return (a, k) => { a = ((a % TAU) + TAU) % TAU; let f = 0; while (f < n - 1 && a >= from[f + 1]) f++; const u0 = (a - from[f]) / (from[f + 1] - from[f]), u = Math.max(0, Math.min(1, u0 + lean[f] * k * Math.sin(Math.PI * u0) * 3)), d = deep[f] * (1 - u) * .5 + deep[f] * .5 + (u > .5 ? (deep[(f + 1) % n] - deep[f]) * (u - .5) * .6 : 0); return [Math.sin(Math.PI * u) ** 1.3, d]; };
}
// ---- a gathered skirt: how far out it hangs at a height and an angle. From the waist over the hips as a taut cloth (never in
// again under what holds it out), then straight to its hem; its folds run from the gathers down, wider and deeper to the
// hem, their ridges round, their valleys narrow, no two alike
function sewnDrape(K, tT, Rb, g) {
  const { M } = K, len = M.tl.len, NA = 360, NT = 56, t0 = g.t0, tLow = t0 - .07, at = (i) => tT - (tT - tLow) * i / NT, kOf = (i) => (tT - at(i)) / (tT - t0), E = new Float32Array((NT + 1) * NA), B = new Float32Array((NT + 1) * NA);
  const fl = MM(g.flare ?? 40), ks = Array.from({ length: NT + 1 }, (_, i) => kOf(i)), rows = ks.map((_, i) => M.row(Math.max(at(i), t0, M.tFoot + .02)).hull);
  for (let j = 0; j < NA; j++) {
    const a = j / NA * TAU, w0 = Rb(a - M.fr), b = ks.map((k, i) => { const x = i ? M.read(rows[i], a) + MM(4) * Math.min(1, k * 8) : w0, l = g.lower ? g.lower(at(i), a) + MM(5) : 0; return Math.max(x, l); });
    const pts = b.map((r, i) => [ks[i], r]), kh = pts.findIndex((q) => q[0] >= 1); pts[kh < 0 ? NT : kh][1] = Math.max(pts[kh < 0 ? NT : kh][1], w0 + fl); pts[NT][1] = Math.max(pts[NT][1], w0 + fl * ks[NT]);
    const dk = (k) => .62 * MM(g.pleatDeep ?? 40) * Math.min(1.1, Math.max(0, k)) ** .55; for (const q of pts) q[1] += q[0] > 0 ? dk(q[0]) * smooth(0, .07, q[0]) : 0;
    const h = []; for (const q of pts) { while (h.length > 1) { const [x, y] = [h[h.length - 2], h[h.length - 1]]; if ((y[1] - x[1]) * (q[0] - x[0]) <= (q[1] - x[1]) * (y[0] - x[0])) h.pop(); else break; } h.push(q); }
    for (let i = 0, s = 0; i <= NT; i++) { while (s < h.length - 2 && h[s + 1][0] < ks[i]) s++; const x = h[s], y = h[Math.min(h.length - 1, s + 1)], f = y[0] > x[0] ? (ks[i] - x[0]) / (y[0] - x[0]) : 0; E[i * NA + j] = x[1] + (y[1] - x[1]) * Math.max(0, Math.min(1, f)); B[i * NA + j] = b[i]; }
  }
  for (let it = 0; it < 10; it++) { const O = E.slice(); for (let i = 1; i <= NT; i++) for (let j = 0; j < NA; j++) { const u = O[(i - 1) * NA + j], d = O[Math.min(NT, i + 1) * NA + j], l = O[i * NA + (j + NA - 4) % NA], r = O[i * NA + (j + 4) % NA]; E[i * NA + j] = Math.max(B[i * NA + j], (2 * O[i * NA + j] + (i < NT ? u + d : 2 * O[i * NA + j]) + l + r) / 6); } }
  // the folds: where each begins and how deep it is
  const n = g.pleats ?? 14, fold = foldsOf(n, 11 + n * 7), D = MM(g.pleatDeep ?? 40), G = MM(g.gatherDeep ?? 3), n2 = Math.round(n * 1.7);
  const out = new Float32Array(E.length);
  for (let i = 0; i <= NT; i++) for (let j = 0; j < NA; j++) {
    const a = j / NA * TAU - M.fr, k = Math.max(0, ks[i]), [h, d] = fold(a + .03 * k * Math.sin(2 * a + 1), k), dp = D * d * Math.min(1.1, k) ** .55 * smooth(0, .07, k), sm = G * smooth(0, .03, k) * (1 - smooth(.1, .42, k)) * (pleat(a, n2, 2) - .5);
    out[i * NA + j] = Math.max(E[i * NA + j] - .7 * dp, B[i * NA + j] - (g.lower ? 0 : MM(20) * smooth(.15, .5, k))) + dp * h + sm;
  }
  void len; return (t, a) => { const y = Math.max(0, Math.min(NT - 1e-3, (tT - t) / (tT - tLow) * NT)), i = Math.floor(y), u = (((a + M.fr) / TAU) % 1 + 1) % 1 * NA, j = Math.floor(u) % NA, j2 = (j + 1) % NA, e = u - Math.floor(u), f = y - i; return (out[i * NA + j] * (1 - e) + out[i * NA + j2] * e) * (1 - f) + (out[(i + 1) * NA + j] * (1 - e) + out[(i + 1) * NA + j2] * e) * f; };
}

function sewnClear(S, T, M) {
  const G = fallBody(bodyGeo), ix = G.index.array, PA = G.attributes.position, seen = new Set(); for (const i of ix) if (i >= SKIN_VERTS) seen.add(i); if (!seen.size) return;
  const tri = T.map((t) => t.map((i) => S.id[i])), Q = { point: new V3(), distance: 0, faceIndex: -1 }, v = new V3(), a = new V3(), b = new V3(), c = new V3(), cnt = new Map();
  for (const t of tri) for (let q = 0; q < 3; q++) { const x = Math.min(t[q], t[(q + 1) % 3]), y = Math.max(t[q], t[(q + 1) % 3]), k = x * 4194304 + y; cnt.set(k, (cnt.get(k) || 0) + 1); }
  const rim = new Set(); for (const [k, n] of cnt) if (n === 1) { rim.add(Math.floor(k / 4194304)); rim.add(k % 4194304); }
  const had = new Map(), most = MM(14); for (let it = 0; it < 4; it++) {
    const g = new THREE.BufferGeometry(), idx = tri.flat(); g.setAttribute('position', new THREE.BufferAttribute(Float32Array.from(S.P), 3)); g.setIndex(idx); g.computeBoundsTree({ indirect: true }); const up = new Map(); let n = 0;
    for (const i of seen) { v.fromBufferAttribute(PA, i); const h = g.boundsTree.closestPointToPoint(v, Q, 0, MM(26)); if (!h) continue; const t = tri[h.faceIndex]; if (t.some((x) => rim.has(x))) continue;
      a.fromArray(S.P, 3 * t[0]); b.fromArray(S.P, 3 * t[1]).sub(a); c.fromArray(S.P, 3 * t[2]).sub(a); b.cross(c).normalize(); const d = (v.x - h.point.x) * b.x + (v.y - h.point.y) * b.y + (v.z - h.point.z) * b.z; if (d < -MM(2.6) || d < .5 * h.distance - MM(1)) continue;
      const o = d + MM(3); n++; for (const x of t) { const u = up.get(x); if (!u || u[0] < o) up.set(x, [o, b.x, b.y, b.z]); } }
    for (const [x, [o1, nx, ny, nz]] of up) { const o = Math.min(o1, most - (had.get(x) || 0)); if (o <= 0) continue; had.set(x, (had.get(x) || 0) + o); S.P[3 * x] += o * nx; S.P[3 * x + 1] += o * ny; S.P[3 * x + 2] += o * nz; } if (!n) break;
  }
  void M;
}
// a skirt as its own cloth: rows and columns, its form sewnDrape's
const foldLow = (form, n) => (t, a) => { let r = Infinity; for (let k = -3; k <= 3; k++) r = Math.min(r, form(t, a + k / 6 * TAU / Math.max(6, n || 16))); return r; };   // the folds' bottom round a place
function sewnSkirt(g) {
  const M = sewnMeasure(), { tl } = M, len = tl.len, tTop = g.tTop, NC = g.points ? g.points * 11 : 144, C1 = g.slitUp > 0 ? NC + 1 : NC, NR = Math.max(g.chain || g.carry ? 23 : 10, Math.round((tTop - g.t0) * len / MM(26))), hull = M.row(tTop).hull;
  const Rb = (a) => Math.max(M.read(hull, a + M.fr) + MM(g.close ?? 6.5), g.lower ? g.lower(tTop, a + M.fr) + MM(2.5) : 0), form = sewnDrape({ M }, tTop, Rb, g), hemT = (a) => g.t0 + (g.hemAt ? g.hemAt(a) : 0), P = [], T = [], tag = [], uv = [], K0 = form;
  const w = MM((g.bands || {}).hem || 0) / len, vs = Array.from({ length: NR + 1 }, (_, i) => (i / NR) ** 1.15); if (w > 0) { const x = 1 - w / (tTop - g.t0); while (vs.length > 2 && vs.at(-2) > x - .012) vs.splice(-2, 1); vs.splice(-1, 0, x); }
  const slit = g.slitUp || 0, low = foldLow(form, g.pleats), place = (u, v, form = K0) => { const gap = slit && v > 1 - slit ? MM(3) + MM(26) * (v - 1 + slit) / slit : 0; let a = u * TAU; const t = tTop + (hemT(a) - tTop) * v; if (gap) { const o = gap / form(t, 0); a = o + u * (TAU - 2 * o); } if (a > Math.PI) a -= TAU; return tl.axis(t).addScaledVector(tl.out(a + M.fr), form(t, a)); };
  const w2 = MM((g.bands || {}).front || 0) / 2, fc = w2 > 0 && !slit && !g.points ? Math.max(1, Math.round(w2 / form((tTop + g.t0) / 2, 0) / TAU * NC)) : 0, fb = 5 * fc + 4;
  const warp = (j, v) => { const s = j > NC / 2 ? j - NC : j, x = Math.abs(s); if (!fc || !x || x >= fb) return j / NC; const t = tTop + (g.t0 - tTop) * v; let A = 0; for (let k = 0; k < 5; k++) A = Math.asin(Math.min(.9, w2 / form(t, Math.sign(s) * A))); A *= NC / TAU; return ((Math.sign(s) * (x <= fc ? x / fc * A : A + (x - fc) / (fb - fc) * (fb - A)) / NC) + 1) % 1; };
  vs.forEach((v) => { for (let j = 0; j < C1; j++) { const u = warp(j, v); P.push(place(u, v)); uv.push([u, v ** (1 / 1.15)]); } });
  for (let i = 0; i < vs.length - 1; i++) for (let j = 0; j < NC; j++) { const a = i * C1 + j, b = i * C1 + (j + 1) % C1, c = a + C1, d = b + C1, out = P[a].clone().sub(tl.axis(M.at(P[a])[0])), n = P[c].clone().sub(P[a]).cross(P[b].clone().sub(P[a])), q = n.dot(out) > 0 ? [a, c, d, b] : [a, b, d, c]; T.push([q[0], q[1], q[2]], [q[0], q[2], q[3]]); const z = w > 0 && i === vs.length - 2 ? 1 : fc && (j < fc || j >= NC - fc) ? (w > 0 ? 2 : 1) : 0; tag.push(z, z); }
  const hf = (v) => { const [t, a] = M.at(v); return (t - hemT(a)) * len; }, wf = (v) => (tTop - M.at(v)[0]) * len, mean = form(g.t0, 0);
  const K = { P, T, tag, M, g, edges: { waist: wf, hem: hf }, bandOf: [...(w > 0 ? [['hem', hf, w * len]] : []), ...(fc ? [['front', (v) => { const [, a, r] = M.at(v); return Math.sin(a) * r; }, w2]] : [])], tTop, lc: 0, up: false, Rat: (t) => form(t, 0), SL: {}, h: MM(14), grid: true, uvR: (Rb(0) + mean) / 2 };
  if (g.carry && !g.carry.main) K.pat = uv.map(([u, v]) => [u, (g.carry.share * v ** 1.15) ** (1 / 1.15)]);
  if (g.chain || (g.carry && g.carry.main)) { K.pat = uv; const nu = 32, nv = 22; K.coarse = Array.from({ length: nv + 1 }, (_, i) => Array.from({ length: nu + 1 }, (_, j) => place(j / nu, (i / nv) ** 1.15, low)));
    K.chain = { nu, nv, cuts: [], cutRow: -1, beltRow: -1, seamRows: slit ? Math.floor(nv * (1 - slit) ** (1 / 1.15)) + 1 : nv + 1, flags: 'nl' }; }
  return K;
}
// the places of what is sewn on a cloth with chains (its hem's roll, its band): the cloth's nearest there
function sewnChains(part, on = null) {   // on: the part whose chains carry it
  const { K, T, pos, geo } = part.sewn, A = part.acc, Q = { point: new V3(), distance: 0, faceIndex: -1 }, pat = A.pat || (A.pat = []);
  const bc = new V3();
  for (let i = 0; i < A.v.length / 3; i++) if (!pat[i]) { const P = new V3(A.v[3 * i], A.v[3 * i + 1], A.v[3 * i + 2]), c = geo.boundsTree.closestPointToPoint(P, Q), t = T[c.faceIndex]; if (t.some((x) => !K.pat[x])) continue; THREE.Triangle.getBarycoord(c.point, pos[t[0]], pos[t[1]], pos[t[2]], bc); const q = t.map((x) => K.pat[x]), far = Math.max(...q.map((x) => x[0])) - Math.min(...q.map((x) => x[0])) > .5, us = q.map((x) => (far && x[0] < .5 ? x[0] + 1 : x[0])); pat[i] = [us[0] * bc.x + us[1] * bc.y + us[2] * bc.z, q[0][1] * bc.x + q[1][1] * bc.y + q[2][1] * bc.z]; }
  if (on) { part.on = on; part.blend = on.blend; return part; }
  part.blend = !!K.chain.blend; part.grid = K.coarse; part.halves = K.coarse.map((_, i) => (i < K.chain.seamRows ? Math.PI : Math.PI - .05)); part.legs = true; part.ride = false; part.back = false; part.cloth = K.chain;
  const { nu, nv } = K.chain, J = []; for (let c = 0; c < 13; c++) for (let k = 0; k <= 10; k++) { const x = c / 12 * nu, y = (CLOTH_V0 + (1 - CLOTH_V0) * k / 10) * nv, j = Math.min(nu - 1, Math.floor(x)), i = Math.min(nv - 1, Math.floor(y)), G = K.coarse, q = G[i][j].clone().lerp(G[i][j + 1], x - j).lerp(G[i + 1][j].clone().lerp(G[i + 1][j + 1], x - j), y - i); J.push(q.toArray().map((v) => Math.round(v * 1e5) / 1e5)); }
  K.chain.joints = J; return part;   // (the game's chains: 13 of 10 links, blender_armour_gen.py)
}

// ---- let fall, thickened, weighted: a finished part
function sewnPiece(p, g) {
  const T0 = performance.now(), K = g.skirt ? sewnSkirt(g) : sewnPattern(g), { P, T, M, edges, lc, up } = K, { tl, H } = M, arms = K.limbs || M.arms, len = tl.len, n = P.length, U1 = HEIGHT / 1.75, D = bodyGrid(), T1 = performance.now();
  const pl = [0, 0], inf = P.map((v) => { const [t, a, r] = M.at(v), x = { t, a, r, s: '', l: 0, nk: up ? edges.neck(v) : Infinity }; if (K.limbed) for (const s in arms) { arms[s].place(v, pl); if (pl[0] > .04 && pl[1] < (K.SL[s] ? 1.25 * K.SL[s](Math.min(1, pl[0])) + MM(4) : 0) && (g.legs ? t < M.tCr && !(x.s && x.d < pl[1]) : t > M.tPit - .25)) { x.s = s; x.l = pl[0]; x.d = pl[1]; } } return x; });
  const belt = g.belt ? { t: g.belt.t ?? M.tWaist, w: MM(g.belt.w ?? 26) } : null, waist = !up ? { t: K.tTop, w: MM(g.band ?? 12) } : null, tie = belt || waist;
  const V = new Float64Array(3 * n); P.forEach((v, i) => { V[3 * i] = v.x; V[3 * i + 1] = v.y; V[3 * i + 2] = v.z; });
  const dir = new V3(), ups = [tl.u.x, tl.u.y, tl.u.z], np = g.pleats ?? 15, blouse = g.blouse ?? .07, sLong = g.sleeveLong ?? .06, around = g.gather ?? 0;
  // how deep the pleats are at a height: none at the waist, to the full a hand below it, a little more down to the hem
  const deepAt = (t) => { if (!tie) return 0; const dn = MM(g.pleatDeep ?? 8), k = Math.max(0, tie.t - t) / Math.max(.1, tie.t - g.t0); return t < tie.t ? dn * smooth(0, .3, k) * (1 + (g.pleatDown ?? .6) * k) : belt ? .55 * MM(g.pleatUp ?? 8) * smooth(tie.t + .2, tie.t + .03, t) : 0; };
  const full = (a, b, x, y, z) => {
    const A = inf[a], B = inf[b], t = (A.t + B.t) / 2;
    if (A.s && B.s) { dir.set(x, y, z); const c = Math.abs(dir.dot(arms[A.s].way((A.l + B.l) / 2))), l = (A.l + B.l) / 2; return 1 + sLong * c * smooth(.08, .2, l) * (1 + 1.5 * smooth(lc - .28, lc - .04, l)) ; }
    const c = Math.abs(x * ups[0] + y * ups[1] + z * ups[2]);
    let f = 1; if (belt && t > belt.t && t < belt.t + .34) f += blouse * c * smooth(belt.t + .34, belt.t + .2, t);
    if (belt) { const near = t > belt.t ? smooth(belt.t + .26, belt.t + .02, t) : smooth(belt.t - .2, belt.t - .02, t); if (near > 0) f -= (1 - c) * (g.dart ?? .45) * near * Math.max(0, 1 - Rb((A.a + B.a) / 2 + (Math.abs(A.a - B.a) > 3 ? Math.PI : 0)) / Math.max(.02 * H, (A.r + B.r) / 2)); }
    if (tie) { const q = Math.PI * np * deepAt(t) / (TAU * Math.max(.05 * H, (A.r + B.r) / 2)); f += (1 - c) * Math.min(1.2, q * q + around * smooth(tie.t + .14, tie.t, t)); }
    return f;
  };
  // the belt (or a skirt's band): the cloth there held in round what is under it, at its height
  const Rb = tie && (() => { const r = M.row(tie.t).hull.map((x) => x + MM(3.5)); return (a) => M.read(r, a + M.fr); })();
  const cuffR = {}, cuffE = {}; if (K.limbed && g.cuff) for (const s in arms) { const w = MM(g.cuffW ?? 22) / arms[s].L, m = arms[s].ring(lc - .5 * w), q = [m, arms[s].ring(lc, m.off), arms[s].ring(lc - w, m.off)]; cuffR[s] = (a) => Math.max(q[0](a), q[1](a), q[2](a)) + MM(g.cuff); cuffR[s].off = m.off; cuffE[s] = arms[s].e(lc - .5 * w); }
  const O = new V3(), ax = [tl.a.x, tl.a.y, tl.a.z];
  // below the hips it hangs off a cone round both legs (the tape round them and a share of its flare), with its pleats in
  // it: a skirt let fall on two bare legs went in between them and hung like trousers
  // (a skirt over another: over that one's outline - as thin sheets they went through each other's folds)
  const stiff = g.stiff ?? .35, tT = tie ? tie.t : M.tWaist, tH = belt ? belt.t - .015 : M.tCr + .1, NQ = 32, NAQ = 144, cone = new Float32Array((NQ + 1) * NAQ), tLow = g.t0 - .06;
  for (let i = 0; i <= NQ; i++) { const t = tH + (tLow - tH) * i / NQ, h = M.row(Math.max(t, M.tFoot + .02)).hull, k = Math.max(0, tT - t) / Math.max(.05, tT - g.t0), on = smooth(0, .22, i / NQ);
    for (let j = 0; j < NAQ; j++) { const a = j / NAQ * TAU; cone[i * NAQ + j] = M.read(h, a) + MM(3) - MM(30) * (1 - on) + on * stiff * MM(g.flare ?? 40) * Math.min(1.1, k) + on * .9 * deepAt(t) * (2 * pleat(a - M.fr, np) - 1); } }
  { const c0 = cone.slice(), rs = 5; for (let i = 0; i <= NQ; i++) for (let j = 0; j < NAQ; j++) { let s = 0, n = 0; for (let d = -rs; d <= rs; d++) { const q = Math.max(0, Math.min(NQ, i + d)); s += c0[q * NAQ + j]; n++; } cone[i * NAQ + j] = Math.max(c0[i * NAQ + j], s / n + (tie ? MM(6) * smooth(NQ * .6, 0, i) : 0)); } }
  if (belt) for (let j = 0; j < NAQ; j++) { const at = (i) => cone[i * NAQ + j], h = [[0, Rb(j / NAQ * TAU - M.fr)]]; for (let i = 1; i <= NQ; i++) { const y = [i, at(i) - MM(5) * (1 - i / NQ)]; while (h.length > 1) { const [a, b] = h.slice(-2); if ((b[1] - a[1]) * (y[0] - a[0]) <= (y[1] - a[1]) * (b[0] - a[0])) h.pop(); else break; } h.push(y); }
    for (let i = 0, s = 0; i <= NQ; i++) { while (s < h.length - 2 && h[s + 1][0] < i) s++; const [a, b] = [h[s], h[Math.min(h.length - 1, s + 1)]], f = b[0] > a[0] ? (i - a[0]) / (b[0] - a[0]) : 0; cone[i * NAQ + j] = a[1] + (b[1] - a[1]) * Math.max(0, Math.min(1, f)) - (i ? 0 : MM(4)); }
    const c = Array.from({ length: NQ + 1 }, (_, i) => cone[i * NAQ + j]), soft = (x) => x.map((_, i) => { let s = 0, w = 0; for (let d = -6; d <= 6; d++) { const q = i + d < 0 ? 2 * x[0] - x[Math.min(NQ, -i - d)] : i + d > NQ ? 2 * x[NQ] - x[Math.max(0, 2 * NQ - i - d)] : x[i + d], k = 1 + Math.cos(Math.PI * d / 7); s += q * k; w += k; } return s / w; }), b = soft(c), up = c.map((x, i) => Math.max(0, x - b[i])), mx = up.map((_, i) => Math.max(...up.slice(Math.max(0, i - 5), i + 6))), l = soft(mx); for (let i = 0; i <= NQ; i++) cone[i * NAQ + j] = Math.max(c[i] - MM(2), b[i] + l[i] * smooth(0, 5, i)); }
  const under = (Q, q) => {   // (out of the cone, level)
    const dx = Q[q] - ax[0], dy = Q[q + 1] - ax[1], dz = Q[q + 2] - ax[2], t = dx * ups[0] + dy * ups[1] + dz * ups[2], y = (tH - t / len) / (tH - tLow) * NQ; if (y <= 0) return;
    const rx = dx - t * ups[0], ry = dy - t * ups[1], rz = dz - t * ups[2], r = Math.sqrt(rx * rx + ry * ry + rz * rz) || 1e-9, i = Math.min(NQ - 1, Math.floor(y)), f = Math.min(1, y - i);
    O.set(rx, ry, rz); const u = ((tl.angOf(O) / TAU) % 1 + 1) % 1 * NAQ, j = Math.floor(u) % NAQ, j2 = (j + 1) % NAQ, e = u - Math.floor(u), c = (cone[i * NAQ + j] * (1 - e) + cone[i * NAQ + j2] * e) * (1 - f) + (cone[(i + 1) * NAQ + j] * (1 - e) + cone[(i + 1) * NAQ + j2] * e) * f;
    if (r >= c) return; const m = Math.min(c / r, 1 + MM(12) / r) - 1;
    Q[q] += rx * m; Q[q + 1] += ry * m; Q[q + 2] += rz * m;
  };
  const pull = (i, Q, q) => {
    const x = inf[i];
    if (tie && !x.s && Math.abs(x.t - tie.t) * len <= tie.w * .5 + MM(2)) {
      const dx = Q[q] - ax[0], dy = Q[q + 1] - ax[1], dz = Q[q + 2] - ax[2], t = dx * ups[0] + dy * ups[1] + dz * ups[2], rx = dx - t * ups[0], ry = dy - t * ups[1], rz = dz - t * ups[2], r = Math.sqrt(rx * rx + ry * ry + rz * rz) || 1e-9;
      O.set(rx, ry, rz); const m = Rb(tl.angOf(O) - M.fr), k = r > m ? m / r : 1, tt = t + (x.t * len - t) * .5;
      Q[q] = ax[0] + tt * ups[0] + rx * k; Q[q + 1] = ax[1] + tt * ups[1] + ry * k; Q[q + 2] = ax[2] + tt * ups[2] + rz * k; return;
    }
    if (!x.s && !g.legs && x.t < tH + .05) under(Q, q, x);
    if (belt && !x.s && Math.abs(x.t - tie.t) < .3) {   // (above the belt stays above it, below it below: the strap is between; spare cloth may hang over it, outside)
      const dx = Q[q] - ax[0], dy = Q[q + 1] - ax[1], dz = Q[q + 2] - ax[2], t = dx * ups[0] + dy * ups[1] + dz * ups[2];
      const e = tie.t * len + (x.t > tie.t ? 1 : -1) * (tie.w * .5 + MM(1)), k = x.t > tie.t ? Math.max(0, e - t) : Math.min(0, e - t);
      if (k) { Q[q] += k * ups[0]; Q[q + 1] += k * ups[1]; Q[q + 2] += k * ups[2]; }
      if (x.t > tie.t) { const h = Math.max(t, e) - tie.t * len; if (h < MM(90)) { const rx = dx - t * ups[0], ry = dy - t * ups[1], rz = dz - t * ups[2], r = Math.sqrt(rx * rx + ry * ry + rz * rz) || 1e-9; O.set(rx, ry, rz); const m = Rb(tl.angOf(O) - M.fr) + MM(g.over ?? 15) + .7 * h; if (r > m) { const c = m / r - 1; Q[q] += rx * c; Q[q + 1] += ry * c; Q[q + 2] += rz * c; } } }
      return;
    }
    if (x.s && cuffR[x.s] && x.l > lc - MM(g.cuffW ?? 22) / arms[x.s].L) {   // (a cuff: round the wrist, at its place)
      const A = arms[x.s], c = A.axis(x.l).add(cuffR[x.s].off), u = A.way(x.l); O.set(Q[q] - c.x, Q[q + 1] - c.y, Q[q + 2] - c.z); const s = O.dot(u); O.addScaledVector(u, -s); const r = O.length() || 1e-9, m = Math.min(1, cuffR[x.s](Math.atan2(O.dot(cuffE[x.s][1]), O.dot(cuffE[x.s][0]))) / r);
      Q[q] = c.x + O.x * m + u.x * s * .5; Q[q + 1] = c.y + O.y * m + u.y * s * .5; Q[q + 2] = c.z + O.z * m + u.z * s * .5;
    }
  };
  // the neckline lies on the neck's foot, held there
  const heldAt = (i) => { const x = inf[i]; if (K.grid) return 1; if ((side[i] > .02 || formed[i] > .02) && x.nk > MM(26)) return Math.max(side[i], formed[i]); if (up) return x.nk < MM(1.5) ? 1 : x.nk < MM(26) ? .75 * smooth(MM(26), MM(2), x.nk) : 0; return x.t > K.tTop - MM(2) / len ? 1 : x.t > K.tTop - waist.w / len ? .7 : 0; };
  if (up) for (const l of edgeLoops(T)) { if (l.some((i) => inf[i].nk > MM(2)) && !g.slit) continue; const on = l.filter((i) => inf[i].nk < MM(1.5)); if (on.length < 12) continue;
    let q = l.map((i) => P[i].clone()); const m = l.length; for (let it = 0; it < 14; it++) q = q.map((v, k) => (inf[l[k]].nk < MM(1.5) ? v.clone().lerp(q[(k + 1) % m].clone().add(q[(k + m - 1) % m]).multiplyScalar(.5), it % 2 ? -.42 : .5) : v)); l.forEach((i, k) => { P[i].copy(q[k]); V[3 * i] = q[k].x; V[3 * i + 1] = q[k].y; V[3 * i + 2] = q[k].z; }); }
  if (up) { const o7 = new Float64Array(7); P.forEach((v, i) => { if (inf[i].nk < MM(1.5) && D.at(v.x, v.y, v.z, o7)) { const k = MM(g.neckGap ?? 5) - o7[6]; V[3 * i] += k * o7[3]; V[3 * i + 1] += k * o7[4]; V[3 * i + 2] += k * o7[5]; } }); }
  const side = new Float32Array(n); if (up && !(g.sleeve > 0)) { const o7 = new Float64Array(7), low = (belt ? belt.t : M.tWaist) - .16, rim = edgeLoops(T).flat().filter((i) => inf[i].nk > MM(30) && inf[i].t > low).map((i) => P[i]);
    P.forEach((v, i) => { const x = inf[i]; if (x.t < low) return; let d = Infinity; for (const q of rim) { const e = q.distanceToSquared(v); if (e < d) d = e; } d = Math.sqrt(d); if (d > MM(46)) return; const k = smooth(MM(46), MM(6), d) * smooth(low, low + .11, x.t); side[i] = k * (g.open ? .9 : .55);
      if (D.at(v.x, v.y, v.z, o7) && o7[6] > MM(8)) { const m = (MM(8) - o7[6]) * k; V[3 * i] += m * o7[3]; V[3 * i + 1] += m * o7[4]; V[3 * i + 2] += m * o7[5]; } }); }
  const formed = new Float32Array(n); if (g.formed && belt) {
    const drape = sewnDrape(K, belt.t, Rb, { flare: g.flare, pleats: g.pleats, pleatDeep: g.formed, t0: g.t0, lower: (t, a) => M.read(M.row(Math.max(t, M.tFoot + .02)).hull, a) }), tP = M.tPit - .03, top = M.row(tP).hull;
    const form = (t, a) => { if (t <= belt.t) return drape(t, a); const k = Math.min(1, (t - belt.t) / (tP - belt.t)), up = (t - belt.t) * len, r0 = Rb(a), r1 = M.read(top, a + M.fr) + MM(9); return Math.max(r0 + (r1 - r0) * k ** .85, M.read(M.row(t).hull, a + M.fr) + MM(5)) + MM(9) * Math.exp(-((up / MM(26) - 1) ** 2)) + MM(9) * (pleat(a, g.pleats, 1) - .5) * smooth(0, MM(12), up) * Math.exp(-up / MM(110)); };
    if (g.hang) { const nu = 32, nv = 22, dn = belt.t - g.t0; K.pat = inf.map((x) => (x.t < belt.t ? [((x.a / TAU) % 1 + 1) % 1, Math.min(1, (belt.t - x.t) / dn) ** (1 / 1.15)] : null));
      const low = foldLow(form, g.pleats); K.coarse = Array.from({ length: nv + 1 }, (_, i) => Array.from({ length: nu + 1 }, (_, j) => { const y = belt.t - dn * (i / nv) ** 1.15, b = j / nu * TAU; return tl.axis(y).addScaledVector(tl.out(b + M.fr), low(y, b > Math.PI ? b - TAU : b)); }));
      K.chain = { nu, nv, cuts: g.hang, cutRow: 0, beltRow: -1, seamRows: nv + 1, flags: 'nl', blend: true }; }
    P.forEach((v, i) => { const x = inf[i], k = smooth(M.tPit + .03, M.tPit - .05, x.t); if (k <= 0) return; formed[i] = k; const q = tl.axis(x.t).addScaledVector(tl.out(x.a + M.fr), form(x.t, x.a)); V[3 * i] += (q.x - V[3 * i]) * k; V[3 * i + 1] += (q.y - V[3 * i + 1]) * k; V[3 * i + 2] += (q.z - V[3 * i + 2]) * k; }); }
  const seed = (i) => { const x = inf[i]; if (formed[i] > .5) return 0; return x.s || !tie || K.grid ? 0 : deepAt(x.t) * (2 * pleat(x.a, x.t > tie.t ? np + 3 : np) - 1); };
  const S = ClothSettle.settle({ V, tris: T, nearest: D.at, exact: D.near, far: (c) => D.dist(c[0], c[1], c[2]) > MM(22), unit: U1, gap: (g.gap ?? 4.5) / 1000, full, held: heldAt, seed, pull, weight: (i) => (inf[i].s ? (g.sleeveW ?? .4) : 1), last: g.mat2 ? 5 : 3, steps: K.grid ? 0 : g.steps ?? 200, passes: g.passes ?? 2, smooth: 0, bend: g.bend ?? .3, press: g.press ?? .5, friction: g.friction ?? .45, finish: g.finish ?? 10, slack: 1.02 });
  if (!g.formed && (!K.grid || g.chain)) sewnClear(S, T, M);
  const T2 = performance.now(), pos = P.map((_, i) => new V3(S.P[3 * S.id[i]], S.P[3 * S.id[i] + 1], S.P[3 * S.id[i] + 2])), nrm = P.map((_, i) => new V3(S.n[3 * S.id[i]], S.n[3 * S.id[i] + 1], S.n[3 * S.id[i] + 2]));
  const w = sewnWeights(K, pos, inf), T3 = performance.now(), acc = new Acc(), gone = (t) => g.trim > 0 && K.pat && t.every((i) => K.pat[i] && K.pat[i][1] ** 1.15 < g.trim); acc.w = (q) => q.direct;
  // its UVs: round the body and down it, round each arm and along it (the seam behind, under the arm); a border's own
  const UL = (p.cell || 5) / 1000 * H * 8, PT = Math.max(4, Math.round(TAU * (K.uvR ?? .13 * H) / UL)), PA = Math.max(3, Math.round(TAU * (g.legs ? .065 : .045) * H / UL)), OFF = { '': 0, L: 1000, R: 2000 };
  const art = decorOn(p) && !g.mat2 ? decorCloth(p) : null, TH = art && MM(DECOR_SIZE[p.dc_cloth] || 200), CT = art && Math.max(2, Math.round(TAU * (K.grid ? .85 * K.Rat(g.t0, 0) : K.uvR ?? .13 * H) / (TH * art.ratio))), CA = art && Math.max(1, Math.round(TAU * (g.legs ? .065 : .045) * H / (TH * art.ratio)));
  const high = (t, a, r) => t * len - (K.up && t > M.tPit - .06 ? (r - K.Rat(M.tPit - .06, a + M.fr)) * smooth(M.tPit - .06, M.tPit, t) : 0);   // (over the shoulders: as far as it is out along them too, not only as high)
  const mapU = (i, s) => { const v = P[i];
    if (art) { if (!s) { const [t, a, r] = M.at(v); return [a / TAU * CT + .5, high(t, a, r) / TH, CT]; } const A = arms[s]; A.place(v, pl); const l = pl[0], [dn, e2] = A.e(l), d = v.clone().sub(A.axis(l)); return [OFF[s] + (Math.atan2(d.dot(e2), d.dot(dn)) / TAU + .5) * CA, A.along(v) * A.L / TH, CA]; }
    if (!s) { const [t, a, r] = M.at(v); return [(a + Math.PI) / TAU * PT, high(t, a, r) / UL, PT]; } const A = arms[s]; A.place(v, pl); const l = pl[0], [dn, e2] = A.e(l), d = v.clone().sub(A.axis(l)); return [OFF[s] + (Math.atan2(d.dot(e2), d.dot(dn)) + Math.PI) / TAU * PA, A.along(v) * A.L / UL, PA]; };
  const RAT = (decorBorder(p) || {}).ratio || 6, bandU = (i, b, m) => {   // along the border in its picture's lengths (a whole number of them round), across it 0..1; m: along the neck's slit, on that side of it
    const [name, f, bw] = K.bandOf[b - 1], v = P[i], c = Math.max(0, Math.min(1, (name === 'front' ? f(v) + bw : f(v)) / (name === 'front' ? 2 * bw : bw))), W = name === 'front' ? 2 * bw : bw;
    const two = name === 'neck' && W > MM(50) ? 2 : 1, y = two > 1 ? 2 * (1 - c) : .012 + .976 * (name === 'neck' ? 1 - c : c); if (name === 'front') return [M.at(v)[0] * len / (W * RAT), y, 0]; if (m) return [m * two * edges.neck(v) / (W * RAT), y, 0];   // (a wide yoke: its picture in two rows)
    let a, r; if (name === 'neck') { const d = v.clone().sub(M.neck.NJ); a = Math.atan2(d.x, d.dot(FRONT)); r = (g.neckK ?? 1.22) * M.neck.neckR; } else if (/^cuff/.test(name)) { const A = arms[name.at(-1)]; A.place(v, pl); const [dn, e2] = A.e(pl[0]), d = v.clone().sub(A.axis(pl[0])); a = Math.atan2(d.dot(e2), d.dot(dn)); r = A.radius(Math.min(.95, lc)) + MM(10); } else { a = M.at(v)[1]; r = M.at(v)[2]; r = name === 'hem' ? K.Rat(g.t0, 0) : K.Rat(K.tTop, 0); }
    const per = Math.max(1, Math.round(two * TAU * (r + (two > 1 ? .5 * W : 0)) / (W * RAT))); return [(a / TAU + .5) * per, y, per];
  };
  const ids = new Map(), th = MM(g.thick ?? 1.8), pairs = new Map();
  const patOf = (t) => { if (!K.pat) return [0, 0, 0]; const q = t.map((i) => (K.pat[i] ? K.pat[i][0] : NaN)), k = q.filter((x) => x === x), far = k.length > 1 && Math.max(...k) - Math.min(...k) > .5; return q.map((x) => (far && x < .5 ? 1 : 0)); };
  const vert = (i, u, v, side, z = 0) => { const k = side + i + ',' + Math.round(u * 1e4) + ',' + Math.round(v * 1e4) + ',' + z; let q = ids.get(k); if (q === undefined) { q = acc.vert(side === 'o' ? pos[i] : pos[i].clone().addScaledVector(nrm[i], -th), u, v, { direct: w[i] }); ids.set(k, q); if (K.pat && K.pat[i]) (acc.pat || (acc.pat = []))[q] = [K.pat[i][0] + z, K.pat[i][1]]; } return q; };
  const uvs = T.map((t, k) => {
    const b = K.S_tag ? 0 : (K.tag[k] && K.bandOf[K.tag[k] - 1][2] > 0 ? K.tag[k] : 0), s = b ? '' : (['L', 'R'].find((x) => t.filter((i) => inf[i].s === x && inf[i].l > .06).length >= 2) || '');
    let m = 0; if (b && K.slitD && K.bandOf[b - 1][0] === 'neck') { const c = P[t[0]].clone().add(P[t[1]]).add(P[t[2]]).multiplyScalar(1 / 3); if (K.slitD(c) < edges.neck(c)) m = Math.sin(M.at(c)[1]) < 0 ? -1 : 1; }
    let u0 = null; return t.map((i) => { let [u, v, per] = b ? bandU(i, b, m) : mapU(i, s); if (u0 === null) u0 = u; else if (per) u += Math.round((u0 - u) / per) * per; return [u, v]; });
  });
  const slotOf = (k) => { const b = K.tag[k]; if (!b) return g.mat2 ? [CLOTH, 'quilt'] : [PLATE, 'plate']; const [name, , bw] = K.bandOf[b - 1]; return bw > 0 ? [TRIM, 'trim'] : name === 'second' ? [CLOTH, 'quilt'] : [PLATE, 'plate']; };
  const lined = decorLining(p) && !g.mat2 ? [CLOTH, 'quilt'] : null;
  T.forEach((t, k) => {
    const [mat, role] = slotOf(k), [mi, ri] = (lined && (K.grid || t.every((i) => (inf[i].s ? inf[i].l > lc - .2 : inf[i].t < (tie ? tie.t : M.tWaist) - .03))) ? lined : null) || (mat === TRIM ? (g.mat2 ? [CLOTH, 'quilt'] : [PLATE, 'plate']) : [mat, role]), z = patOf(t); if (gone(t)) return; const a = t.map((i, q) => vert(i, ...uvs[k][q], 'o', z[q])), b = t.map((i, q) => vert(i, ...uvs[k][q], 'i', z[q])); acc.face(a, mat, role); acc.face([b[2], b[1], b[0]], mi, ri); a.forEach((x, q) => pairs.set(x, b[q]));
  });
  const eo = new Map(); T.forEach((t, k) => { for (let q = 0; q < 3; q++) eo.set(t[q] * 4194304 + t[(q + 1) % 3], [k, q]); });
  const loops = edgeLoops(T);
  for (const l of loops) for (let q = 0; q < l.length; q++) { const e = eo.get(l[q] * 4194304 + l[(q + 1) % l.length]); if (!e) continue; const [k, c] = e, [mat, role] = slotOf(k), t = T[k], x = t[c], y = t[(c + 1) % 3], ux = uvs[k][c], uy = uvs[k][(c + 1) % 3], z = patOf(t), zx = z[c], zy = z[(c + 1) % 3]; if (gone(t)) continue; acc.face([vert(y, ...uy, 'o', zy), vert(x, ...ux, 'o', zx), vert(x, ...ux, 'i', zx), vert(y, ...uy, 'i', zy)], mat, role); }
  const cg = new THREE.BufferGeometry(); cg.setAttribute('position', new THREE.BufferAttribute(Float32Array.from(pos.flatMap((v) => [v.x, v.y, v.z])), 3)); cg.setIndex(T.flat()); cg.computeBoundsTree({ indirect: true });   // (its triangles' numbers stay T's)
 
  const T4 = performance.now(), part = { side: 'C', acc, R: .02 * H, pairs, ...sewnMask(K, cg, pos, loops) };
  part.sewn = { K, inf, pos, nrm, w, loops, geo: cg, T, belt, waist };
  window.agSewn = part.sewn;   // (the tests: the pattern as it fell)
  window.agFall = { ms: { all: Math.round(performance.now() - T0), cut: Math.round(T1 - T0), fall: Math.round(T2 - T1), weights: Math.round(T3 - T2), mesh: Math.round(T4 - T3), mask: Math.round(performance.now() - T4), ...S.ms }, points: S.points, edges: S.edges, moved: +S.moved.toFixed(3) };
  return part;
}
// the weights: the skin's nearest there, evened over the cloth; a skirt's from the hips and the thighs as before
function sewnWeights(K, pos, inf) {
  const { M, T, g } = K, n = pos.length, G = bodyGeo, ix = G.index.array, PA = G.attributes.position, Q = { point: new V3(), distance: 0, faceIndex: -1 }, A = new V3(), B = new V3(), C = new V3(), bc = new V3();
  const skin = skinTree(), bad = boneNames.map((x) => /Head|Eye|Jaw/i.test(x)), iH = boneNames.indexOf((PB.hips || PB.spine).name), of = (k, d) => (PB[k] ? boneNames.indexOf(PB[k].name) : d), iL = of('upleg_L', iH), iR = of('upleg_R', iH), iLs = of('leg_L', iL), iRs = of('leg_R', iR);
  let W = pos.map((P, i) => {
    const m = new Map(), c = skin.boundsTree.closestPointToPoint(P, Q), f = 3 * c.faceIndex, sx = skin.index.array; A.fromBufferAttribute(PA, sx[f]); B.fromBufferAttribute(PA, sx[f + 1]); C.fromBufferAttribute(PA, sx[f + 2]); THREE.Triangle.getBarycoord(c.point, A, B, C, bc);
    [[sx[f], bc.x], [sx[f + 1], bc.y], [sx[f + 2], bc.z]].forEach(([v, s]) => { for (let k = 0; k < 4; k++) { const x = vW[4 * v + k] * Math.max(0, s), b = vBone[4 * v + k]; if (x > 0 && !bad[b]) m.set(b, (m.get(b) || 0) + x); } });
    const x = inf[i], sv = g.legs ? 0 : smooth(M.tCr + .1, M.tCr - .02, x.t);
    if (sv > 0 && !x.s) {   // (below the hips: half with the thighs in front, all with the hips behind; the shins further down)
      const kk = CLOTH_LEG_RIDE * (.55 + .45 * Math.cos(x.a)), sL = THREE.MathUtils.clamp(.5 + 4 * M.tl.out(x.a + M.fr).x, 0, 1), ks = .6 * smooth(M.tKnee + .04, M.tKnee - .4, x.t);
      for (const [b, v] of m) m.set(b, v * (1 - sv)); const ad = (b, v) => m.set(b, (m.get(b) || 0) + v * sv); ad(iH, 1 - kk); ad(iL, kk * sL * (1 - ks)); ad(iR, kk * (1 - sL) * (1 - ks)); ad(iLs, kk * sL * ks); ad(iRs, kk * (1 - sL) * ks);
    }
    return m;
  });
  const nb = pos.map(() => new Set()); for (const [a, b, c] of T) { nb[a].add(b).add(c); nb[b].add(a).add(c); nb[c].add(a).add(b); }
  for (let it = 0; it < (g.evenW ?? 10); it++) W = W.map((m, i) => { const r = new Map(); let s = 0; const ad = (q, k) => { let z = 0; for (const v of q.values()) z += v; if (z < 1e-9) return; for (const [b, v] of q) r.set(b, (r.get(b) || 0) + k * v / z); s += k; }; ad(m, 1); const l = nb[i], k = 1.4 / Math.max(1, l.size); for (const j of l) ad(W[j], k); for (const [b, v] of r) r.set(b, v / s); return r; });
  void ix; void n;
  return W.map((m) => { const top = [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 4), s = top.reduce((z, x) => z + x[1], 0) || 1; if (!top.length) top.push([iH, 1]); while (top.length < 4) top.push([top[0][0], 0]); return [top.map((x) => x[0]), top.map((x) => x[1] / s)]; });
}
let skinTreeFor = null, skinTreeC = null;
function skinTree() {   // the skin alone (what is worn on it aside)
  if (skinTreeFor === bodyGeo) return skinTreeC; const g = new THREE.BufferGeometry(), ix = bodyGeo.index.array; g.setAttribute('position', bodyGeo.attributes.position);
  const l = []; for (let f = 0; f < ix.length; f += 3) if (ix[f] < SKIN_VERTS) l.push(ix[f], ix[f + 1], ix[f + 2]); g.setIndex(l); g.computeBoundsTree(); skinTreeFor = bodyGeo; return (skinTreeC = g);
}
// the skin under it hidden: only where the cloth is over it all round, well in from its openings, none of it below the hips
function sewnMask(K, cg, pos, loops) {
  const { M, g, lc } = K, H = M.H, limbs = K.limbs || M.arms, all = () => true; all.key = 'sewn_all';
  const S = bodySkin(new Set(g.legs ? ['torso', 'thigh', 'shin'] : ['torso', 'upper_arm', 'forearm']), all), NS = normalsOfMesh(S.pos, S.tris), far = .14 * H, c30 = Math.cos(D_(MASK_CONE)), s30 = Math.sin(D_(MASK_CONE)), hid = new Set(), free = [], pl = [0, 0];
  const cell = new Map(), hs = MM(EDGE_FREE), ck = (v) => Math.floor(v.x / hs) + ',' + Math.floor(v.y / hs) + ',' + Math.floor(v.z / hs); for (const l of loops) for (const i of l) (cell.get(ck(pos[i])) || cell.set(ck(pos[i]), []).get(ck(pos[i]))).push(pos[i]);
  const byEdge = (P) => { for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (let c = -1; c <= 1; c++) for (const q of cell.get(Math.floor(P.x / hs + a) + ',' + Math.floor(P.y / hs + b) + ',' + Math.floor(P.z / hs + c)) || []) if (q.distanceToSquared(P) < hs * hs) return true; return false; };
  S.pos.forEach((P, i) => {
    const ks = S.lks[i] || []; if (!ks.length) return; const tP = M.at(P)[0]; let ok = (g.legs ? tP < K.tTop - .02 : tP > M.tCr + .12) && !byEdge(P);
    if (ok && K.limbed) for (const s in limbs) { limbs[s].place(P, pl); if (pl[1] < .12 * H && (lc - pl[0]) * limbs[s].L < MM(CUFF_FREE)) ok = false; }
    if (ok) { const v = NS[i], t1 = (Math.abs(v.y) < .9 ? new V3(0, 1, 0) : new V3(1, 0, 0)).cross(v).normalize(), t2 = v.clone().cross(t1), O = P.clone().addScaledVector(v, -MM(1)); ok = [v, ...[t1, t1.clone().negate(), t2, t2.clone().negate()].map((t) => v.clone().multiplyScalar(c30).addScaledVector(t, s30))].every((d) => castOn(cg, O, d, far)); }
    for (const k of ks) if (ok) hid.add(k); else free.push(k);
  });
  for (const k of free) hid.delete(k); void g;
  return { mask: hid, maskFree: free };
}

// ---- the garments (the drawings of how they sit: work/cloth_refs): each cut's own measures, the sliders over them
const SEWN = {
  shirt: { slit: 62, slits: [[90, .5], [-90, .5]], ease: 22, flare: 44, lace: true, cuff: 7, sleeveLong: .07, sleeveEase: 6, pit: 6, blouse: .06, boat: 6 },
  short: { slit: 55, slits: [[90, .45], [-90, .45]], ease: 22, flare: 40, lace: true, cuffEase: 9, sleeveEase: 7, pit: 7, blouse: .06, boat: 6 },
  sleeveless: { slit: 55, slits: [[90, .45], [-90, .45]], ease: 20, flare: 38, lace: true, sleeve: 0, blouse: .05 },
  long: { slit: 70, slits: [[90, .62], [-90, .62]], ease: 26, flare: 84, lace: true, cuffEase: 14, sleeveEase: 9, pit: 9, blouse: .05 },
  rolled: { slit: 55, slits: [[90, .5], [-90, .5]], ease: 22, flare: 40, lace: true, cuffEase: 12, sleeveEase: 8, pit: 7, roll: true, blouse: .05 },
  // a woman's (the drawings fit_skirt, fit_dress): a gathered blouse; a kirtle laced at its sides, gored to the ground; a
  // dress with a dagged skirt over its own; a laced bodice without sleeves, two skirts from it
  blouse: { ease: 24, flare: 14, puff: 26, cuff: 5, sleeveLong: .2, pleats: 13, pleatDeep: 5, scoop: 14, boat: 16, blouse: .11, tuck: 70 },
  kirtle: { fit: 'fitted', ease: 6, taper: 1, seam: 9, scoop: 22, boat: 24, cuff: 7, sleeveLong: .12, sleeveEase: 6, pit: 5, blouse: .01, sideLace: true, skirt: { flare: 255, pleats: 18, pleatDeep: 52 } },
  overskirt: { ease: 13, taper: 1, seam: 9, scoop: 16, boat: 16, sleeveEase: 6, cuffEase: 5, sleeveLong: .08, blouse: .05, pleats: 16, pleatUp: 9, skirt: { flare: 185, pleats: 19, pleatDeep: 40 }, over: { len: .62, flare: 270, pleats: 16, pleatDeep: 46, points: 13, pointDeep: 44 } },
  bodice: { fit: 'fitted', ease: 5, taper: 1, seam: 9, scoop: 50, scoopP: 1.2, boat: 26, sleeve: 0, blouse: 0, frontLace: true, skirt: { flare: 185, pleats: 19, pleatDeep: 40 }, over: { len: .74, flare: 250, pleats: 17, pleatDeep: 46 } },
  // a tabard: a front and a back in one, a hole for the head, belted, its sides open from the arm down
  tabard: { sleeve: 0, armhole: .1, holeEase: 34, ease: 26, flare: 46, scoop: 18, boat: 10, blouse: -.06, taper: .9, open: [[90, 34], [-90, 34]], pleats: 13, pleatDeep: 5, pleatUp: 5, cell: 14, bend: .8, over: 7, dart: .95, formed: 34, hang: [7, 24] },
};
const TABARD = SEWN.tabard; delete SEWN.tabard;   // (a piece of its own, not a tunic's cut)
function sewnTabard(p) {
  const M = sewnMeasure(), top = joint('neck').y + p.tabard_lift / 100 * M.H, t0 = torsoT(new V3(0, top - p.tabard_len / 100 * M.H, joint('hips').z)), tB = torsoT(new V3(0, joint('hips').y + p.tabard_belt / 100 * M.H, joint('hips').z));
  const g = { ...TABARD, t0: Math.max(t0, M.tFoot + MM(30) / M.tl.len), ease: TABARD.ease * (.6 + .4 * (p.tabard_gap ?? 1)), flare: 30 + 1.1 * (p.tabard_flare ?? 15), belt: { t: Math.max(M.tCr + .14, Math.min(M.tPit - .12, tB)), w: 30 }, bands: decorBands(p), hemAt: sewnRag(p, M, .2 * M.H) };
  const part = decorSew(sewnPiece(p, g), p); sewnBelt(part, p, 3); sewnHems(part, p, TABARD); return [sewnChains(part)];
}
// a skirt by itself: gathered into its band; its cloth on chains (the game's cloth)
function sewnSkirtPiece(p) {
  const M = sewnMeasure(), H = M.H, tT = torsoT(new V3(0, joint('hips').y + p.skirt_lift / 100 * H, joint('hips').z)), L = p.skirt_len / 100 * H / M.tl.len, slit = Math.max(0, Math.min(1, (p.skirt_slit || 0) / 100));
  const part = decorSew(sewnPiece(p, { bands: decorBands(p), hemAt: sewnRag(p, M, .26 * M.H), skirt: true, chain: true, top: 'waist', tTop: tT, t0: Math.max(tT - L, M.tFoot + MM(30) / M.tl.len), close: 3 + 8 * (p.skirt_gap ?? .5), flare: Math.min(L * M.tl.len / MM(1), 900) * (p.skirt_flare ?? 45) / 100 * .7, pleats: 19, pleatDeep: 46 * (p.sk_folds ?? 1), slitUp: slit }), p);
  sewnBelt(part, p, 6); sewnHems(part, p, {}); return [sewnChains(part)];
}
const TROUSERS = {   // ease: mm round the leg; long: how much longer than the leg (it gathers over the band); cuff: the band's ease, 0 an open hem
  long: { ease: 13, cuffEase: 10, cuff: 6, long: .09, loose: .3, folds: .3, bend: .4 },
  breeches: { ease: 23, cuffEase: 20, cuff: 4, long: .05, loose: .75, folds: .45, garter: true },
  short: { ease: 24, cuffEase: 28, cuff: 0, long: .03, loose: .8, folds: .45 },
  harem: { ease: 38, cuffEase: 32, cuff: 5, long: .07, loose: 1, folds: .55, garter: true, drop: 32 },
};
function sewnTrousers(p) {
  const M = sewnMeasure(), C = TROUSERS[p.tr_cut], k = .35 + .65 * p.loose / C.loose, f = .3 + .7 * p.folds / C.folds, tT = Math.max(M.tCr + .14, p.t0), lc = Math.max(.2, Math.min(.945, p.t1));
  const g = { legs: { drop: C.drop ?? 12 }, top: 'waist', tTop: tT, t0: M.tCr - .12, sleeve: lc, cuffAt: 1, ease: 9 + 7 * k, flare: 0, sleeveEase: C.ease * k, cuffEase: C.cuffEase * k, pit: 5, cuff: C.cuff ? C.cuff + p.gap * 30 : 0, cuffW: C.garter ? 30 : 22, sleeveLong: C.long * f, sleeveW: .8, pleats: 14, pleatDeep: 5 * f, band: 14, bend: C.bend ?? .3, thick: 2 };
  const part = decorSew(sewnPiece(p, g), p, { noFur: true }), { K, geo, nrm } = part.sewn, { tl } = M, near = sewnNear(part), H = M.H, far = .6 * H;
  sewnBelt(part, p, 6);
  { const d = tl.out(M.fr), h = castOn(geo, tl.axis(tT - MM(12) / tl.len).addScaledVector(d, far), d.clone().negate(), far); if (h) { const q = near(h.point), N = nrm[q.i]; bow(part.acc, h.point.clone().addScaledVector(d, MM(6)), N, tl.u.clone(), .014 * H, q); } }   // its string tied in front
  if (C.garter) for (const s in K.limbs) { const A = K.limbs[s], l = lc - MM(17) / A.L, m3 = A.ring(lc - MM(15) / A.L), c = A.axis(l).add(m3.off), [e1, e2] = A.e(l), q3 = [m3, A.ring(lc, m3.off), A.ring(lc - MM(30) / A.L, m3.off)], rg = (x) => Math.max(...q3.map((r) => r(x))); for (const o of [-3, 3]) { let over = 0; const q = Array.from({ length: 36 }, (_, j) => { const x = j / 36 * TAU, d = e1.clone().multiplyScalar(Math.cos(x)).addScaledVector(e2, Math.sin(x)), C0 = c.clone().addScaledVector(A.way(l), MM(o)), h = castOn(geo, C0.clone().addScaledVector(d, .2 * H), d.clone().negate(), .2 * H); const r0 = rg(x) + MM(g.cuff); if (h && .2 * H - h.distance > r0 + MM(12)) over++; return C0.addScaledVector(d, Math.min(r0 + MM(12), h ? .2 * H - h.distance : r0) + MM(1.6)); }); if (over < 5) tubeAlong(part.acc, q, MM(3), LEATHER, 'strap', q.map((v) => near(v)), 8, true); } }
  sewnHems(part, p, C); return [part];
}
const sewnRag = (p, M, r) => { const j = decorJag(p, r); return j && ((a) => j(a) / M.tl.len); };   // a ragged hem (cloth_decor.js)
function sewnGarment(p, C) {
  const M = sewnMeasure(), k = (p.tn_ease ?? 8) / 8, f = p.tn_folds ?? 1, belt = +(p.tn_belt ?? 0), hem = (p.tn_hem ?? 45) / 100, t0 = Math.max(M.tCr - hem * M.thigh, M.tFoot + MM(C.stiff ? 42 : 18) / M.tl.len);
  const deep = (C.pleatDeep ?? 8) * f, fl = (x) => (x ?? 38) * (.4 + .6 * f) * (C.seam ? 1 : Math.max(.6, hem));
  const tW = M.tWaist, g = { ...C, skirt: null, sleeve: C.sleeve ?? (p.tn_sleeve ?? 100) / 100, t0: C.skirt ? tW - MM(13) / M.tl.len : C.tuck ? tW - MM(C.tuck) / M.tl.len : t0, ease: (C.ease ?? 28) * k * (C.fit === 'fitted' ? 1 : .7 + .3 * f), flare: C.tuck ? 0 : fl(C.flare), belt: belt ? { w: belt === 3 ? 30 : 14 } : C.seam ? { w: C.seam } : C.tuck ? { w: 12 } : null, pleatDeep: deep };
  const bands = decorBands(p), ends = C.skirt || C.tuck; if (bands) g.bands = { ...bands, hem: ends ? 0 : bands.hem }; if (!ends) g.hemAt = sewnRag(p, M, .19 * M.H);
  const part = decorSew(sewnPiece(p, g), p, { buttons: true, noHem: !!ends, to: ends ? tW + MM(20) / M.tl.len : t0 + MM((bands ? bands.hem : 0) + 40) / M.tl.len, share: C.skirt ? .5 : 1 }), out = [part];
  const skirt = (O, lower, mat2, share) => { const tT = tW + MM(lower ? 5 : 3) / M.tl.len, step = TAU / (O.points || 1); return decorSew(sewnPiece(p, { skirt: true, top: 'waist', tTop: tT, t0: tT - (tT - t0) * share, lower, flare: fl(O.flare) * share, pleats: O.pleats, pleatDeep: O.pleatDeep * f, points: O.points, bands: bands && { hem: bands.hem, front: bands.front }, mat2,
    carry: { main: !lower, share }, trim: !lower && C.over ? C.over.len - MM(70 + (C.over.pointDeep || 0) / 2) / ((tT - t0) * M.tl.len) : 0,
    hemAt: O.points ? (a) => { const x = Math.abs(((a / step) % 1 + 1) % 1 - .5) * 2; return MM(O.pointDeep) * (x - .5) / M.tl.len; } : sewnRag(p, M, .27 * M.H) }), p, { noFur: !!O.points }); };
  if (C.skirt) { out.push(skirt(C.skirt, null, false, 1)); if (C.over) out.push(skirt(C.over, sewnOutline(out[1]), true, C.over.len)); for (const q of out.slice(1)) sewnHems(q, p, C); out[1].sewn.K.chain.blend = true; sewnChains(out[1]); if (out[2]) sewnChains(out[2], out[1]); }
  if (belt) sewnBelt(part, p, belt, out.at(-1)); else if (C.seam) sewnBelt(part, p, C.over ? 5 : 4, out.at(-1));
  if (C.lace && g.slit && !bands && !(decorOn(p) && p.dc_buttons)) sewnLace(part, p);
  if (C.frontLace && !(bands && bands.front)) sewnCross(part, 0, M.tl, .1);
  if (C.sideLace) for (const s of [-1, 1]) sewnCross(part, s * 58, M.tl, .5);
  sewnHems(part, p, C);
  return out;
}
// how far out a finished skirt is at a height and an angle (its farthest there and a little round it)
function sewnOutline(part) {
  const { K, pos, inf } = part.sewn, { M } = K, NA = 96, t1 = part.sewn.belt ? part.sewn.belt.t + .02 : K.tTop, t0 = K.g.t0 - .04, n = Math.max(8, Math.round((t1 - t0) * M.tl.len / MM(16))), m = new Float32Array((n + 1) * NA);
  pos.forEach((v, i) => { if (inf[i].s) return; const [t, a, r] = M.at(v), y = (t1 - t) / (t1 - t0) * n; if (y < -1 || y > n + 1) return; const yi = Math.max(0, Math.min(n, Math.round(y))), j = Math.round((((a + M.fr) / TAU) % 1 + 1) % 1 * NA) % NA; m[yi * NA + j] = Math.max(m[yi * NA + j], r); });
  let q = m; const at = (x, i, j) => x[Math.max(0, Math.min(n, i)) * NA + (j + NA) % NA];
  for (let it = 0; it < 2; it++) { const o = new Float32Array(q.length); for (let i = 0; i <= n; i++) for (let j = 0; j < NA; j++) { let x = 0; for (const [a, b] of [[0, 0], [1, 0], [-1, 0], [0, 1], [0, -1]]) x = Math.max(x, at(q, i + a, j + b)); o[i * NA + j] = x; } q = o; }
  for (let it = 0; it < 2; it++) { const o = new Float32Array(q.length); for (let i = 0; i <= n; i++) for (let j = 0; j < NA; j++) o[i * NA + j] = (at(q, i, j) * 2 + at(q, i - 1, j) + at(q, i + 1, j) + at(q, i, j - 1) + at(q, i, j + 1)) / 6; q = o; }
  return (t, a) => { const y = Math.max(0, Math.min(n - 1e-3, (t1 - t) / (t1 - t0) * n)), i = Math.floor(y), u = ((a / TAU) % 1 + 1) % 1 * NA, j = Math.floor(u), e = u - j, f = y - i; return (at(q, i, j) * (1 - e) + at(q, i, j + 1) * e) * (1 - f) + (at(q, i + 1, j) * (1 - e) + at(q, i + 1, j + 1) * e) * f; };
}
// the cloth's point nearest a place: its weights for what is sewn on it
function sewnNear(part) {
  const { geo, T, pos, w } = part.sewn, Q = { point: new V3(), distance: 0, faceIndex: -1 };
  return (P) => { const c = geo.boundsTree.closestPointToPoint(P, Q), t = T[c.faceIndex], i = t.reduce((a, b) => (pos[a].distanceToSquared(P) < pos[b].distanceToSquared(P) ? a : b)); return { direct: w[i], i, point: c.point.clone() }; };
}
function sewnBelt(part, p, kind, top = part) {   // 1 gathered on a thread (nothing seen), 2 a cord tied in front, 3 a strap with a buckle; 4, 5 a waist's seam (5: a second skirt sewn into it)
  if (kind < 2) return;
  const { K, geo } = part.sewn, belt = part.sewn.belt || { t: K.tTop, w: MM(6) }, { M } = K, { tl } = M, NA = 72, far = .6 * M.H, near = sewnNear(part), bw = kind === 3 ? MM(13) : MM(5), th = kind === 3 ? MM(3) : 0, sk = top !== part ? top.sewn : null;
  const ts = [belt.t - bw / tl.len, belt.t, belt.t + bw / tl.len], held = (() => {   // (round the cloth it holds, not what hangs over it from above)
    const { inf, pos } = sk || part.sewn; let r = new Array(NA).fill(0); inf.forEach((x, i) => { if (x.s || Math.abs(x.t - (sk ? sk.K.tTop : belt.t)) * tl.len > (sk ? MM(2) : belt.w * .5 + MM(3))) return; const [, a, d] = M.at(pos[i]), j = Math.round((((a + M.fr) / TAU) % 1 + 1) % 1 * NA) % NA; r[j] = Math.max(r[j], d); });
    r = r.map((x, j) => x || Math.max(r[(j + 1) % NA], r[(j + NA - 1) % NA])); r = convexRow(r); return r.map((_, j) => (r[(j + NA - 1) % NA] + 2 * r[j] + r[(j + 1) % NA]) / 4 + MM(1.2)); })();
  const rows = ts.map(() => held), rowAt = (i, a) => M.read(rows[i], a), faceAt = (a) => near(tl.axis(belt.t).addScaledVector(tl.out(a), rowAt(1, a)));
  if (kind === 3) { const W = { ts, rowAt, rAt: (a) => Math.max(...rows.map((r) => M.read(r, a))), face: (j) => faceAt(j / 72 * TAU), faceAt }; ringBand(part.acc, tl, W, LEATHER, 'strap', th); ringBuckle(part.acc, tl, W, M.fr, bw, th);
    const a0 = M.fr + D_(12), pts = lin(0, 1, 7).map((x) => { const a = a0 + D_(26) * x; return tl.axis(belt.t - x * x * .012).addScaledVector(tl.out(a), rowAt(1, a) + th + MM(1.6)); }); solid(part.acc, lin(0, 1, 7), [-1, 1], false, (i, j, s) => pts[i].clone().addScaledVector(tl.u, [-1, 1][j] * bw * (1 - .25 * (i === 6 ? 1 : 0))).addScaledVector(tl.out(a0), s * MM(2.4)), LEATHER, 'strap', (i, j) => [i * .05, j * .05], (i) => near(pts[i])); }
  else if (kind === 6) { const W = { ts: [belt.t - MM(24) / tl.len, belt.t - MM(12) / tl.len, belt.t + MM(1) / tl.len], rowAt, rAt: (a) => Math.max(...rows.map((r) => M.read(r, a))), face: (j) => faceAt(j / 72 * TAU), faceAt }; ringBand(part.acc, tl, W, PLATE, 'plate', MM(2.6)); }
  else if (kind >= 4) { const pts = Array.from({ length: NA }, (_, j) => tl.axis(belt.t).addScaledVector(tl.out(j / NA * TAU), rowAt(1, j / NA * TAU) - MM(.5))); tubeAlong(part.acc, pts, MM(4.2), kind === 5 ? CLOTH : PLATE, kind === 5 ? 'quilt' : 'plate', pts.map((q) => near(q)), 8, true, .7); }
  else { const pts = Array.from({ length: NA }, (_, j) => tl.axis(belt.t).addScaledVector(tl.out(j / NA * TAU), rowAt(1, j / NA * TAU) + MM(2))); for (const s of [-1, 1]) tubeAlong(part.acc, pts.map((q) => q.clone().addScaledVector(tl.u, s * MM(2.4))), MM(2.8), LEATHER, 'strap', pts.map((q) => near(q)), 8, true);
    const a = M.fr + D_(14), at = (y) => { const d = tl.out(a), t = belt.t - y / tl.len, h = castOn(geo, tl.axis(t).addScaledVector(d, far), d.clone().negate(), far); return tl.axis(t).addScaledVector(d, (h ? far - h.distance : rowAt(1, a)) + MM(3)); }, side = new V3().crossVectors(tl.u, tl.out(a));
    for (const [L, s] of [[MM(150), 1], [MM(118), -1]]) { const q = lin(0, 1, 10).map((x) => at(x * L).addScaledVector(side, s * MM(3 + 9 * x))); tubeAlong(part.acc, q, MM(2.6), LEATHER, 'strap', q.map((v) => near(v)), 8, false); rivet(part.acc, q[9], tl.out(a), MM(5), LEATHER, 'strap', near(q[9])); } rivet(part.acc, at(0), tl.out(a), MM(8), LEATHER, 'strap', near(at(0))); }
}
function sewnLace(part, p) {   // the slit laced across, tied at its top
  const { K, inf, pos, nrm, w } = part.sewn, { M, edges, g } = K, slit = MM(g.slit), side = [[], []];
  part.sewn.loops.flat().forEach((i) => { const x = inf[i]; if (x.nk < slit * .98 && Math.abs(x.a) * x.r < MM(3) && Math.cos(x.a) > .5 && !x.s) side[(K.P[i].clone().sub(M.tl.a).dot(M.tl.out(M.fr + Math.PI / 2)) > 0) ? 1 : 0].push(i); });
  if (side.some((s) => s.length < 2)) return; const pick = (s, d) => s.reduce((a, b) => (Math.abs(inf[a].nk - d) < Math.abs(inf[b].nk - d) ? a : b)), at = (i, s) => { const v = pos[i].clone().addScaledVector(nrm[i], MM(.8)), o = M.tl.out(M.fr + Math.PI / 2); return v.addScaledVector(o, (s ? 1 : -1) * MM(5)); };
  const ds = lin(.12, .8, 4).map((x) => x * slit); for (let k = 0; k < 3; k++) for (const s of [0, 1]) { const a = pick(side[s], ds[k + 1]), b = pick(side[1 - s], ds[k]); cord(part.acc, at(a, s), at(b, 1 - s), nrm[a], MM(1.2), { direct: w[a] }); }
  const a = pick(side[0], ds[0]), b = pick(side[1], ds[0]), c = at(a, 0).add(at(b, 1)).multiplyScalar(.5); bow(part.acc, c.addScaledVector(nrm[a], MM(1.5)), nrm[a], M.tl.u.clone(), .011 * M.H, { direct: w[a] });
}
function sewnCross(part, deg, tl, topGap) {   // a lacing down the bodice at an angle: eyelets either side, a cord across and across, a bow at the waist
  const { K, geo, belt } = part.sewn, { M } = K, H = M.H, near = sewnNear(part), a0 = M.fr + D_(deg), far = .6 * H, seg = part.acc;
  const at = (t, off) => { const c = tl.axis(t), d = tl.out(a0), e = new V3().crossVectors(tl.u, d), O = c.clone().addScaledVector(e, off).addScaledVector(d, far), h = castOn(geo, O, d.clone().negate(), far); return h ? h.point.clone().addScaledVector(d, MM(1.6)) : null; };
  let tT = M.tPit + .02; if (!deg) { for (let t = M.tNeck; t > M.tBust; t -= .01) { const q = at(t, MM(16)); if (q) { tT = t - MM(16) / tl.len; break; } } } else tT = belt.t + (M.tBust - belt.t) * (1 - topGap * .5);
  const tB = belt.t + MM(14) / tl.len, n = Math.max(4, Math.round((tT - tB) * tl.len / MM(24))), ts = lin(tT, tB, n), hw = MM(deg ? 13 : 16), row = ts.map((t) => [at(t, -hw), at(t, hw)]);
  for (let i = 0; i < n; i++) for (const s of [0, 1]) { const P = row[i][s]; if (!P) continue; const f = near(P), N = part.sewn.nrm[f.i]; rivet(seg, P, N, MM(2.6), LEATHER, 'strap', f); const Q = i < n - 1 && row[i + 1][1 - s]; if (Q) { const m = P.clone().add(Q).multiplyScalar(.5), g2 = near(m); m.copy(g2.point).addScaledVector(part.sewn.nrm[g2.i], MM(2.6)); for (const [x, y] of [[P, m], [m, Q]]) cord(seg, x, y, N, MM(1.5), f); } }
  const B = at(tB - MM(6) / tl.len, 0); if (B) { const f = near(B), N = part.sewn.nrm[f.i]; bow(seg, B.addScaledVector(N, MM(3)), N, tl.u.clone(), .014 * H, f); }
}
function sewnHems(part, p, C) {   // each open edge turned in and sewn: a low roll along it
  if (C.raw) return; const { loops, pos, nrm, w } = part.sewn;
  const at = new Map(), ck = (v) => Math.round(v.x / MM(.4)) + ',' + Math.round(v.y / MM(.4)) + ',' + Math.round(v.z / MM(.4)); for (const l of loops) for (const i of l) at.set(ck(pos[i]), (at.get(ck(pos[i])) || 0) + 1);
  for (const l0 of loops) { const seam = l0.map((i) => at.get(ck(pos[i])) > 1); if (!seam.some((x) => x)) { put(l0, true); continue; } const s0 = seam.indexOf(true), l = l0.map((_, k) => l0[(k + s0) % l0.length]).concat(l0[s0]), z = l.map((i) => at.get(ck(pos[i])) > 1); let run = [l[0]]; for (let k = 1; k < l.length; k++) { if (!z[k]) run.push(l[k]); else { run.push(l[k]); if (run.length > 3) put(run, false); run = [l[k]]; } } }
  function put(l, closed) {   // (none rolled where there is fur, or a ragged edge)
    const B = part.sewn.bare; if (!B || !l.some((i) => B.has(i))) { roll(l, closed); return; } const s = closed ? l.findIndex((i) => B.has(i)) : 0; let run = []; for (const i of [...l.slice(s), ...l.slice(0, s)]) { if (!B.has(i)) { run.push(i); continue; } if (run.length > 3) roll(run, false); run = []; } if (run.length > 3) roll(run, false); }
  function roll(l, closed) { const m = l.length; let q = l.map((i) => pos[i]); for (let it = 0; it < 2; it++) q = q.map((v, k) => (v.distanceTo(q[(k + 1) % m]) > MM(30) || (!closed && (k === 0 || k === m - 1)) ? v : v.clone().lerp(q[(k + 1) % m].clone().add(q[(k - 1 + m) % m]).multiplyScalar(.5), .4)));
    tubeAlong(part.acc, q.map((v, k) => v.clone().addScaledVector(nrm[l[k]], -MM(.6))), MM(2.1), part.sewn.K.g.mat2 ? CLOTH : PLATE, part.sewn.K.g.mat2 ? 'quilt' : 'plate', l.map((i) => ({ direct: w[i] })), 6, closed, .7); }
}
