import numpy as np
from scipy.spatial import cKDTree
from shape import unit, normals


# //#GPT: detect unilateral metal fittings before discarding half a leather object.
def inspect_material(a):
    _, v, f, uv = a.parts[0]
    h, w = a.maps[0].shape[:2]
    x, y = np.clip(uv[f].mean(1) * [w, h], 0, [w - 1, h - 1]).astype(int).T
    rough, metal = a.maps[1][y, x, 1:].astype(float).T
    t = v[f].mean(1)
    q = t.copy()
    q[:, 0] = t[:, 0].max() + t[:, 0].min() - t[:, 0]
    ix = cKDTree(t).query(q, k=3)[1]
    other = np.median(metal[ix], 1)
    sparse = metal > 175
    contrast = np.mean(other[sparse] < 90) if sparse.sum() > 10 else 0
    hardware = bool(np.mean(metal < 85) > 0.4 and contrast > 0.17)
    gloss = float(np.clip((95 - np.median(rough)) / 70, 0, 1))
    return hardware, gloss


# //#GPT: reduce displacement around tile breaks, embossed motifs and fasteners.
def protect(v, f, q, gloss, hardware):
    n = unit(normals(v, f))
    sums = np.zeros_like(v)
    np.add.at(sums, f.ravel(), np.repeat(n, 3, axis=0))
    bend = np.zeros(len(v))
    e = unit(sums)
    np.maximum.at(bend, f.ravel(), 1 - (e[f] * n[:, None]).sum(2).ravel())
    guard = np.clip((bend - 0.015) / 0.14, 0, 1)
    keep = 0.82 - 0.60 * guard
    strength = keep + gloss * (1 - keep)
    if hardware:
        strength = np.minimum(strength, 0.28)
    return v + (q - v) * strength[:, None]
