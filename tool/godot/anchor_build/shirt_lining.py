"""Limit compression at the rear armholes to the space under the fitted shell."""

import numpy as np
from evolution_sleeve import adjust, smooth
from scipy.spatial import cKDTree


# //#GPT: Cast along the actual plated shader displacement. The first leather surface
# seen from inside the torso is the lining, even on a double-sided shell.
def lining_limit(p, direction, shell):
    if not len(shell):
        return np.zeros(len(p))
    centre = shell.mean(axis=1)
    radius = np.linalg.norm(shell - centre[:, None], axis=2).max()
    tree = cKDTree(centre)
    extent = np.linalg.norm(direction, axis=1)
    near = tree.query_ball_point(p + direction * 0.19, radius + 0.24 * extent)
    limit = np.zeros(len(p))
    counts = np.fromiter(map(len, near), dtype=int)
    if not counts.any():
        return limit
    i = np.repeat(np.arange(len(p)), counts)
    a, b, c = shell[np.concatenate(near).astype(int)].transpose(1, 0, 2)
    u, v = b - a, c - a
    normal = np.cross(u, v)

    def dot(x, y):
        return np.einsum("ij,ij->i", x, y)

    denom = dot(normal, direction[i])
    valid = abs(denom) > 1e-13
    denom[~valid] = 1
    t = dot(normal, a - p[i]) / denom
    w = np.cross(direction[i], p[i] - a)
    s = dot(w, v) / denom
    h = -dot(w, u) / denom
    valid &= (s >= 0) & (h >= 0) & (s + h <= 1) & (t >= -0.05) & (t <= 0.43)
    np.maximum.at(limit, i[valid], t[valid] + 0.003 / extent[i[valid]])
    return limit


# //#GPT: Only the compression channel changes. The unequipped shirt, UVs,
# arm motion and the joint order stay identical to the source.
def seat_lining(shirt, plate, faces, rest):
    free = shirt.copy()
    adjust("shirt", free, rest)
    for k, joints in enumerate(rest):
        p = free[:, k, 0, :3]
        x, y, z = p.T
        sx, sy, sz = joints[13]
        ax = abs(x)
        dy = y - sy
        weight = (
            smooth(0.20 * sx, 0.55 * sx, ax)
            * smooth(sx + 0.009, sx - 0.018, ax)
            * smooth(-0.122, -0.064, dy)
            * smooth(0.031, -0.003, dy)
            * smooth(sz - 0.016, sz - 0.049, z)
        )
        original = -1 - shirt[:, k, 1, 3]
        ids = np.flatnonzero((weight > 0) & (original > 0) & (shirt[:, k, 0, 3] == -2))
        if len(ids) < 2:
            continue
        points = p[ids].astype(float)
        origin = (1.43 + (0, 0.03, 0.07, 0, 0.03)[k]) / 1.885302
        direction = np.zeros_like(points)
        direction[:, 2] = -0.02652 - points[:, 2]
        direction[:, 1] = 0.34 * (origin - points[:, 1])
        triangles = plate[:, k, 0, :3][faces]
        shell = triangles[triangles[:, :, 2].min(axis=1) < sz]
        if not len(shell):
            continue
        needed = lining_limit(points, direction, shell.astype(float))
        # Smooth across UV seams and fade into the uncovered cap.
        distance, neighbours = cKDTree(points).query(points, k=min(32, len(ids)))
        w = np.exp(-0.5 * (distance / 0.006) ** 2)
        filtered = (w * needed[neighbours]).sum(axis=1) / w.sum(axis=1)
        # Keep a motion allowance under the leather, fading across the open cut.
        covered = (w * (needed[neighbours] > 0)).sum(axis=1) / w.sum(axis=1)
        # The rear deltoid travels farther than the patch beside the spine.
        swing = smooth(-0.066, -0.035, ax[ids] - sx) * smooth(0.014, -0.018, dy[ids])
        reserve = (
            0.0015 + (0.002 + 0.0045 * swing) * smooth(0, 0.96, covered)
        ) / np.maximum(np.linalg.norm(direction, axis=1), 1e-8)
        target = np.minimum(
            original[ids], np.maximum(filtered, needed * 0.80) + reserve
        )
        shirt[ids, k, 1, 3] += (original[ids] - target) * weight[ids]
