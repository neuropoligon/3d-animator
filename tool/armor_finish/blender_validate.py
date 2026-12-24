"""Validate nonadjacent intersections on the final atlas, correcting only a local fold."""

import numpy as np
from mathutils.bvhtree import BVHTree


# //#GPT: accept a local repair only after another full intersection check.
def overlaps(v, f):
    tree = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
    return [(i, j) for i, j in tree.overlap(tree) if i < j and not set(f[i]) & set(f[j])]


with np.load("piece_atlas.npz") as data:
    v, f, uv, labels = [data[k] for k in ("v", "f", "uv", "labels")]
# //#GPT: compare faces only within each local coordinate system.
with np.load("input_mesh.npz") as inputs:
    count = int(inputs["count"])
original = v.copy()
local = v.copy()
if count > 1:
    local[f, 0] += labels[:, None] * (np.ptp(v[:, 0]) + 1) * 3
v = local.copy()
pairs = overlaps(v, f)
print("Intersections", len(pairs), flush=True)
if pairs:
    chosen = np.unique(f[np.asarray(pairs)])
    if len(chosen) > len(v) * 0.03:
        raise ValueError("Too many intersections")
    neighbors = {i: set() for i in chosen}
    for face in f:
        for i in face:
            if i in neighbors:
                neighbors[i].update(face)
    for rate in [0.68, 0.85, 0.95]:
        q = v.copy()
        for i, adj in neighbors.items():
            q[i] += rate * (v[list(adj - {i})].mean(0) - v[i])
        if not overlaps(q, f):
            np.savez("piece_atlas.npz", v=original + (q - local), f=f, uv=uv, labels=labels)
            break
    else:
        # //#GPT: retract only colliding corners, with a bounded displacement and a fresh BVH each step.
        a, b, c = v[f].transpose(1, 0, 2)
        normal = np.zeros_like(v)
        np.add.at(normal, f.ravel(), np.repeat(np.cross(b - a, c - a), 3, axis=0))
        normal /= np.linalg.norm(normal, axis=1, keepdims=True).clip(1e-10)
        q = v.copy()
        step = min(0.1, np.ptp(original, axis=0).max() * 0.0004)
        for _ in range(10):
            ix = np.unique(f[np.asarray(pairs)])
            q[ix] -= step * normal[ix]
            pairs = overlaps(q, f)
            if not pairs:
                np.savez("piece_atlas.npz", v=original + (q - local), f=f, uv=uv, labels=labels)
                break
        else:
            raise ValueError("Surface intersections remain")
