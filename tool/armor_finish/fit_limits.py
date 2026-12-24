"""Limit strain independently of UV topology, including very slender triangles."""

import numpy as np


# //#GPT: bound displacement derivatives along edges and across narrow altitudes.
def limit(v, faces, delta, mirror, height):
    pts, idx, inv = np.unique(v.astype(float), axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    f = inv[faces]
    d = delta[idx].astype(float)
    if not np.any(d):
        return delta
    pair = inv[mirror[idx]] if mirror is not None else None
    length = np.linalg.norm(pts[f] - pts[np.roll(f, -1, axis=1)], axis=2)
    order = np.argmax(length, axis=1)
    f = np.take_along_axis(f, (order[:, None] + np.arange(3)) % 3, axis=1)
    a, b, c = pts[f].transpose(1, 0, 2)
    base = b - a
    t = ((c - a) * base).sum(1) / (base**2).sum(1).clip(1e-18)
    altitude = c - a - base * t[:, None]
    constraints = [
        (np.tile([-1.0, 1.0, 0.0], (len(f), 1)), np.linalg.norm(base, axis=1)),
        (np.stack([t - 1, -t, np.ones_like(t)], axis=1), np.linalg.norm(altitude, axis=1)),
    ]
    for _ in range(32):
        dirty = False
        for coef, width in constraints:
            disp = np.einsum("ijk,ij->ik", d[f], coef)
            size = np.linalg.norm(disp, axis=1)
            bad = np.flatnonzero(size > 0.19 * width + 1e-9)
            if not len(bad):
                continue
            dirty = True
            # Re-evaluate each active constraint after projecting its neighbours.
            for j in bad:
                w = coef[j]
                q = w @ d[f[j]]
                ratio = 0.16 * width[j] / max(1e-15, np.linalg.norm(q))
                if ratio < 1:
                    d[f[j]] -= np.outer(w, q) * ((1 - ratio) / (w @ w))
        if pair is not None:
            d = (d + d[pair] * [-1, 1, 1]) * 0.5
        if not dirty:
            break
    d *= min(1.0, 0.006 * height / np.linalg.norm(d, axis=1).max().clip(1e-12))
    return d[inv].astype("f")
