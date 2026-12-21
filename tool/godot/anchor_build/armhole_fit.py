"""Smooth the copied cuirass opening and keep the shirt's lower panel behind its sleeve."""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.sparse import coo_matrix, diags


# //#GPT: Weld only for adjacency. Preserve material seams and render vertex IDs.
def boundary(p, t):
    _, idx, rev = np.unique(p, axis=0, return_index=True, return_inverse=True)
    rev = rev.reshape(-1)
    f = rev[t]
    edges = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    edges, n = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    graph = coo_matrix(
        (np.ones(len(edges)), edges.T), shape=(len(idx), len(idx))
    ).tocsr()
    graph = graph + graph.T
    avg = diags(1 / np.maximum(graph.sum(axis=1).A1, 1)) @ graph
    links = {}
    for a, b in edges[n == 1]:
        links.setdefault(a, []).append(b)
        links.setdefault(b, []).append(a)
    loops = []
    while links:
        start = next(iter(links))
        i = start
        ring = []
        while i in links:
            ring.append(i)
            options = links.pop(i)
            if len(options) != 2:
                break
            i = options[0] if options[0] in links else options[1]
        if len(ring) > 8 and start in options:
            loops.append(np.array(ring))
    return idx, rev, avg, loops


# //#GPT: Filter along arc length. A long edge gets no extra weight from duplicate UVs.
def round_rim(v):
    arcs = np.r_[0, np.cumsum(np.linalg.norm(np.roll(v, -1, axis=0) - v, axis=1))]
    a = arcs[:-1] / arcs[-1]
    u = np.arange(128) / 128
    uniform = np.array([np.interp(u, a, col, period=1) for col in v.T])
    curve = gaussian_filter1d(uniform, 6.6, axis=1, mode="wrap")
    # Redistribute only the uneven intervals along this same rim.
    arc = gaussian_filter1d(
        a - np.arange(len(v)) / len(v), 1.25, mode="wrap"
    ) + np.arange(len(v)) / len(v)
    return np.stack([np.interp(arc, u, col, period=1) for col in curve], axis=1) - v


def refine(q, topology, slot):
    idx, rev, avg, loops = topology
    p = q[:, 0, :3]
    v = p[idx]
    delta = np.zeros_like(v)
    fixed = np.zeros(len(v), bool)
    for loop in loops:
        ring = v[loop]
        if slot == "plate" and abs(ring[:, 0].mean()) > 0.055:
            delta[loop] = round_rim(ring)
        elif slot == "shirt" and ring[:, 1].mean() < np.median(
            [v[x, 1].mean() for x in loops]
        ):
            side = abs(ring[:, 0]) / max(abs(ring[:, 0]))
            delta[loop, 1] = 0.031 * side**5
            delta[loop, 0] = -0.009 * np.sign(ring[:, 0]) * side**4
        else:
            continue
        fixed[loop] = True
    if not fixed.any():
        return
    if slot == "shirt":
        for _ in range(18):
            new = avg @ delta
            delta[~fixed] = new[~fixed] * 0.96
    if slot == "plate":
        # Spread the edge movement over both faces of the leather so the thin wall stays intact.
        from scipy.spatial import cKDTree

        target = delta[fixed].copy()
        dist, near = cKDTree(v[fixed]).query(v, k=min(12, fixed.sum()))
        coefficients = np.exp(-0.5 * (dist / 0.013) ** 2)
        delta = np.einsum("nk,nkj->nj", coefficients, delta[fixed][near])
        delta /= np.maximum(coefficients.sum(axis=1, keepdims=True), 0.55)
        # Match the visible cut more closely and propagate its residual along the surface.
        residual = np.zeros_like(delta)
        residual[fixed] = 0.84 * (target - delta[fixed])
        for _ in range(24):
            new = avg @ residual
            residual[~fixed] = new[~fixed] * 0.98
        delta += residual
    p += delta[rev]


# //#GPT: Limit local displacement where long, narrow triangles would turn inside out.
# Solve on welded positions and check the same half-float coordinates as the GPU.
def protect_faces(before, after, faces, topology):
    idx, rev, _, _ = topology
    v = after[idx].astype(float)
    t = rev[faces]
    a, b, c = before[faces].astype("f2").astype(float).transpose(1, 0, 2)
    ref = np.cross(b - a, c - a)
    area = np.linalg.norm(ref, axis=1)
    normal = ref / np.maximum(area[:, None], 1e-14)
    for _ in range(22):
        packed = v.astype("f2").astype(float)
        a, b, c = packed[t].transpose(1, 0, 2)
        signed = np.einsum("ij,ij->i", np.cross(b - a, c - a), normal)
        bad = signed < 0.17 * area
        if not bad.any():
            break
        abc = packed[t[bad]]
        grad = np.cross(abc[:, [1, 2, 0]] - abc[:, [2, 0, 1]], normal[bad, None, :])
        denom = np.maximum((grad * grad).sum(axis=(1, 2)), 1e-14)
        scale = (0.39 * area[bad] - signed[bad]) / denom
        counts = np.bincount(t[bad].ravel(), minlength=len(v))
        np.add.at(v, t[bad], grad * scale[:, None, None] / counts[t[bad], None])
    # The vertical coordinate has a coarser quantisation step than x and z.
    # Choose the nearest representable correction that also protects adjacent faces.
    packed = v.astype("f2").astype(float)
    for _ in range(10):
        a, b, c = packed[t].transpose(1, 0, 2)
        signed = np.einsum("ij,ij->i", np.cross(b - a, c - a), normal)
        bad = signed < 0.05 * area
        if not bad.any():
            break
        for vertex in np.unique(t[bad]):
            fi, corner = np.where(t == vertex)
            ring = t[fi]
            point = packed[vertex]
            xyz = packed[ring]
            i = np.arange(len(fi))
            gradient = np.cross(
                xyz[i, (corner + 1) % 3] - xyz[i, (corner + 2) % 3], normal[fi]
            )
            s = np.einsum("ij,ij->i", gradient, point - xyz[i, (corner + 1) % 3])
            if np.all(s >= 0.05 * area[fi]):
                continue
            offsets = np.indices((7, 3, 7)).reshape(3, -1).T - [3, 1, 3]
            candidates = (
                (point + offsets * [0.00012, 0.00049, 0.00012])
                .astype("f2")
                .astype(float)
            )
            change = candidates - point
            proj = (s + change @ gradient.T) / np.maximum(area[fi], 1e-14)
            loss = (np.maximum(0.10 - proj, 0) ** 2).sum(axis=1)
            packed[vertex] = candidates[np.argmin(loss + 5 * (change**2).sum(axis=1))]
    after[:] = packed[rev]
