"""Trace sharp edge chains without a texture or predetermined object axes."""

import numpy as np
from shape import unit, normals, safe, reflect, distance
from collections import defaultdict


# //#GPT: join strong dihedral edges by direction, never through an ambiguous fork.
def chains(v, f):
    n = unit(normals(v, f))
    edges = np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    keys = edges[:, 0].astype("int64") * len(v) + edges[:, 1]
    idx = np.argsort(keys)
    pair = np.flatnonzero(np.diff(keys[idx]) == 0)
    left, right = idx[pair], idx[pair + 1]
    strength = np.sum(n[left % len(f)] * n[right % len(f)], axis=1)
    e = edges[left[(strength < 0.89) & (strength > -0.8)]]
    adj = defaultdict(list)
    for a, b in e:
        adj[a].append(b)
        adj[b].append(a)
    links = {}
    for b, nb in adj.items():
        if len(nb) < 2:
            continue
        t = unit(v[nb] - v[b])
        dots = t @ t.T
        for i, a in enumerate(nb):
            j = np.argmin(dots[i])
            if (
                dots[i, j] < -0.83
                and np.argmin(dots[j]) == i
                and np.sum(dots[i] < -0.8) == 1
                and np.sum(dots[j] < -0.8) == 1
            ):
                links[a, b] = nb[j]
    seen = set()
    for a, b in e:
        if (a, b) in seen:
            continue
        seq = [a, b]
        seen.update([(a, b), (b, a)])
        for _ in range(2):
            while (seq[-2], seq[-1]) in links:
                k = links[seq[-2], seq[-1]]
                if (seq[-1], k) in seen:
                    break
                seen.update([(seq[-1], k), (k, seq[-1])])
                seq.append(k)
            seq.reverse()
        if len(seq) >= 6:
            yield np.array(seq)


# //#GPT: require low residual and monotone progression before fitting a line or an arc.
def fit_chain(p, step):
    size = np.linalg.norm(np.diff(p, axis=0), axis=1).sum()
    if size < step * 4:
        return
    c = p.mean(0)
    R = np.linalg.svd(p - c, full_matrices=False)[2].T
    t = (p - c) @ R
    line = t[:, 0, None] * R[:, 0] + c
    dev = np.linalg.norm(p - line, axis=1)
    if np.all(np.diff(t[:, 0]) * t[-1, 0] > 0) and dev.max() < min(0.052 * size, 0.52 * step):
        return "line", line
    if len(p) < 8:
        return
    xy = t[:, :2]
    a, b, _ = np.linalg.lstsq(np.c_[xy * 2, np.ones(len(p))], (xy**2).sum(1), rcond=None)[0]
    radial = xy - [a, b]
    radius = np.linalg.norm(radial, axis=1).mean()
    phi = np.unwrap(np.arctan2(radial[:, 1], radial[:, 0]))
    if radius < step * 2 or np.ptp(phi) < 0.45 or np.any(np.diff(phi) * (phi[-1] - phi[0]) < 0):
        return
    arc = (unit(radial) * radius + [a, b]) @ R[:, :2].T + c
    if np.max(np.linalg.norm(p - arc, axis=1)) < min(size * 0.04, step * 0.45):
        return "arc", arc


def polish(original, v, f, step, regions, axis):
    protected = np.zeros(len(v), bool)
    for (c, R, l, w), _ in regions:
        x, y, z = ((v - c) @ R).T
        protected |= (abs(x) < l * 0.78) & (abs(y) < w * 1.55) & (abs(z) < w * 0.65)
    q = v.copy()
    report = {"line": 0, "arc": 0}
    samples = []
    for ids in chains(v, f):
        fit = fit_chain(v[ids], step)
        if not fit:
            continue
        kind, goal = fit
        valid = ~protected[ids]
        valid[[0, -1]] = False
        if valid.sum() < 3:
            continue
        pts = ids[valid]
        dest = goal[valid]
        q[pts] += 0.62 * (dest - v[pts])
        protected[pts] = True
        report[kind] += 1
        samples.append((pts, dest))
    q = safe(original, q, f, step)
    # //#GPT: recheck the full item when independent edge fits increase asymmetry.
    if samples and axis is not None:
        baseline = np.median(distance(v, f, axis))
        if np.median(distance(q, f, axis)) > baseline:
            delta = reflect(q, f, axis, q)
            keep = ~protected.copy()
            for ids, _ in samples:
                keep[ids] = True
            correction = delta * np.exp(-((np.linalg.norm(delta, axis=1) / step) ** 2))[:, None]
            correction[~keep] = 0
            for rate in (0.04, 0.09, 0.16):
                candidate = safe(original, q + rate * correction, f, step)
                if np.median(distance(candidate, f, axis)) <= baseline:
                    q = candidate
                    report["balance"] = rate
                    break
            else:
                return v, dict(line=0, arc=0, skipped="symmetry")
    if samples:
        report["residual_mm"] = [
            float(
                np.mean(np.concatenate([np.linalg.norm(mesh[ids] - dest, axis=1) for ids, dest in samples]))
            )
            for mesh in (v, q)
        ]
    return q, report
