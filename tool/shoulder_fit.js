//#GPT: Rebuild the measuring surface from rest and worn masks only. Never feed preview pressure back into the next fit.
function measuredSkin(o, worn, press) {
  const rest = o.userData.restPos;
  if (!rest || !o.userData.pressed) return null;
  if (!worn.length) return rest;
  const xyz = rest.slice();
  for (let i = 0; i < rest.length; i += 3) {
    for (const mask of worn) {
      const d = press(mask, rest[i], rest[i + 1], rest[i + 2]);
      if (!d) continue;
      for (let j = 0; j < 3; j++) xyz[i + j] += d[j];
      break;
    }
  }
  return xyz;
}

//#GPT: Spread sharp clearance peaks across adjacent samples instead of cutting through the underlying surface.
function pauldronEnvelope(P) {
  const { inner, R } = P, n = inner.length, m = inner[0].length;
  let a = inner.map(row => Float64Array.from(row));
  let b = a.map(row => row.slice());
  const ceiling = P.ceil();
  for (let k = 0; k < 72; k++) {
    let delta = 0;
    for (let i = 0; i < n; i++) {
      const row = a[i], prev = a[Math.max(0, i - 1)], next = a[Math.min(n - 1, i + 1)];
      for (let j = 0; j < m; j++) {
        const arc = (row[(j + m - 1) % m] + row[(j + 1) % m]) * .5;
        const along = (prev[j] + next[j]) * .5;
        const r = Math.max(row[j], arc - .002 * R, along - .0008 * R);
        b[i][j] = ceiling && Number.isFinite(ceiling[i][j]) ? row[j] : r;
        delta = Math.max(delta, b[i][j] - row[j]);
      }
    }
    [a, b] = [b, a];
    if (delta < R * 1e-5) break;
  }
  // A hard maximum still leaves creases on the outward side of a peak.
  // Smooth the arc, then spread the clearance deficit over a wider neighbourhood.
  const smooth = a.map(row => row.slice());
  for (let i = 0; i < n; i++) {
    for (let k = 0; k < 8; k++) {
      const row = smooth[i].slice();
      for (let j = 0; j < m; j++)
        smooth[i][j] = (row[(j + m - 1) % m] + 2 * row[j] + row[(j + 1) % m]) * .25;
    }
  }
  const pad = a.map(() => new Float64Array(m));
  for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) {
    const gap = inner[i][j] - smooth[i][j];
    if (gap <= 0) continue;
    for (let h = Math.max(0, i - 6); h <= Math.min(n - 1, i + 6); h++) {
      const weight = gap * (.5 + .5 * Math.cos((h - i) * Math.PI / 7));
      for (let k = -5; k <= 5; k++) {
        const col = (j + k + m) % m;
        pad[h][col] = Math.max(pad[h][col], weight * (.5 + .5 * Math.cos(k * Math.PI / 6)));
      }
    }
  }
  return smooth.map((row, i) => row.map((r, j) =>
    ceiling && Number.isFinite(ceiling[i][j]) ? inner[i][j] : Math.max(inner[i][j], r + pad[i][j])));
}

//#GPT: Round the exposed corners of each open plate, leaving closed rings and the middle of the arc intact.
function shoulderAngle(angle, arc, fraction, width) {
  if (arc[2]) return angle;
  const u = Math.max(0, 1 - 4 * Math.min(fraction, 1 - fraction));
  const trim = Math.min(.09, width * .2, (arc[1] - arc[0]) * .04) * (1 - Math.sqrt(Math.max(0, 1 - u * u)));
  const d = Math.min(angle - arc[0], arc[1] - angle);
  return angle + (angle < (arc[0] + arc[1]) / 2 ? 1 : -1) * trim * Math.max(0, 1 - d / .32) ** 2;
}

//#GPT: Crown the first lame along the arm, then ease into the shorter overlapping plates.
function shoulderCrown(t, start, end, count, cap, radius) {
  const w = Math.max(1, cap || 1);
  const x = (t - start) / Math.max(1e-8, end - start) * (w + Math.max(1, Math.round(count)) - 1) / w;
  if (x <= 0 || x >= 1) return 0;
  return radius * .15 * 16 * x * x * (1 - x) * (1 - x);
}

//#GPT: Only a fitted guard on this arm should influence the last plate.
function upperArmSupport(worn, arm, outer, sh) {
  if (!arm) return 0;
  const { limb } = sh, p = limb.a.clone();
  let support = 0;
  for (const w of worn) {
    if (!w.on || w.piece !== 'rerebrace' || outer(w)) continue;
    for (const mesh of w.meshes) {
      const index = mesh.skeleton.bones.indexOf(arm);
      if (index < 0) continue;
      const { position, skinIndex, skinWeight } = mesh.geometry.attributes;
      for (let i = 0; i < skinIndex.count; i++) {
        let attached = false;
        for (let k = 0; k < 4; k++)
          if (skinIndex.getComponent(i, k) === index && skinWeight.getComponent(i, k) > .5) attached = true;
        if (!attached) continue;
        p.fromBufferAttribute(position, i).applyMatrix4(mesh.matrixWorld).sub(limb.a);
        const length = p.dot(limb.u), t = length / limb.len;
        if (t < sh.ta || t > sh.tb) continue;
        p.addScaledVector(limb.u, -length);
        const a = limb.angOf(p);
        if (!inArcs(sh.arcs, a)) continue;
        support = 1;
        if (p.length() >= sh.r(t, a)) return 2;
      }
    }
  }
  return support;
}

//#GPT: Bias the dome towards the clavicle and the last plate towards the arm.
// Limit the change between neighbours on short stacks. Keep both slider endpoints exact.
function shoulderPlateShare(share, band, count, support) {
  const x = Math.max(0, Math.min(1, share));
  if (count <= 1 || x === 0 || x === 1) return x;
  const span = Math.min(3, count - 1);
  const u = band / (count - 1);
  // A guard touching the shell carries the stack as a unit, with less sliding.
  const neutral = support === 2 ? .8 + .05 * span * u
    : .5 - .1 * span + (support ? .25 : .2) * span * u;
  return x <= .7 ? neutral * (x / .7) : neutral + (1 - neutral) * ((x - .7) / .3);
}

//#GPT: Raise the inner profile only where the existing cuirass or mail reaches
// the plate. Subtract the step already provided by the stack and limit lift
// so a remote collar or the far side of the torso cannot inflate the dome.
function shoulderLayerFloor(P, arcs, count, cap, step, under) {
  if (!VERT_KIND.some(([, kind]) => kind === 'cuirass' || kind === 'hauberk')) return;
  const n = Math.max(1, Math.round(count)), width = Math.max(1, cap || 1);
  const ceiling = P.ceil(), R = P.R;
  for (let i = 0; i < P.ts.length; i++) {
    const t = P.ts[i], origin = P.limb.axis(t);
    const x = i / (P.ts.length - 1) * (width + n - 1) - width;
    const steps = Math.max(0, n - 1 - Math.max(0, Math.floor(x + .18) + 1));
    const offset = under + steps * step * R + shoulderCrown(t, P.t0, P.t1, n, cap, R);
    for (let j = 0; j < P.NA; j++) {
      const a = j * TAU / P.NA;
      if (!inArcs(arcs, a) || (ceiling && Number.isFinite(ceiling[i][j]))) continue;
      const r = P.inner[i][j], base = r + offset;
      for (const h of castAll(origin, P.limb.out(a), base + .32 * R)) {
        const kind = kindOfHit(h);
        if (kind !== 'cuirass' && kind !== 'hauberk') continue;
        const lift = Math.min(.22 * R, h.distance - base + .05 * R);
        P.inner[i][j] = Math.max(P.inner[i][j], r + lift);
      }
    }
  }
}

//#GPT: The hidden tongue shares the motion of the covering plate. Release
// that constraint gradually, leaving the exposed rim rigid with its rivets.
function shoulderLapShare(previous, current, row) {
  const x = Math.min(1, Math.max(0, row / .52));
  return previous + (current - previous) * x * x * (3 - 2 * x);
}

//#GPT: A lowered bind arm turns the open ends inward through the torso.
// Limit only open plates over a torso layer. Keep the requested full tube.
function shoulderSpan(sector, down, layered, mail) {
  if (!layered || sector >= 359) return sector;
  const x = Math.max(0, Math.min(1, (down - .45) / .4));
  const overhang = Math.max(0, sector - 180);
  const open = sector - overhang * (mail ? 1 : 2 / 3);
  return Math.min(open, 359 - 191 * x * x * (3 - 2 * x));
}

//#GPT: Reserve the inside of the clavicle for the breastplate collar.
// Fade this limit out when the bind axis runs down rather than across the torso.
function shoulderStart(request, end, down, reach) {
  const horizontal = Math.min(1, Math.max(0, (.8 - down) / .35));
  const limit = -Math.min(.38, Math.max(.22, reach * .55));
  const target = Math.min(limit, end - .15);
  return request + horizontal * Math.max(0, target - request);
}
