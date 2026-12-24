"""Shape filtering in glTF coordinates, distances in mm."""

import numpy as np
from scipy.spatial import cKDTree
from scipy.optimize import minimize_scalar
from trimesh.triangles import closest_point
from scipy.sparse import csr_matrix

CENTER = {"cuirass", "helmet", "belt", "skirt", "groin_guard"}


def unit(x):
    return x / np.linalg.norm(x, axis=1, keepdims=True).clip(1e-12)


def normals(v, f):
    a, b, c = v[f].transpose(1, 0, 2)
    return np.cross(b - a, c - a)


# //#GPT: measure reflection against triangle surfaces, not just vertices.
def reflect(v, f, axis, points):
    tri = v[f]
    p = points.copy()
    p[:, 0] = 2 * axis - p[:, 0]
    ix = cKDTree(tri.mean(1)).query(p, k=8)[1]
    q = closest_point(tri[ix.ravel()], np.repeat(p, 8, axis=0)).reshape(-1, 8, 3)
    best = q[np.arange(len(p)), np.argmin(np.linalg.norm(q - p[:, None], axis=2), axis=1)]
    best[:, 0] = 2 * axis - best[:, 0]
    return best - points


def distance(v, f, axis):
    p = v[f[:: max(1, len(f) // 3500)]].mean(1)
    return np.linalg.norm(reflect(v, f, axis, p), axis=1)


def symmetry(v, f):
    step = np.ptp(v[:, 0]) * 0.045
    mid = (v[:, 0].max() + v[:, 0].min()) * 0.5
    p = v[f[:: max(1, len(f) // 1800)]].mean(1)
    tree = cKDTree(v)

    def score(x):
        q = p.copy()
        q[:, 0] = 2 * x - q[:, 0]
        return np.mean(np.minimum(tree.query(q)[0], step * 0.5) ** 2)

    init = min(np.linspace(mid - step, mid + step, 31), key=score)
    return minimize_scalar(
        lambda x: np.mean(distance(v, f, x).clip(max=step * 0.25) ** 2),
        bounds=(init - step * 0.25, init + step * 0.25),
        method="bounded",
        options={"xatol": 0.02},
    ).x


# //#GPT: weld UV splits for computation only, limit changes at creases.
def smooth(v, f, axis, step):
    edge = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    i, j = np.vstack([edge, edge[:, ::-1]]).T
    if axis is not None:
        delta = reflect(v, f, axis, v)
        v = v + 0.32 * delta * np.exp(-((np.linalg.norm(delta, axis=1) / step) ** 2))[:, None]
    for _ in range(4):
        n = np.zeros_like(v)
        np.add.at(n, f.ravel(), np.repeat(normals(v, f), 3, axis=0))
        n = unit(n)
        d = v[j] - v[i]
        w = np.exp(-5 * (1 - (n[i] * n[j]).sum(1)).clip(0) - 0.3 * (np.linalg.norm(d, axis=1) / step) ** 2)
        A = csr_matrix((w, (i, j)), shape=(len(v), len(v)))
        diff = A @ v / np.asarray(A.sum(1)).clip(1e-12) - v
        v = v + 0.32 * n * (diff * n).sum(1)[:, None]
    return v


# //#GPT: reject local flips and collapses without changing topology.
def safe(v, q, f, step):
    delta = q - v
    delta *= np.minimum(1, 0.6 * step / np.linalg.norm(delta, axis=1).clip(1e-10))[:, None]
    initial = normals(v, f)
    for _ in range(20):
        current = normals(v + delta, f)
        bad = (initial * current).sum(1) < 0.25 * (initial * initial).sum(1)
        if not bad.any():
            return v + delta
        delta[np.unique(f[bad])] *= 0.5
    raise ValueError("Unsafe deformation")


def commit(a, part, q, ids, f):
    att, v, _, _ = part
    n = np.zeros_like(q)
    np.add.at(n, f.ravel(), np.repeat(normals(q, f), 3, axis=0))
    a.arr(att["NORMAL"])[:] = unit(n)[ids]
    v[:] = q[ids] / 1000
    acc = a.g["accessors"][att["POSITION"]]
    acc.update(min=v.min(0).tolist(), max=v.max(0).tolist())
