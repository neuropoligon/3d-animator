"""Close the open inner and outer surfaces of leather armholes in the game copy."""

import numpy as np


def norm(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-10)


def pair_loops(p, loops):
    # Match the two sides by their cyclic order rather than individual nearest neighbours.
    for sign in (-1, 1):
        rings = [ids for ids in loops if (sign * p[ids, 0] > 0).all()]
        if len(rings) != 2 or len(rings[0]) != len(rings[1]):
            continue
        a, b = sorted(rings, key=lambda ids: sign * p[ids, 0].mean(), reverse=True)
        choices = [np.roll(seq, i) for seq in (b, b[::-1]) for i in range(len(b))]
        inside = min(choices, key=lambda ind: np.sum((p[a] - p[ind]) ** 2))
        if np.max(np.linalg.norm(p[a] - p[inside], axis=1)) < 0.022:
            yield a, inside


# //#GPT: Attach a rounded leather return to both open rims, with shared skin weights at the join.
def rolled(q, outer, inner):
    a, b = q[outer], q[inner]
    n = len(outer)
    outside, inside = a[:, :, 0, :3], b[:, :, 0, :3]
    centre = (outside + inside) * 0.5
    width = outside - inside
    tangent = norm(np.roll(centre, -1, axis=0) - np.roll(centre, 1, axis=0))
    inward = norm(np.cross(tangent, width))
    if np.sum((centre - centre.mean(axis=0)) * inward) > 0:
        inward *= -1
    # Return from outer wall around the cut to the lining. Endpoints share exact positions.
    profile = [
        (0.0, 0.0, 0.0),
        (0.0, -0.006, 0.0015),
        (0.0, -0.002, 0.002),
        (0.15, 0.002, 0.001),
        (0.5, 0.003, 0.0),
        (0.85, 0.002, -0.001),
        (1.0, 0.0, 0.0),
    ]
    ring = []
    for f, depth, rise in profile:
        v = (a if f < 0.5 else b).copy()
        v[:, :, 0, :3] = outside - width * f + inward * depth + norm(width) * rise
        ring.append(v)
    v = np.stack(ring).reshape(-1, 5, 4, 4)
    t = []
    for i in range(n):
        for j in range(len(profile) - 1):
            u = i + j * n
            w = (i + 1) % n + j * n
            t.extend([[u, w, u + n], [u + n, w, w + n]])
    t = np.array(t, dtype="<i4")
    x, y, z = v[t, 0, 0, :3].transpose(1, 0, 2)
    stride = 2 * (len(profile) - 1)
    if (np.cross(z - x, y - x)[2::stride] * norm(width)[:, 0]).sum() < 0:
        t = t[:, ::-1]
    x, y, z = v[t, :, 0, :3].transpose(1, 0, 2, 3)
    faces = np.cross(z - x, y - x)
    normals = np.zeros_like(v[:, :, 1, :3])
    for col in t.T:
        np.add.at(normals, col, faces)
    v[:, :, 1, :3] = norm(normals)
    return v, t


def close_edges(q, topology):
    idx, _, _, loops = topology
    pairs = list(pair_loops(q[:, 0, 0, :3], [idx[loop] for loop in loops]))
    if len(pairs) != 2:
        return None
    (a, t), (b, u) = [rolled(q, i, j) for i, j in pairs]
    return np.concatenate([a, b]), np.vstack([t, u + len(a)])
