import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import factorized


# //#GPT: locally rigid parameterization to reduce compression on curved plates.
def relax(m, sel, uv, iterations=20):
    ids, f = np.unique(m.faces[sel], return_inverse=True)
    f = f.reshape(-1, 3)
    v = m.vertices[ids]
    x, y, z = v[f].transpose(1, 0, 2)
    e = np.linalg.norm(y - x, axis=1)
    proj = ((z - x) * (y - x)).sum(1) / e
    alt = m.area_faces[sel] * 2 / e
    ref = np.zeros_like(uv)
    ref[:, 1, 0] = e
    ref[:, 2] = np.stack([proj, alt], 1)
    ref = np.roll(ref, -1, axis=1) - ref
    length = np.linalg.norm(ref, axis=2)
    weight = (m.area_faces[sel][:, None] / length**2).clip(0.05, 5)
    i = f.ravel()
    j = np.roll(f, -1, axis=1).ravel()
    k = np.arange(len(i))
    G = csr_matrix(
        (np.r_[-np.ones(len(i)), np.ones(len(i))], (np.r_[k, k], np.r_[i, j])), shape=(len(i), len(ids))
    )
    B = G.T.multiply(weight.ravel()).tocsr()
    solve = factorized((B @ G + csr_matrix(([1.0], ([0], [0])), shape=(len(ids), len(ids)))).tocsc())
    for _ in range(iterations):
        d = np.roll(uv, -1, axis=1) - uv
        dot = ((ref * d).sum(2) * weight).sum(1)
        cross = (np.cross(ref, d) * weight).sum(1)
        size = np.hypot(dot, cross).clip(1e-14)
        target = ref * (dot / size)[:, None, None] + ref[:, :, ::-1] * [-1, 1] * (cross / size)[:, None, None]
        xy = solve(B @ target.reshape(-1, 2))
        uv = xy[f]
    return uv
