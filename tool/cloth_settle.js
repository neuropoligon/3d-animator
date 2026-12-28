// Cloth that hangs: a garment built round the body (armour_gen_editor.html clothPiece, hangingCloth) is sewn a little
// larger than it was built and let fall under its own weight onto the body until it rests - its folds are where the
// spare cloth goes, not drawn on it. Position-based dynamics (small steps, one pass of the constraints each: XPBD):
// edges keep their lengths (they give way to pressure more easily than to a pull: cloth buckles), triangles next to one
// another resist bending, the body and what is worn on it push the cloth out (the nearest place of the body looked up
// every few steps, a plane between), with friction. Numbers in metres of a man 1.75 m tall (unit: this body's metre).
// No three.js here: the page gives nearest(x, y, z, out), the tests give their own.
(function (root) {
  'use strict';

  // the garment's points: vertices at the same place are one (a texture's seam has two)
  function weld(P, n, eps) {
    const cell = new Map(), id = new Int32Array(n), pos = [];
    for (let i = 0; i < n; i++) {
      const x = P[3 * i], y = P[3 * i + 1], z = P[3 * i + 2], a = Math.floor(x / eps), b = Math.floor(y / eps), c = Math.floor(z / eps);
      let hit = -1;
      for (let u = a - 1; u <= a + 1 && hit < 0; u++) for (let v = b - 1; v <= b + 1 && hit < 0; v++) for (let w = c - 1; w <= c + 1 && hit < 0; w++) {
        const l = cell.get(u + ',' + v + ',' + w); if (!l) continue;
        for (const k of l) if ((pos[3 * k] - x) ** 2 + (pos[3 * k + 1] - y) ** 2 + (pos[3 * k + 2] - z) ** 2 < eps * eps) { hit = k; break; }
      }
      if (hit < 0) { hit = pos.length / 3; pos.push(x, y, z); const k = a + ',' + b + ',' + c; (cell.get(k) || cell.set(k, []).get(k)).push(hit); }
      id[i] = hit;
    }
    return { id, pos: Float64Array.from(pos) };
  }

  // edges, and for each edge between two triangles the two points across it
  function links(tris) {
    const m = new Map();
    for (const [a, b, c] of tris) for (const [x, y, z] of [[a, b, c], [b, c, a], [c, a, b]]) {
      if (x === y) continue;
      const k = x < y ? x * 4194304 + y : y * 4194304 + x, e = m.get(k);
      if (!e) m.set(k, [Math.min(x, y), Math.max(x, y), z, -1]); else if (e[3] < 0 && e[2] !== z) e[3] = z;
    }
    return [...m.values()];
  }

  function normals(P, tris, out) {
    out.fill(0);
    for (const [a, b, c] of tris) {
      const ax = P[3 * a], ay = P[3 * a + 1], az = P[3 * a + 2], ux = P[3 * b] - ax, uy = P[3 * b + 1] - ay, uz = P[3 * b + 2] - az, vx = P[3 * c] - ax, vy = P[3 * c + 1] - ay, vz = P[3 * c + 2] - az;
      const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
      for (const i of [a, b, c]) { out[3 * i] += nx; out[3 * i + 1] += ny; out[3 * i + 2] += nz; }
    }
    for (let i = 0; i < out.length; i += 3) { const l = Math.hypot(out[i], out[i + 1], out[i + 2]) || 1; out[i] /= l; out[i + 1] /= l; out[i + 2] /= l; }
    return out;
  }

  // the cloth smoothed: small forms of what it was built on (a nipple, ribs) gone, its openings kept
  function relax(P, NB, held, times, k) {
    const n = P.length / 3, Q = new Float64Array(P.length);
    for (let t = 0; t < times; t++) {
      const s = t % 2 ? -k * .9 : k;   // (there and back: it does not shrink)
      for (let i = 0; i < n; i++) {
        const l = NB[i];
        if (held[i] || !l.length) { Q[3 * i] = P[3 * i]; Q[3 * i + 1] = P[3 * i + 1]; Q[3 * i + 2] = P[3 * i + 2]; continue; }
        let x = 0, y = 0, z = 0; for (const j of l) { x += P[3 * j]; y += P[3 * j + 1]; z += P[3 * j + 2]; }
        Q[3 * i] = P[3 * i] + s * (x / l.length - P[3 * i]); Q[3 * i + 1] = P[3 * i + 1] + s * (y / l.length - P[3 * i + 1]); Q[3 * i + 2] = P[3 * i + 2] + s * (z / l.length - P[3 * i + 2]);
      }
      P.set(Q);
    }
  }

  /** settle(o) -> {P (points where they rest), id (vertex -> point), n (normals), moved, steps}
   * o.V: positions of the garment's outer vertices [x, y, z, ...]; o.tris: [[a, b, c], ...] over them
   * o.nearest(x, y, z, out): the body's nearest place: out = [px, py, pz, nx, ny, nz (its way out), d (signed)]
   * o.unit: this body's metre; o.gap: how far off the body the cloth lies (unit metres)
   * o.full(a, b, dx, dy, dz): how many times longer than built the edge from vertex a to b, going d, is sewn (1.1)
   * o.held(i): 0 free .. 1 stays where it is (a neckline, a waistband); o.pull(i, P, Q): moves a point after each step (a belt)
   * o.seed(i): how far out along its normal a point starts (pleats to fall from), o.weight(i): its share of the gravity (1)
   * o.steps, o.smooth, o.bend, o.friction, o.gravity: [x, y, z]
   */
  function settle(o) {
    const n0 = o.V.length / 3, U = o.unit || 1, W = weld(o.V, n0, 2e-5 * U), P = W.pos, n = P.length / 3;
    const tris = []; for (const [a, b, c] of o.tris) { const x = W.id[a], y = W.id[b], z = W.id[c]; if (x !== y && y !== z && x !== z) tris.push([x, y, z]); }
    const E = links(tris), NB = Array.from({ length: n }, () => []), rim = new Uint8Array(n);
    for (const e of E) { NB[e[0]].push(e[1]); NB[e[1]].push(e[0]); if (e[3] < 0) rim[e[0]] = rim[e[1]] = 1; }
    const first = new Int32Array(n).fill(-1); for (let i = 0; i < n0; i++) if (first[W.id[i]] < 0) first[W.id[i]] = i;
    const held = new Float64Array(n); if (o.held) for (let i = 0; i < n; i++) held[i] = o.held(first[i]);
    const start = P.slice();
    relax(P, NB, rim, o.smooth ?? 24, .5);
    const N = new Float64Array(3 * n), hit = new Float64Array(7), gap = (o.gap ?? .004) * U;
    const place = new Float64Array(6 * n), has = new Uint8Array(n), reach = new Float64Array(n);
    const clock = typeof performance !== 'undefined' ? () => performance.now() : () => 0, ms = { all: clock(), look: 0 };
    const look = () => { const t0 = clock();   // the body's nearest place of each point (farther ones less often: they cannot get there meanwhile)
      for (let i = 0; i < n; i++) {
        if ((reach[i] -= 1) > 0) continue;
        if (!o.nearest(P[3 * i], P[3 * i + 1], P[3 * i + 2], hit)) { has[i] = 0; continue; }
        has[i] = 1; for (let k = 0; k < 6; k++) place[6 * i + k] = hit[k];
        reach[i] = Math.min(8, Math.floor(Math.max(0, hit[6] - gap) / (.008 * U)));
      }
      ms.look += clock() - t0;
    };
    const push = (mu, Q) => {
      for (let i = 0; i < n; i++) {
        if (!has[i]) continue;
        const a = 3 * i, b = 6 * i, nx = place[b + 3], ny = place[b + 4], nz = place[b + 5];
        const d = (P[a] - place[b]) * nx + (P[a + 1] - place[b + 1]) * ny + (P[a + 2] - place[b + 2]) * nz;
        if (d >= gap) continue;
        const m = Math.min(gap - d, .02 * U); P[a] += nx * m; P[a + 1] += ny * m; P[a + 2] += nz * m;
        if (!Q) continue;   // friction: what it slid along the body this step, taken back by the share the push allows
        let tx = P[a] - Q[a], ty = P[a + 1] - Q[a + 1], tz = P[a + 2] - Q[a + 2]; const dn = tx * nx + ty * ny + tz * nz; tx -= dn * nx; ty -= dn * ny; tz -= dn * nz;
        const l = Math.sqrt(tx * tx + ty * ty + tz * tz); if (l < 1e-12) continue;
        const k = Math.min(1, mu * m / l + .15 * mu); P[a] -= tx * k; P[a + 1] -= ty * k; P[a + 2] -= tz * k;
      }
    };
    look(); for (let k = 0; k < 3; k++) push(0, null);
    // the lengths it is sewn to, from its smooth shape; across a bend: the flat distance between the two far points
    const m = E.length, L = new Float64Array(m), A = new Int32Array(m), B = new Int32Array(m), bends = E.filter((e) => e[3] >= 0), nb = bends.length;
    const full = o.full || (() => 1);
    E.forEach((e, k) => {
      const a = 3 * e[0], b = 3 * e[1], dx = P[b] - P[a], dy = P[b + 1] - P[a + 1], dz = P[b + 2] - P[a + 2], l = Math.hypot(dx, dy, dz) || 1e-9;
      A[k] = e[0]; B[k] = e[1]; L[k] = l * full(first[e[0]], first[e[1]], dx / l, dy / l, dz / l);
    });
    const C = new Int32Array(nb), D = new Int32Array(nb), LB = new Float64Array(nb);
    const lenOf = new Map(); E.forEach((e, k) => lenOf.set(e[0] * 4194304 + e[1], L[k]));
    const le = (x, y) => lenOf.get(x < y ? x * 4194304 + y : y * 4194304 + x);
    bends.forEach((e, k) => {   // (two triangles laid flat about their edge, from their sewn sides)
      const [x, y, p, q] = e, c = le(x, y), a1 = le(x, p), b1 = le(y, p), a2 = le(x, q), b2 = le(y, q);
      const u1 = (a1 * a1 + c * c - b1 * b1) / (2 * c), h1 = Math.sqrt(Math.max(0, a1 * a1 - u1 * u1)), u2 = (a2 * a2 + c * c - b2 * b2) / (2 * c), h2 = Math.sqrt(Math.max(0, a2 * a2 - u2 * u2));
      C[k] = p; D[k] = q; LB[k] = Math.hypot(u1 - u2, h1 + h2);
    });
    const w = new Float64Array(n); for (let i = 0; i < n; i++) w[i] = held[i] >= .995 ? 0 : 1 - .98 * held[i];
    // tethers: no point farther from where it is held than the cloth between them is long (the way along its edges, as
    // sewn) - the few passes a step let a long skirt stretch by a hand's breadth under its own weight
    const tie = new Int32Array(n).fill(-1), far = new Float64Array(n).fill(Infinity);
    {
      const NE = Array.from({ length: n }, () => []); E.forEach((e, k) => { NE[e[0]].push(e[1], L[k]); NE[e[1]].push(e[0], L[k]); });
      const heap = []; const put = (d, i) => { let k = heap.length; heap.push([d, i]); while (k) { const q = (k - 1) >> 1; if (heap[q][0] <= heap[k][0]) break; [heap[q], heap[k]] = [heap[k], heap[q]]; k = q; } };
      const take = () => { const top = heap[0], l = heap.pop(); if (heap.length) { heap[0] = l; let k = 0; for (;;) { const a = 2 * k + 1, b = a + 1; let q = k; if (a < heap.length && heap[a][0] < heap[q][0]) q = a; if (b < heap.length && heap[b][0] < heap[q][0]) q = b; if (q === k) break; [heap[q], heap[k]] = [heap[k], heap[q]]; k = q; } } return top; };
      for (let i = 0; i < n; i++) if (!w[i]) { far[i] = 0; tie[i] = i; put(0, i); }
      while (heap.length) { const [d, i] = take(); if (d > far[i]) continue; const l = NE[i]; for (let k = 0; k < l.length; k += 2) { const j = l[k], x = d + l[k + 1]; if (x < far[j] - 1e-12) { far[j] = x; tie[j] = tie[i]; put(x, j); } } }
    }
    const slack = o.slack ?? 1;
    const steps = o.steps ?? 260, dt = (o.dt ?? 1 / 150), g = (o.gravity || [0, -9.8, 0]).map((x) => x * U * dt * dt), damp = o.damp ?? .985, kb = o.bend ?? .06, ks = o.press ?? .35, mu = o.friction ?? .5;
    const Q = P.slice(), base = P.slice();
    // (a little unevenness to start the folds from: cloth pressed exactly along itself does not know which way to go)
    normals(P, tris, N); let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - .5;
    const lump = new Float64Array(n); for (let i = 0; i < n; i++) lump[i] = rnd();
    for (let t = 0; t < 6; t++) { const s = lump.slice(); for (let i = 0; i < n; i++) if (NB[i].length) { let x = 0; for (const j of NB[i]) x += s[j]; lump[i] = .4 * s[i] + .6 * x / NB[i].length; } }
    for (let i = 0; i < n; i++) { const k = (o.seed ? o.seed(first[i]) : 0) + .006 * U * lump[i] * w[i]; for (let q = 0; q < 3; q++) { P[3 * i + q] += k * N[3 * i + q]; Q[3 * i + q] = P[3 * i + q]; } }
    const W1 = new Float64Array(n); for (let i = 0; i < n; i++) W1[i] = w[i] * (o.weight ? o.weight(first[i]) : 1);
    const V0 = new Float64Array(3 * n), stay = held.map((x, i) => (x > .5 || rim[i] ? 1 : 0));
    const cap = .012 * U;   // (no point farther than this a step: a push out of the body does not throw it)
    for (let s = 0; s < steps; s++) {
      if (s % 6 === 0) look();
      const ease = Math.min(1, s / (.15 * steps)), dm = s > .75 * steps ? damp * .97 : damp;
      for (let i = 0; i < n; i++) {
        if (!w[i]) continue;
        for (let q = 0; q < 3; q++) { const a = 3 * i + q, v = Math.max(-cap, Math.min(cap, (P[a] - Q[a]) * dm)) + g[q] * ease * W1[i]; Q[a] = P[a]; P[a] += v; }
      }
      for (let r = 0; r < (o.passes ?? 2); r++) {
        const back = r % 2;   // (up and down the list in turn: a pull goes both ways)
        for (let kk = 0; kk < m; kk++) {
          const k = back ? m - 1 - kk : kk, a = 3 * A[k], b = 3 * B[k], wa = w[A[k]], wb = w[B[k]], ww = wa + wb; if (!ww) continue;
          const dx = P[b] - P[a], dy = P[b + 1] - P[a + 1], dz = P[b + 2] - P[a + 2], l = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1e-9, c = (l - L[k]) / l * (l > L[k] ? 1 : ks) / ww;
          P[a] += dx * c * wa; P[a + 1] += dy * c * wa; P[a + 2] += dz * c * wa; P[b] -= dx * c * wb; P[b + 1] -= dy * c * wb; P[b + 2] -= dz * c * wb;
        }
        for (let k = 0; k < nb; k++) {
          const a = 3 * C[k], b = 3 * D[k], wa = w[C[k]], wb = w[D[k]], ww = wa + wb; if (!ww) continue;
          const dx = P[b] - P[a], dy = P[b + 1] - P[a + 1], dz = P[b + 2] - P[a + 2], l = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1e-9; if (l >= LB[k]) continue;
          const c = (l - LB[k]) / l * kb / ww;
          P[a] += dx * c * wa; P[a + 1] += dy * c * wa; P[a + 2] += dz * c * wa; P[b] -= dx * c * wb; P[b + 1] -= dy * c * wb; P[b + 2] -= dz * c * wb;
        }
      }
      for (let i = 0; i < n; i++) {   // (the tethers)
        const j = tie[i]; if (j < 0 || j === i) continue;
        const a = 3 * i, b = 3 * j, dx = P[a] - P[b], dy = P[a + 1] - P[b + 1], dz = P[a + 2] - P[b + 2], l = Math.sqrt(dx * dx + dy * dy + dz * dz), m2 = far[i] * slack; if (l <= m2) continue;
        const c = m2 / l; P[a] = P[b] + dx * c; P[a + 1] = P[b + 1] + dy * c; P[a + 2] = P[b + 2] + dz * c;
      }
      if (o.pull) for (let i = 0; i < n; i++) if (w[i]) o.pull(first[i], P, 3 * i, base);
      push(mu, Q);
      // (the grid's own ripples off as it falls: a fold two triangles wide is not one of cloth; its speed left as it was)
      if (s % 8 === 7) { for (let i = 0; i < 3 * n; i++) V0[i] = P[i] - Q[i]; relax(P, NB, stay, 2, o.iron ?? .3); for (let i = 0; i < 3 * n; i++) Q[i] = P[i] - V0[i]; }
    }
    // the last of the noise off, the cloth out of the body once more
    relax(P, NB, held.map((x, i) => (x >= 1 || rim[i] ? 1 : 0)), o.finish ?? 2, .45);
    // (o.exact: the body's nearest place itself, not read from a grid; and the middles of the triangles kept out of it too -
    // a belt's edge came through between three points that were all clear of it)
    const near = o.exact || o.nearest, c = new Float64Array(3);
    const last = o.last ?? 3; for (let k = 0; k < last; k++) {
      for (let i = 0; i < n; i++) { has[i] = near(P[3 * i], P[3 * i + 1], P[3 * i + 2], hit) ? 1 : 0; if (has[i]) for (let q = 0; q < 6; q++) place[6 * i + q] = hit[q]; }
      push(0, null);
      if (k < last - 1) for (const [x, y, z] of tris) {
        for (let q = 0; q < 3; q++) c[q] = (P[3 * x + q] + P[3 * y + q] + P[3 * z + q]) / 3;
        if (o.far && o.far(c)) continue;
        if (!near(c[0], c[1], c[2], hit) || hit[6] >= .6 * gap) continue;
        const d = Math.min(.02 * U, .8 * gap - hit[6]); for (const i of [x, y, z]) for (let q = 0; q < 3; q++) P[3 * i + q] += d * hit[3 + q];
      }
    }
    normals(P, tris, N);
    let moved = 0; for (let i = 0; i < n; i++) moved = Math.max(moved, Math.hypot(P[3 * i] - start[3 * i], P[3 * i + 1] - start[3 * i + 1], P[3 * i + 2] - start[3 * i + 2]));
    return { P, id: W.id, n: N, rim, moved: moved / U, points: n, edges: m, ms: { all: Math.round(clock() - ms.all), look: Math.round(ms.look) }, tris };
  }

  root.ClothSettle = { settle, weld, links, relax, normals };
})(typeof window !== 'undefined' ? window : globalThis);
