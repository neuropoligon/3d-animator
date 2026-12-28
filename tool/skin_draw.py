"""skin_seen.py's inner loops (numba): triangles drawn into depth pictures, lines crossed with triangles. A file of its own:
numba keeps the compiled code beside it (__pycache__) for as long as it does not change - the first run takes ~40 s longer."""
import math

import numpy as np
from numba import njit, prange


@njit(cache=True)
def _draw(R, lo, pix, V, F, base, w, h, zb, ib):
    """triangles into one view's pictures: zb the depth, ib the triangle's number + 1 (negative: seen from behind)"""
    n = len(V)
    S = np.empty((n, 3), np.float32)
    for i in range(n):
        x, y, z = V[i, 0], V[i, 1], V[i, 2]
        S[i, 0] = (R[0, 0] * x + R[0, 1] * y + R[0, 2] * z - lo[0]) / pix
        S[i, 1] = (R[1, 0] * x + R[1, 1] * y + R[1, 2] * z - lo[1]) / pix
        S[i, 2] = R[2, 0] * x + R[2, 1] * y + R[2, 2] * z
    for t in range(len(F)):
        a, b, c = F[t, 0], F[t, 1], F[t, 2]
        x0, y0, z0, x1, y1, z1, x2, y2, z2 = S[a, 0], S[a, 1], S[a, 2], S[b, 0], S[b, 1], S[b, 2], S[c, 0], S[c, 1], S[c, 2]
        ar = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(ar) < 1e-9:
            continue
        xa, xb = max(0, int(math.ceil(min(x0, x1, x2) - .5))), min(w - 1, int(math.floor(max(x0, x1, x2) - .5)))
        ya, yb = max(0, int(math.ceil(min(y0, y1, y2) - .5))), min(h - 1, int(math.floor(max(y0, y1, y2) - .5)))
        for y in range(ya, yb + 1):
            for x in range(xa, xb + 1):
                px, py = x + .5, y + .5
                l1 = ((px - x0) * (y2 - y0) - (x2 - x0) * (py - y0)) / ar
                l2 = ((x1 - x0) * (py - y0) - (px - x0) * (y1 - y0)) / ar
                if l1 < 0 or l2 < 0 or l1 + l2 > 1:
                    continue
                z = z0 + l1 * (z1 - z0) + l2 * (z2 - z0)
                if z > zb[y, x]:
                    zb[y, x] = z
                    ib[y, x] = (base + t + 1) if ar > 0 else -(base + t + 1)


@njit(parallel=True, cache=True)
def _front(R, lo, pix, w, h, V, F, PV, PF):
    """which of the skin's triangles (V, F) are in front somewhere, over all views, the piece's (PV, PF) drawn too"""
    n = len(R)
    out = np.zeros((n, len(F)), np.bool_)
    for i in prange(n):
        zb, ib = np.full((h[i], w[i]), np.float32(-1e30)), np.zeros((h[i], w[i]), np.int32)
        _draw(R[i], lo[i], pix, V, F, 0, w[i], h[i], zb, ib)
        _draw(R[i], lo[i], pix, PV, PF, len(F), w[i], h[i], zb, ib)
        for y in range(h[i]):
            for x in range(w[i]):
                t = abs(ib[y, x]) - 1
                if 0 <= t < len(F):
                    out[i, t] = True
    return out


@njit(parallel=True, cache=True)
def _compare(R, lo, pix, w, h, A, B, F, keep, own, PV, PF, IV, IF, sg, step):
    """the whole skin (A) against the masked one (B, its triangles in keep): per skin triangle, over all views, how many
    pixels of it are seen (own: only those), are a hole, are sunk by more than step, gave way at the outline; and per
    view the bad ones, the piece's pixels the masked skin is before, all the pixels of the masked skin"""
    n, m = len(R), len(F)
    cnt, bad, out, vis = np.zeros((n, 4, m), np.int32), np.zeros(n, np.int64), np.zeros((n, m), np.int32), np.zeros((n, m), np.int32)
    for i in prange(n):
        za, ia = np.full((h[i], w[i]), np.float32(-1e30)), np.zeros((h[i], w[i]), np.int32)
        zb, ib = np.full((h[i], w[i]), np.float32(-1e30)), np.zeros((h[i], w[i]), np.int32)
        _draw(R[i], lo[i], pix, PV, PF, m, w[i], h[i], za, ia)
        _draw(R[i], lo[i], pix, IV, IF, m + len(PF), w[i], h[i], za, ia)
        zb[:], ib[:] = za, ia
        _draw(R[i], lo[i], pix, A, F, 0, w[i], h[i], za, ia)
        K = np.empty((keep.sum(), 3), F.dtype)
        no = np.empty(len(K), np.int64)
        k = 0
        for t in range(m):
            if keep[t]:
                K[k] = F[t]
                no[k] = t
                k += 1
        jb = np.zeros((h[i], w[i]), np.int32)
        _draw(R[i], lo[i], pix, B, K, 0, w[i], h[i], zb, jb)
        for y in range(h[i]):
            for x in range(w[i]):
                q, r = ia[y, x], jb[y, x]
                t = abs(q) - 1
                if r != 0:
                    vis[i, no[abs(r) - 1]] += 1
                if 0 <= t < m:
                    if q * sg <= 0 or not own[t]:
                        continue
                    cnt[i, 0, t] += 1
                    if r * sg > 0:
                        if za[y, x] - zb[y, x] > step:
                            cnt[i, 2, t] += 1
                            bad[i] += 1
                    elif r == 0 and ib[y, x] == 0:
                        cnt[i, 3, t] += 1
                    else:
                        cnt[i, 1, t] += 1
                        bad[i] += 1
                elif t >= m and r != 0:
                    out[i, no[abs(r) - 1]] += 1
    return cnt, bad, out, vis


@njit(cache=True)
def _grid(lo, hi, o, c, n):
    """the triangles (their boxes) by the cells of a grid they touch: (first of each cell, the triangles)"""
    k = np.zeros(n[0] * n[1] * n[2] + 1, np.int64)
    for go in (0, 1):
        if go:
            for i in range(len(k) - 1):
                k[i + 1] += k[i]
            at, tr = k.copy(), np.empty(k[-1], np.int32)
        for t in range(len(lo)):
            a0, a1, a2 = int((lo[t, 0] - o[0]) / c), int((lo[t, 1] - o[1]) / c), int((lo[t, 2] - o[2]) / c)
            b0, b1, b2 = int((hi[t, 0] - o[0]) / c), int((hi[t, 1] - o[1]) / c), int((hi[t, 2] - o[2]) / c)
            for x in range(a0, b0 + 1):
                for y in range(a1, b1 + 1):
                    for z in range(a2, b2 + 1):
                        q = (x * n[1] + y) * n[2] + z
                        if go:
                            tr[at[q]] = t
                            at[q] += 1
                        else:
                            k[q + 1] += 1
    return k, tr


@njit(parallel=True, cache=True)
def _cross_grid(A, B, V, F, k, tr, o, c, n):
    out = np.full(len(A), 2.0)   # (how far along the line, 0..1; none: 2)
    for i in prange(len(A)):
        L = math.sqrt((B[i, 0] - A[i, 0]) ** 2 + (B[i, 1] - A[i, 1]) ** 2 + (B[i, 2] - A[i, 2]) ** 2)
        ox, oy, oz = A[i, 0], A[i, 1], A[i, 2]
        dx, dy, dz = B[i, 0] - ox, B[i, 1] - oy, B[i, 2] - oz
        m = int(L / (c * .25)) + 1
        last = -1
        for s in range(m + 1):   # (cell by cell along the line, in steps of a quarter of a cell)
            f = s / m
            x, y, z = int((ox + dx * f - o[0]) / c), int((oy + dy * f - o[1]) / c), int((oz + dz * f - o[2]) / c)
            if x < 0 or y < 0 or z < 0 or x >= n[0] or y >= n[1] or z >= n[2]:
                continue
            q = (x * n[1] + y) * n[2] + z
            if q == last:
                continue
            last = q
            for j in range(k[q], k[q + 1]):
                t = tr[j]
                a, b, d = F[t, 0], F[t, 1], F[t, 2]
                e1x, e1y, e1z = V[b, 0] - V[a, 0], V[b, 1] - V[a, 1], V[b, 2] - V[a, 2]
                e2x, e2y, e2z = V[d, 0] - V[a, 0], V[d, 1] - V[a, 1], V[d, 2] - V[a, 2]
                px, py, pz = dy * e2z - dz * e2y, dz * e2x - dx * e2z, dx * e2y - dy * e2x
                det = e1x * px + e1y * py + e1z * pz
                if abs(det) < 1e-18:
                    continue
                sx, sy, sz = ox - V[a, 0], oy - V[a, 1], oz - V[a, 2]
                u = (sx * px + sy * py + sz * pz) / det
                if u < 0 or u > 1:
                    continue
                qx, qy, qz = sy * e1z - sz * e1y, sz * e1x - sx * e1z, sx * e1y - sy * e1x
                v = (dx * qx + dy * qy + dz * qz) / det
                if v < 0 or u + v > 1:
                    continue
                w = (e2x * qx + e2y * qy + e2z * qz) / det
                if 0 < w < out[i] and w < 1:
                    out[i] = w
            if out[i] < 1:
                break
    return out


@njit(cache=True)
def _boxes(V, F):
    lo, hi = np.empty((len(F), 3)), np.empty((len(F), 3))
    for t in range(len(F)):
        for k in range(3):
            a, b, c = V[F[t, 0], k], V[F[t, 1], k], V[F[t, 2], k]
            lo[t, k], hi[t, k] = min(a, b, c), max(a, b, c)
    return lo, hi


def crossed(A, B, V, F, cell):
    """does the line from A[i] to B[i] cross a triangle of V, F (cell: the search grid's step)"""
    return crossing(A, B, V, F, cell) < 1


def crossing(A, B, V, F, cell):
    """where the line from A[i] to B[i] first crosses a triangle of V, F: its share 0..1 (2: nowhere)"""
    if not len(A) or not len(F):
        return np.full(len(A), 2.0)
    lo, hi = _boxes(V, F)
    o = lo.min(0) - cell * .5
    n = ((hi.max(0) - o) / cell).astype(np.int64) + 1
    k, tr = _grid(lo, hi, o, cell, n)
    return _cross_grid(np.ascontiguousarray(A), np.ascontiguousarray(B), V, F, k, tr, o, cell, n)


@njit(parallel=True, cache=True)
def posed(V, J, W, M):
    """vertices moved by their bones' turns M (4x4), by their weights"""
    out = np.empty_like(V)
    for i in prange(len(V)):
        x, y, z = V[i, 0], V[i, 1], V[i, 2]
        a = b = c = 0.0
        for k in range(J.shape[1]):
            w = W[i, k]
            if w > 0:
                m = M[J[i, k]]
                a += w * (m[0, 0] * x + m[0, 1] * y + m[0, 2] * z + m[0, 3])
                b += w * (m[1, 0] * x + m[1, 1] * y + m[1, 2] * z + m[1, 3])
                c += w * (m[2, 0] * x + m[2, 1] * y + m[2, 2] * z + m[2, 3])
        out[i, 0], out[i, 1], out[i, 2] = a, b, c
    return out
