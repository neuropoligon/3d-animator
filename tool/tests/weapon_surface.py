"""SF3D arm surface audit. Triangle crossings in weapon space, with a static BVH layout."""

import numpy as np
from numba import njit


@njit(cache=True)
def skin(shapes, poses, branch, weights):
    v = np.zeros((len(shapes), 3), np.float64)
    for k in range(3):
        if weights[k] == 0:
            continue
        slot = 0 if k == 0 else branch * 2 + k
        for i in range(len(v)):
            p = shapes[i, slot]
            for j in range(4):
                w = weights[k] * p[3, j]
                if w <= 0:
                    continue
                m = poses[k, int(p[2, j])]
                for a in range(3):
                    v[i, a] += w * (
                        p[0, 0] * m[a, 0] + p[0, 1] * m[a, 1] + p[0, 2] * m[a, 2] + m[a, 3]
                    )
    return v


# //#GPT: pre-order nodes store the first index past each subtree for a stackless query.
def layout(tris):
    centre = tris.mean(axis=1)
    nodes = []
    idx = np.arange(len(tris))

    def visit(lo, hi):
        i = len(nodes)
        nodes.append([lo, hi, -1])
        if hi - lo > 6:
            c = centre[idx[lo:hi]]
            a = np.argmax(np.ptp(c, axis=0))
            mid = (lo + hi) // 2
            idx[lo:hi] = idx[lo:hi][np.argpartition(c[:, a], mid - lo)]
            visit(lo, mid)
            visit(mid, hi)
        nodes[i][2] = len(nodes)

    visit(0, len(tris))
    return np.array(nodes, np.int32), idx


@njit(cache=True)
def bounds(tree, vertices):
    boxes = np.empty((len(tree), 6))
    for i in range(len(tree) - 1, -1, -1):
        lo, hi, end = tree[i]
        for k in range(3):
            if end == i + 1:
                a = b = vertices[lo, 0, k]
                for t in range(lo, hi):
                    for j in range(3):
                        x = vertices[t, j, k]
                        a = min(a, x)
                        b = max(b, x)
            else:
                right = tree[i + 1, 2]
                a = min(boxes[i + 1, k], boxes[right, k])
                b = max(boxes[i + 1, k + 3], boxes[right, k + 3])
            boxes[i, k] = a
            boxes[i, k + 3] = b
    return boxes


# //#GPT: two-sided segment/triangle test. Coplanar contact or a tangent endpoint is not penetration.
@njit(cache=True)
def edge(a, b, v, x, y):
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    ux, uy, uz = x[0] - v[0], x[1] - v[1], x[2] - v[2]
    vx, vy, vz = y[0] - v[0], y[1] - v[1], y[2] - v[2]
    px, py, pz = dy * vz - dz * vy, dz * vx - dx * vz, dx * vy - dy * vx
    det = ux * px + uy * py + uz * pz
    if abs(det) < 1e-15:
        return -1.0
    tx, ty, tz = a[0] - v[0], a[1] - v[1], a[2] - v[2]
    u = (tx * px + ty * py + tz * pz) / det
    if u < 0 or u > 1:
        return -1.0
    qx, qy, qz = ty * uz - tz * uy, tz * ux - tx * uz, tx * uy - ty * ux
    w = (dx * qx + dy * qy + dz * qz) / det
    if w < 0 or u + w > 1:
        return -1.0
    t = (vx * qx + vy * qy + vz * qz) / det
    return t if 1.0e-7 < t < 1.0 - 1.0e-7 else -1.0


@njit(cache=True)
def crossing(a, b, c, tri):
    for k in range(3):
        s, t = tri[k], tri[(k + 1) % 3]
        f = edge(s, t, a, b, c)
        if f >= 0:
            return f, k
    f = edge(a, b, tri[0], tri[1], tri[2])
    if f >= 0:
        return f, 3
    f = edge(b, c, tri[0], tri[1], tri[2])
    if f >= 0:
        return f, 4
    f = edge(c, a, tri[0], tri[1], tri[2])
    return f, 5


@njit(cache=True)
def hits(v, faces, tree, boxes, tris):
    # One witness per intersected arm triangle. Counts are not an estimate of penetration depth.
    result = np.empty((len(faces), 5), np.float64)
    count = 0
    for i in range(len(faces)):
        a, b, c = v[faces[i, 0]], v[faces[i, 1]], v[faces[i, 2]]
        x0 = min(a[0], b[0], c[0])
        x1 = max(a[0], b[0], c[0])
        z0 = min(a[2], b[2], c[2])
        z1 = max(a[2], b[2], c[2])
        y0 = min(a[1], b[1], c[1])
        y1 = max(a[1], b[1], c[1])
        n = 0
        while n < len(tree):
            box = boxes[n]
            if (
                x1 < box[0]
                or x0 > box[3]
                or z1 < box[2]
                or z0 > box[5]
                or y1 < box[1]
                or y0 > box[4]
            ):
                n = tree[n, 2]
                continue
            if tree[n, 2] == n + 1:
                for j in range(tree[n, 0], tree[n, 1]):
                    f, k = crossing(a, b, c, tris[j])
                    if f < 0:
                        continue
                    s = tris[j, k] if k < 3 else v[faces[i, k - 3]]
                    t = tris[j, (k + 1) % 3] if k < 3 else v[faces[i, (k - 2) % 3]]
                    result[count, 0] = i
                    result[count, 1] = j
                    for d in range(3):
                        result[count, 2 + d] = s[d] + f * (t[d] - s[d])
                    count += 1
                    n = len(tree)
                    break
            n += 1
    return result[:count]
